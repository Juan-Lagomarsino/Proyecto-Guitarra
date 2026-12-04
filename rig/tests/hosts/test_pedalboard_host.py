from pathlib import Path

import numpy as np
import pytest
from dobles_pedalboard import EntornoFalso, TableroFalso

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import (
    DriverNoDisponible,
    ErrorDeHost,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
)
from guitarra_rig.hosts import ConfigAudio
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.hosts.pedalboard_nam import (
    ENCABEZADO,
    ModeloNamNoEncontrado,
    leer_rutas_estado_nam,
)
from guitarra_rig.hosts.pedalboard_plugins import CATALOGO_VST3
from guitarra_rig.presets.esquema import Preset, TipoBloque

CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))


def preset(*bloques: tuple, **extra) -> Preset:
    return Preset.model_validate(
        {
            "id": extra.pop("id", "p"),
            "nombre": "P",
            "estilo": "x",
            "bloques": [
                {"tipo": t, "plugin": p, "parametros": (a[0] if a else {}), "activo": True}
                | ({"activo": a[1]} if len(a) > 1 else {})
                for t, p, *a in bloques
            ],
            **extra,
        }
    )


CADENA = preset(
    ("gate", "zam-gate"),
    ("modulacion", "tal-chorus-lx"),
    ("reverb", "dragonfly-room"),
    ("limitador", "zam-maximx2"),
)


@pytest.fixture
def entorno(tmp_path: Path) -> EntornoFalso:
    return EntornoFalso(tmp_path)


@pytest.fixture
def host(entorno: EntornoFalso, tmp_path: Path) -> PedalboardHost:
    settings = RigSettings(
        GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3, _env_file=None
    )
    return PedalboardHost(
        settings,
        fabrica_stream=entorno.fabrica_stream,
        cargador=entorno.cargador,
        fabrica_tablero=TableroFalso,
    )


@pytest.fixture
def corriendo(host: PedalboardHost) -> PedalboardHost:
    host.iniciar(CONFIG)
    return host


def plugin_cargado(entorno: EntornoFalso, nombre: str):
    return next(p for p in entorno.cargados if p.nombre == nombre)


def tablero(host: PedalboardHost) -> TableroFalso:
    return host._tablero  # type: ignore[return-value]


def test_orden_de_la_cadena_es_el_del_preset(corriendo):
    corriendo.cargar_preset(CADENA)
    assert tablero(corriendo).nombres == [
        "ZamGate.vst3",
        "TAL-Chorus-LX.vst3",
        "DragonflyRoomReverb.vst3",
        "ZaMaximX2.vst3",
    ]
    assert corriendo.estado().preset_activo == "p"


def test_parametros_se_aplican_por_nombre(host, entorno):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    host.iniciar(CONFIG)
    host.cargar_preset(
        preset(
            ("gate", "zam-gate", {"threshold_db": -35.0}),
            ("limitador", "zam-maximx2"),
        )
    )
    gate = plugin_cargado(entorno, "ZamGate.vst3")
    assert gate.valores["threshold_db"] == -35.0


def test_parametro_inexistente_es_preset_invalido_y_queda_el_anterior(corriendo):
    corriendo.cargar_preset(CADENA)
    malo = preset(("gate", "zam-gate", {"no_existe": 1.0}), ("limitador", "zam-maximx2"), id="malo")
    with pytest.raises(PresetInvalido, match="no_existe"):
        corriendo.cargar_preset(malo)
    assert corriendo.estado().preset_activo == "p"
    assert len(tablero(corriendo).plugins) == 4


def test_valor_fuera_de_rango_es_preset_invalido(host, entorno):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    host.iniciar(CONFIG)
    with pytest.raises(PresetInvalido, match="Valor inválido"):
        host.cargar_preset(
            preset(("gate", "zam-gate", {"threshold_db": 99.0}), ("limitador", "zam-maximx2"))
        )


def test_las_instancias_se_alternan_y_la_reusada_vuelve_a_valores_de_fabrica(host, entorno):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    host.iniciar(CONFIG)
    con_gate = preset(("gate", "zam-gate", {"threshold_db": -20.0}), ("limitador", "zam-maximx2"))
    sin_parametros = preset(("gate", "zam-gate"), ("limitador", "zam-maximx2"))
    host.cargar_preset(con_gate)
    primera = tablero(host).plugins[0]
    host.cargar_preset(sin_parametros)
    segunda = tablero(host).plugins[0]
    assert segunda is not primera  # el preset nuevo se armó sobre la instancia de reserva
    assert primera.valores["threshold_db"] == -20.0  # la que sonaba antes no se tocó
    assert segunda.valores["threshold_db"] == -60.0
    host.cargar_preset(sin_parametros)
    assert tablero(host).plugins[0] is primera  # vuelve a ser la reserva
    assert primera.valores["threshold_db"] == -60.0  # y se restauró antes de reusarla
    assert len([p for p in entorno.cargados if p.nombre == "ZamGate.vst3"]) == 2


def test_valor_fuera_de_rango_no_toca_los_plugins_que_suenan(host, entorno):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    host.iniciar(CONFIG)
    host.cargar_preset(
        preset(("gate", "zam-gate", {"threshold_db": -20.0}), ("limitador", "zam-maximx2"))
    )
    vivo = tablero(host)
    with pytest.raises(PresetInvalido, match="Valor inválido"):
        host.cargar_preset(
            preset(
                ("gate", "zam-gate", {"threshold_db": 99.0}),
                ("limitador", "zam-maximx2"),
                id="malo",
            )
        )
    assert tablero(host) is vivo
    assert vivo.plugins[0].valores["threshold_db"] == -20.0
    assert host.estado().preset_activo == "p"


def test_nunca_se_escribe_sobre_una_instancia_de_la_cadena_publicada(host, entorno, tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.nam").write_text("{}")
    (tmp_path / "ir").mkdir()
    (tmp_path / "ir" / "c.wav").write_bytes(b"")
    entorno.estados_iniciales["NeuralAmpModeler.vst3"] = estado_nam()
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    host.iniciar(CONFIG)
    escrituras: list[tuple[str, str]] = []

    def auditar(plugin, que: str) -> None:
        publicadas = {id(e.instancia.plugin) for e in host._etapas}
        sonando = {id(i.plugin) for i in host._activas}
        escrituras.append((plugin.nombre, que))
        if que == "reset":
            assert id(plugin) not in sonando, f"reset sobre {plugin.nombre} que está sonando"
        else:
            assert id(plugin) not in publicadas, f"{que} sobre {plugin.nombre} publicado"

    entorno.auditor = auditar
    con_gate = preset(
        ("gate", "zam-gate", {"threshold_db": -20.0}),
        ("amp", "nam"),
        ("ir", "nam"),
        ("limitador", "zam-maximx2"),
        modelo_nam="a.nam",
        ir_caja="c.wav",
    )
    otro = preset(("gate", "zam-gate", {"threshold_db": -30.0}), ("limitador", "zam-maximx2"))
    for _ in range(3):
        host.cargar_preset(con_gate)
        host.cargar_preset(otro)
    host.bypass_bloque(TipoBloque.GATE, True)
    host.bypass_bloque(TipoBloque.GATE, False)
    host.bypass_total(True)
    host.bypass_total(False)
    assert any(que == "raw_state" for _, que in escrituras)
    assert any(que == "threshold_db" for _, que in escrituras)


def test_cargar_preset_roto_a_mitad_no_deja_escrituras_en_lo_vivo(host, entorno):
    host.iniciar(CONFIG)
    host.cargar_preset(CADENA)
    escrituras: list[str] = []
    entorno.auditor = lambda plugin, que: escrituras.append(plugin.nombre)
    malo = preset(
        ("gate", "zam-gate", {"gain": 1.0}),
        ("modulacion", "tal-chorus-lx", {"no_existe": 1.0}),
        ("limitador", "zam-maximx2"),
        id="malo",
    )
    with pytest.raises(PresetInvalido):
        host.cargar_preset(malo)
    assert escrituras == []  # la validación de nombres corre antes de escribir nada


def test_bypass_de_bloque_saca_ese_plugin_sin_tocar_el_stream(corriendo, entorno):
    corriendo.cargar_preset(CADENA)
    corriendo.bypass_bloque(TipoBloque.MODULACION, True)
    assert "TAL-Chorus-LX.vst3" not in tablero(corriendo).nombres
    assert corriendo.estado().bloques_en_bypass == frozenset({TipoBloque.MODULACION})
    assert entorno.stream.iniciado
    corriendo.bypass_bloque(TipoBloque.MODULACION, False)
    assert "TAL-Chorus-LX.vst3" in tablero(corriendo).nombres


def test_bypass_total_deja_solo_el_limitador(corriendo):
    corriendo.cargar_preset(CADENA)
    corriendo.bypass_total(True)
    assert tablero(corriendo).nombres == ["ZaMaximX2.vst3"]
    assert corriendo.estado().bypass_total
    corriendo.bypass_total(False)
    assert len(tablero(corriendo).plugins) == 4


def test_bypass_total_y_bloque_conviven(corriendo):
    corriendo.cargar_preset(CADENA)
    corriendo.bypass_bloque(TipoBloque.GATE, True)
    corriendo.bypass_total(True)
    corriendo.bypass_total(False)
    assert "ZamGate.vst3" not in tablero(corriendo).nombres


def test_limitador_nunca_se_bypasea(corriendo):
    corriendo.cargar_preset(CADENA)
    with pytest.raises(PresetInvalido):
        corriendo.bypass_bloque(TipoBloque.LIMITADOR, True)
    assert "ZaMaximX2.vst3" in tablero(corriendo).nombres


def test_bypass_de_bloque_ausente_o_sin_preset(corriendo):
    with pytest.raises(PresetInvalido):
        corriendo.bypass_bloque(TipoBloque.GATE, True)
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    with pytest.raises(PresetInvalido):
        corriendo.bypass_bloque(TipoBloque.GATE, True)


def test_bloque_inactivo_del_preset_arranca_en_bypass(corriendo):
    corriendo.cargar_preset(preset(("gate", "zam-gate", {}, False), ("limitador", "zam-maximx2")))
    assert corriendo.estado().bloques_en_bypass == frozenset({TipoBloque.GATE})
    assert tablero(corriendo).nombres == ["ZaMaximX2.vst3"]


def test_cargar_preset_reinicia_el_bypass(corriendo):
    corriendo.cargar_preset(CADENA)
    corriendo.bypass_bloque(TipoBloque.GATE, True)
    corriendo.bypass_total(True)
    corriendo.cargar_preset(CADENA)
    estado = corriendo.estado()
    assert estado.bypass_total is False
    assert estado.bloques_en_bypass == frozenset()
    assert len(tablero(corriendo).plugins) == 4


def test_cambio_de_preset_es_rapido_y_no_reinicia_el_stream(corriendo, entorno):
    corriendo.cargar_preset(CADENA)
    corriendo.cargar_preset(preset(("delay", "zam-delay"), ("limitador", "zam-maximx2"), id="q"))
    assert corriendo.ultimo_cambio_ms is not None and corriendo.ultimo_cambio_ms < 1000
    assert entorno.streams_creados == 1
    assert entorno.stream.iniciado and not entorno.stream.cerrado
    assert corriendo.estado().preset_activo == "q"


def test_plugin_inexistente_en_disco(host, entorno):
    entorno.desinstalar("ZamGate.vst3")
    host.iniciar(CONFIG)  # la precarga saltea lo que falta
    with pytest.raises(PluginNoEncontrado, match="ZamGate.vst3"):
        host.cargar_preset(CADENA)
    assert host.estado().preset_activo is None


def test_iniciar_precarga_los_plugins_para_que_cambiar_de_preset_sea_rapido(corriendo, entorno):
    cargados = len(entorno.cargados)
    assert cargados == 2 * len(CATALOGO_VST3)  # dos juegos de todos los plugins
    corriendo.cargar_preset(CADENA)
    assert len(entorno.cargados) == cargados  # cargar el preset no vuelve a cargar plugins


def test_plugin_desconocido_para_el_catalogo(corriendo):
    with pytest.raises(PresetInvalido, match="desconocido"):
        corriendo.cargar_preset(preset(("gate", "inventado"), ("limitador", "zam-maximx2")))


def test_driver_ausente(host, entorno):
    entorno.error_de_stream = DriverNoDisponible("El driver ASIO 'X' no está instalado.")
    with pytest.raises(DriverNoDisponible):
        host.iniciar(CONFIG)
    assert host.estado().corriendo is False


def test_ciclo_de_vida(host, entorno):
    with pytest.raises(HostNoIniciado):
        host.cargar_preset(CADENA)
    host.detener()  # idempotente sin iniciar
    host.iniciar(CONFIG)
    with pytest.raises(ErrorDeHost, match="ya está iniciado"):
        host.iniciar(CONFIG)
    host.cargar_preset(CADENA)
    host.detener()
    host.detener()
    estado = host.estado()
    assert not estado.corriendo and estado.preset_activo is None
    assert entorno.stream.cerrado
    host.iniciar(CONFIG)  # reinicia: el preset hay que volver a cargarlo
    assert host.estado().preset_activo is None


def test_si_el_stream_no_arranca_se_cierra(host, entorno):
    entorno.error_al_arrancar = RuntimeError("no arranca")
    with pytest.raises(RuntimeError):
        host.iniciar(CONFIG)
    assert entorno.stream.cerrado
    assert host.estado().corriendo is False


def test_al_volver_del_bypass_el_plugin_se_resetea_y_al_entrar_no(corriendo):
    corriendo.cargar_preset(CADENA)
    chorus = next(p for p in tablero(corriendo).plugins if p.nombre == "TAL-Chorus-LX.vst3")
    antes = chorus.resets
    corriendo.bypass_bloque(TipoBloque.MODULACION, True)
    assert chorus.resets == antes
    corriendo.bypass_bloque(TipoBloque.MODULACION, False)
    assert chorus.resets == antes + 1
    corriendo.bypass_total(True)
    corriendo.bypass_total(False)
    assert chorus.resets == antes + 2


def test_latencia_de_los_plugins_activos(corriendo):
    corriendo.cargar_preset(CADENA)
    assert corriendo.latencia_plugins_ms == 0.0
    limitador = next(p for p in tablero(corriendo).plugins if p.nombre == "ZaMaximX2.vst3")
    limitador.reported_latency_samples = 480
    assert corriendo.latencia_plugins_ms == pytest.approx(10.0)
    corriendo.bypass_total(True)  # el limitador sigue activo
    assert corriendo.latencia_plugins_ms == pytest.approx(10.0)


def test_bypass_total_sin_iniciar(host):
    with pytest.raises(HostNoIniciado):
        host.bypass_total(True)


def test_latencia_reportada_viene_del_stream(corriendo):
    assert corriendo.estado().latencia_reportada_ms == pytest.approx(10.0)


# --- callback ---


def test_callback_mono_a_estereo_pasando_por_la_cadena(host, entorno):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"gain": (0.0, 10.0, 1.0)}
    host.iniciar(CONFIG)
    host.cargar_preset(preset(("gate", "zam-gate", {"gain": 2.0}), ("limitador", "zam-maximx2")))
    entrada = np.full((128, 1), 0.25, dtype=np.float32)
    salida = entorno.stream.tocar(entrada)
    assert salida.shape == (128, 2)
    assert np.allclose(salida, 0.5)


def test_callback_con_mas_canales_de_salida_repite_el_par(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    salida = entorno.stream.tocar(np.full((128, 1), 0.1, dtype=np.float32), salida_canales=4)
    assert np.allclose(salida, 0.1)


def test_callback_con_mas_muestras_que_el_buffer_procesa_en_trozos(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    entrada = np.linspace(0.0, 0.9, 300, dtype=np.float32)[:, None]  # buffer = 128
    salida = entorno.stream.tocar(entrada)
    assert salida.shape == (300, 2)
    assert np.allclose(salida[:, 0], entrada[:, 0])
    assert np.allclose(salida[:, 1], entrada[:, 0])
    assert corriendo.estado().ultimo_error is None


def test_callback_con_salida_recortada_rellena_con_silencio_al_principio(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    plugin = tablero(corriendo).plugins[0]
    plugin.process = lambda bloque, *a, **k: bloque[:, 96:]  # devuelve 32 de 128
    entrada = np.full((128, 1), 0.5, dtype=np.float32)
    salida = entorno.stream.tocar(entrada)
    assert not salida[:96].any() and np.allclose(salida[96:], 0.5)


def test_callback_sin_preset_da_silencio(corriendo, entorno):
    salida = entorno.stream.tocar(np.ones((128, 1), dtype=np.float32))
    assert not salida.any()


def test_callback_con_bloque_mas_corto(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    salida = entorno.stream.tocar(np.full((64, 1), 0.3, dtype=np.float32))
    assert salida.shape == (64, 2) and np.allclose(salida, 0.3)


def test_callback_no_lanza_si_la_cadena_falla(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    tablero(corriendo).plugins[0].process = lambda *a, **k: 1 / 0
    salida = entorno.stream.tocar(np.ones((128, 1), dtype=np.float32))
    assert not salida.any()
    assert "Error en el callback" in corriendo.estado().ultimo_error


def test_cuenta_overflow_y_underflow(corriendo, entorno):
    corriendo.cargar_preset(preset(("limitador", "zam-maximx2")))
    bloque = np.zeros((128, 1), dtype=np.float32)
    entorno.stream.tocar(bloque)
    entorno.stream.tocar(bloque, input_overflow=True)
    entorno.stream.tocar(bloque, output_underflow=True)
    entorno.stream.tocar(bloque, input_overflow=True, output_underflow=True)
    assert corriendo.cortes.entrada == 2
    assert corriendo.cortes.salida == 2
    assert corriendo.estado().cortes == 4


def test_cuenta_callbacks_que_tardan_mas_que_el_periodo(entorno, tmp_path):
    tiempos = iter([0.0, 0.0001, 10.0, 10.0 + 0.5])  # el segundo callback dura 0.5 s
    settings = RigSettings(GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3)
    host = PedalboardHost(
        settings,
        fabrica_stream=entorno.fabrica_stream,
        cargador=entorno.cargador,
        fabrica_tablero=TableroFalso,
        reloj=lambda: next(tiempos),
    )
    host.iniciar(CONFIG)
    bloque = np.zeros((128, 1), dtype=np.float32)
    entorno.stream.tocar(bloque)
    entorno.stream.tocar(bloque)
    assert host.cortes.tardios == 1


def test_detener_pone_los_cortes_en_cero(corriendo, entorno):
    entorno.stream.tocar(np.zeros((128, 1), dtype=np.float32), input_overflow=True)
    corriendo.detener()
    assert corriendo.estado().cortes == 0


# --- NAM ---


def estado_nam(modelo: str = "", ir: str = "") -> bytes:
    def cadena(texto: bytes) -> bytes:
        return len(texto).to_bytes(4, "little") + texto

    cuerpo = cadena(ENCABEZADO) + cadena(b"0.7.13") + cadena(modelo.encode()) + cadena(ir.encode())
    cuerpo += b"\x00" * 16
    return len(cuerpo).to_bytes(4, "little", signed=True) + cuerpo


def preset_nam() -> Preset:
    return preset(
        ("gate", "zam-gate"),
        ("amp", "nam"),
        ("ir", "nam"),
        ("limitador", "zam-maximx2"),
        modelo_nam="a.nam",
        ir_caja="c.wav",
    )


def test_modelo_nam_inexistente(corriendo):
    with pytest.raises(ModeloNamNoEncontrado, match="a.nam"):
        corriendo.cargar_preset(preset_nam())
    assert corriendo.estado().preset_activo is None


def test_nam_toma_modelo_e_ir_por_el_estado(host, entorno, tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.nam").write_text("{}")
    (tmp_path / "ir").mkdir()
    (tmp_path / "ir" / "c.wav").write_bytes(b"")
    entorno.estados_iniciales["NeuralAmpModeler.vst3"] = estado_nam()
    host.iniciar(CONFIG)
    host.cargar_preset(preset_nam())
    nam_real = plugin_cargado(entorno, "NeuralAmpModeler.vst3")
    assert str(tmp_path / "models" / "a.nam").encode() in nam_real.raw_state
    assert str(tmp_path / "ir" / "c.wav").encode() in nam_real.raw_state
    # un solo plugin NAM en la cadena, entre el gate y el limitador
    assert tablero(host).nombres == [
        "ZamGate.vst3",
        "NeuralAmpModeler.vst3",
        "ZaMaximX2.vst3",
    ]


# --- interruptor de IR de NAM, IR heredada y espera tras retirar una instancia ---


def preparar_nam(host, entorno, tmp_path):
    (tmp_path / "models").mkdir(exist_ok=True)
    (tmp_path / "models" / "a.nam").write_text("{}")
    (tmp_path / "ir").mkdir(exist_ok=True)
    (tmp_path / "ir" / "c.wav").write_bytes(b"")
    entorno.estados_iniciales["NeuralAmpModeler.vst3"] = estado_nam()
    entorno.parametros_por_plugin["NeuralAmpModeler.vst3"] = {"ir_toggle": (0.0, 1.0, True)}
    host.iniciar(CONFIG)


def con_nam(ir_activo: bool, ir_caja: str | None = "c.wav", id: str = "n") -> Preset:
    return preset(
        ("amp", "nam"),
        ("ir", "nam", {}, ir_activo),
        ("limitador", "zam-maximx2"),
        modelo_nam="a.nam",
        ir_caja=ir_caja,
        id=id,
    )


def nam_en_cadena(host: PedalboardHost):
    return next(e.instancia.plugin for e in host._etapas if e.plugin_id == "nam")


def test_ir_con_activo_false_arranca_apagada(host, entorno, tmp_path):
    preparar_nam(host, entorno, tmp_path)
    host.cargar_preset(con_nam(ir_activo=False))
    assert nam_en_cadena(host).valores["ir_toggle"] is False
    assert host.estado().bloques_en_bypass == frozenset({TipoBloque.IR})


@pytest.mark.parametrize("apagar_por", ["activo", "bypass"])
def test_ir_apagada_en_un_preset_no_se_hereda_al_reusar_la_instancia(
    host, entorno, tmp_path, apagar_por
):
    preparar_nam(host, entorno, tmp_path)
    if apagar_por == "activo":
        host.cargar_preset(con_nam(ir_activo=False, id="p1"))
    else:
        host.cargar_preset(con_nam(ir_activo=True, id="p1"))
        host.bypass_bloque(TipoBloque.IR, True)
    primera = nam_en_cadena(host)
    assert primera.valores["ir_toggle"] is False
    host.cargar_preset(preset(("limitador", "zam-maximx2"), id="p2"))
    host.cargar_preset(con_nam(ir_activo=True, id="p3"))
    assert nam_en_cadena(host) is primera  # la instancia que P1 dejó con la IR apagada
    assert primera.valores["ir_toggle"] is True
    assert host.estado().bloques_en_bypass == frozenset()


def test_preset_sin_ir_caja_no_hereda_la_ir_de_la_instancia(host, entorno, tmp_path):
    preparar_nam(host, entorno, tmp_path)
    host.cargar_preset(con_nam(ir_activo=True, id="p1"))
    primera = nam_en_cadena(host)
    assert str(tmp_path / "ir" / "c.wav").encode() in primera.raw_state
    host.cargar_preset(preset(("limitador", "zam-maximx2"), id="p2"))
    host.cargar_preset(con_nam(ir_activo=False, ir_caja=None, id="p3"))
    assert nam_en_cadena(host) is primera
    assert leer_rutas_estado_nam(primera.raw_state) == (str(tmp_path / "models" / "a.nam"), "")
    assert primera.valores["ir_toggle"] is False


def test_espera_dos_periodos_antes_de_reusar_una_instancia_recien_retirada(entorno, tmp_path):
    ahora = [100.0]
    esperas: list[float] = []

    def dormir(segundos: float) -> None:
        esperas.append(segundos)
        ahora[0] += segundos

    settings = RigSettings(
        GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3, _env_file=None
    )
    host = PedalboardHost(
        settings,
        fabrica_stream=entorno.fabrica_stream,
        cargador=entorno.cargador,
        fabrica_tablero=TableroFalso,
        reloj=lambda: ahora[0],
        dormir=dormir,
    )
    host.iniciar(CONFIG)
    periodo = CONFIG.buffer / CONFIG.frecuencia
    host.cargar_preset(CADENA)  # nada retirado todavía
    host.cargar_preset(CADENA)  # recién entra la segunda; retira la primera
    assert esperas == []
    host.cargar_preset(CADENA)  # reusa la primera, retirada hace 0 s
    assert esperas == [pytest.approx(2 * periodo)]
    ahora[0] += 1.0  # pasó mucho más que 2 períodos
    host.cargar_preset(CADENA)
    assert len(esperas) == 1


def test_el_limitador_siempre_lleva_los_parametros_seguros_aunque_el_preset_diga_otra_cosa(
    host, entorno
):
    host.iniciar(CONFIG)
    host.cargar_preset(preset(("limitador", "loudmax", {"thresh_db": -12.0, "bypass": False})))
    limitador = plugin_cargado(entorno, "LoudMax.vst3")
    assert limitador.valores["thresh_db"] == 0.0
    assert limitador.valores["output_db"] == -1.0
    assert limitador.valores["bypass"] is False
    assert limitador.valores["fader_link"] is False
    assert limitador.valores["isp_detection"] is True


def test_el_host_respeta_un_techo_del_preset_mas_bajo_que_el_seguro(host, entorno):
    host.iniciar(CONFIG)
    host.cargar_preset(preset(("limitador", "loudmax", {"output_db": -6.0})))
    assert plugin_cargado(entorno, "LoudMax.vst3").valores["output_db"] == -6.0


def test_el_limitador_zam_recibe_su_umbral_seguro_aunque_el_preset_no_lo_diga(host, entorno):
    host.iniciar(CONFIG)
    host.cargar_preset(preset(("limitador", "zam-maximx2")))
    assert plugin_cargado(entorno, "ZaMaximX2.vst3").valores["threshold_db"] == -1.0


def test_un_preset_que_apaga_el_limitador_no_llega_a_cargarse():
    with pytest.raises(ValueError, match="bypass"):
        preset(("limitador", "loudmax", {"bypass": True}))

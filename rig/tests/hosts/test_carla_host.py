import subprocess
from pathlib import Path

import pytest

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import (
    ErrorDeHost,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
)
from guitarra_rig.hosts.carla_host import CarlaHost, buscar_ejecutable
from guitarra_rig.hosts.carla_osc import RuntimeCarla
from guitarra_rig.hosts.contrato import ConfigAudio, RigHost
from guitarra_rig.presets.esquema import Preset, TipoBloque

CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))
BUNDLES = ("ZamGate.vst3", "ZaMaximX2.vst3", "ZamDelay.vst3")
CATALOGO = {
    "zam-gate": {
        "threshold_db": {"indice": 5, "nombre": "Threshold", "minimo": -60.0, "maximo": 0.0},
        "sidechain": {"indice": 7, "nombre": "Sidechain", "minimo": 0.0, "maximo": 1.0},
    },
    "zam-maximx2": {
        "threshold_db": {"indice": 6, "nombre": "Threshold", "minimo": -30.0, "maximo": 0.0},
    },
}


class ProcesoFalso:
    def __init__(self, args: list[str], terco: bool = False) -> None:
        self.args = args
        self.codigo: int | None = None
        self.terco = terco  # no muere con terminate(): hay que matarlo
        self.terminado = False
        self.matado = False

    def poll(self) -> int | None:
        return self.codigo

    def terminate(self) -> None:
        self.terminado = True
        if not self.terco:
            self.codigo = 0

    def kill(self) -> None:
        self.matado = True
        self.codigo = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.codigo is None:
            raise subprocess.TimeoutExpired("Carla.exe", timeout or 0)
        return self.codigo


class ClienteFalso:
    def __init__(self, responde: bool = True) -> None:
        self.responde = responde
        self.eventos: list[tuple] = []
        self.runtime: RuntimeCarla | None = None
        self.cerrado = False

    def registrar(self) -> None:
        self.eventos.append(("registrar",))

    def desregistrar(self) -> None:
        self.eventos.append(("desregistrar",))

    def set_active(self, plugin: int, activo: bool) -> None:
        self.eventos.append(("active", plugin, activo))

    def set_parametro(self, plugin: int, indice: int, valor: float) -> None:
        self.eventos.append(("param", plugin, indice, valor))

    def vaciar(self) -> int:
        if self.responde and self.runtime is None:
            self.runtime = RuntimeCarla(carga=0.0, cortes=0)
            return 1
        return 0

    def cerrar(self) -> None:
        self.cerrado = True

    def sin_registro(self) -> list[tuple]:
        return [e for e in self.eventos if e[0] not in ("registrar", "desregistrar")]


class Entorno:
    """Reúne los falsos y arma un CarlaHost listo para probar."""

    def __init__(
        self,
        tmp_path: Path,
        responde: bool = True,
        terco: bool = False,
        carpeta_propia: bool = False,
    ) -> None:
        self.base = tmp_path / "rig"
        carla = self.base / "carla" / "Carla-2.5.10-win64" / "Carla"
        carla.mkdir(parents=True)
        (carla / "Carla.exe").write_bytes(b"")
        for nombre in BUNDLES:
            binario = self.base / "vst3" / nombre / "Contents" / "x86_64-win" / nombre
            binario.parent.mkdir(parents=True)
            binario.write_bytes(b"")
        self.procesos: list[ProcesoFalso] = []
        self.clientes: list[ClienteFalso] = []
        self.ajustes: dict[str, str | int] = {}
        self.puertos_preparados: list[Path] = []
        self.puerto_ocupado: ErrorDeHost | None = None
        self.falla_al_lanzar: OSError | None = None
        self.proyectos: list[str] = []
        self.responde = responde
        self.respuestas: list[bool] = []  # si hay, una por cliente creado
        self.terco = terco
        self.ahora = 0.0
        settings = RigSettings(GUITAR_RIG_DIR=self.base)
        self.host = CarlaHost(
            settings,
            lanzar=self._lanzar,
            crear_cliente=self._crear_cliente,
            registro=self,
            catalogo=CATALOGO,
            preparar_puerto=self._preparar_puerto,
            carpeta_proyectos=None if carpeta_propia else tmp_path / "proyectos",
            reloj=lambda: self.ahora,
            dormir=self._dormir,
        )

    def leer(self, clave: str) -> str | int | None:  # RegistroDeAjustes
        return self.ajustes.get(clave)

    def escribir(self, clave: str, valor: str | int) -> None:
        self.ajustes[clave] = valor

    def borrar(self, clave: str) -> None:
        self.ajustes.pop(clave, None)

    def _preparar_puerto(self, exe: Path) -> None:
        self.puertos_preparados.append(exe)
        if self.puerto_ocupado is not None:
            raise self.puerto_ocupado

    def _lanzar(self, args: list[str]) -> ProcesoFalso:
        if self.falla_al_lanzar is not None:
            raise self.falla_al_lanzar
        proceso = ProcesoFalso(args, terco=self.terco)
        self.procesos.append(proceso)
        self.proyectos.append(Path(args[-1]).read_text(encoding="utf-8"))
        return proceso

    def _crear_cliente(self) -> ClienteFalso:
        responde = self.respuestas.pop(0) if self.respuestas else self.responde
        cliente = ClienteFalso(responde=responde)
        self.clientes.append(cliente)
        return cliente

    def _dormir(self, segundos: float) -> None:
        self.ahora += segundos

    @property
    def cliente(self) -> ClienteFalso:
        return self.clientes[-1]


def _preset(id_: str = "p1", gate_activo: bool = True, parametros: dict | None = None) -> Preset:
    return Preset.model_validate(
        {
            "id": id_,
            "nombre": id_,
            "estilo": "x",
            "bloques": [
                {
                    "tipo": "gate",
                    "plugin": "zam-gate",
                    "activo": gate_activo,
                    "parametros": parametros or {},
                },
                {"tipo": "delay", "plugin": "zam-delay"},
                {"tipo": "limitador", "plugin": "zam-maximx2"},
            ],
        }
    )


@pytest.fixture
def entorno(tmp_path):
    return Entorno(tmp_path)


@pytest.fixture
def host(entorno):
    entorno.host.iniciar(CONFIG)
    return entorno.host


def test_cumple_el_protocolo_rig_host(entorno):
    assert isinstance(entorno.host, RigHost)


def test_buscar_ejecutable_encuentra_carla_exe_y_no_carla_control(tmp_path):
    entorno = Entorno(tmp_path)
    control = entorno.base / "carla" / "Carla-2.5.10-win64" / "Carla-Control"
    control.mkdir()
    (control / "Carla-Control.exe").write_bytes(b"")
    exe = buscar_ejecutable(RigSettings(GUITAR_RIG_DIR=entorno.base))
    assert exe.name == "Carla.exe"
    assert exe.parent.name == "Carla"


def test_buscar_ejecutable_sin_carla_explica_como_instalarlo(tmp_path):
    with pytest.raises(ErrorDeHost, match="install.ps1"):
        buscar_ejecutable(RigSettings(GUITAR_RIG_DIR=tmp_path))


def test_iniciar_escribe_los_ajustes_de_carla_pero_no_lanza_el_proceso(entorno):
    entorno.host.iniciar(CONFIG)
    assert entorno.ajustes["Engine/Driver-ASIO/Device"] == "ASIO4ALL v2"
    assert entorno.procesos == []
    assert entorno.host.estado().corriendo is True


def test_iniciar_dos_veces_falla(host):
    with pytest.raises(ErrorDeHost, match="ya está iniciado"):
        host.iniciar(CONFIG)


def test_iniciar_sin_carla_instalado_falla_en_castellano(tmp_path):
    entorno = Entorno(tmp_path)
    (entorno.base / "carla" / "Carla-2.5.10-win64" / "Carla" / "Carla.exe").unlink()
    with pytest.raises(ErrorDeHost, match="Carla"):
        entorno.host.iniciar(CONFIG)


def test_cargar_preset_sin_iniciar_lanza_host_no_iniciado(entorno):
    with pytest.raises(HostNoIniciado):
        entorno.host.cargar_preset(_preset())


def test_cargar_preset_lanza_carla_sin_ventana_con_el_proyecto_generado(entorno, host):
    host.cargar_preset(_preset())
    args = entorno.procesos[0].args
    assert Path(args[0]).name == "Carla.exe"
    assert args[1] == "--no-gui"
    assert args[2].endswith(".carxp")
    assert "<Name>gate</Name>" in entorno.proyectos[0]


def test_cargar_preset_registra_el_cliente_osc_y_espera_respuesta(entorno, host):
    host.cargar_preset(_preset())
    assert ("registrar",) in entorno.cliente.eventos


def test_cargar_preset_fija_parametros_por_nombre_normalizados_por_osc(entorno, host):
    host.cargar_preset(_preset(parametros={"threshold_db": -45.0, "sidechain": True}))
    assert ("param", 0, 5, pytest.approx(0.25)) in entorno.cliente.eventos
    assert ("param", 0, 7, 1.0) in entorno.cliente.eventos


def test_cargar_preset_actualiza_el_estado(host):
    host.cargar_preset(_preset(gate_activo=False))
    estado = host.estado()
    assert estado.preset_activo == "p1"
    assert estado.bloques_en_bypass == frozenset({TipoBloque.GATE})
    assert estado.bypass_total is False
    assert estado.corriendo is True


def test_bloque_inactivo_arranca_apagado_por_osc(entorno, host):
    host.cargar_preset(_preset(gate_activo=False))
    assert ("active", 0, False) in entorno.cliente.eventos


def test_cambiar_de_preset_cierra_el_proceso_anterior_antes_de_lanzar_el_nuevo(entorno, host):
    host.cargar_preset(_preset("a"))
    host.cargar_preset(_preset("b"))
    assert entorno.procesos[0].terminado
    assert len(entorno.procesos) == 2
    assert host.estado().preset_activo == "b"


def test_cambiar_de_preset_reinicia_bypass_total_y_por_bloque(host):
    host.cargar_preset(_preset("a"))
    host.bypass_total(True)
    host.bypass_bloque(TipoBloque.DELAY, True)
    host.cargar_preset(_preset("b"))
    estado = host.estado()
    assert estado.bypass_total is False
    assert estado.bloques_en_bypass == frozenset()


def test_preset_con_plugin_faltante_deja_el_anterior_sin_tocar_el_proceso(entorno, host):
    host.cargar_preset(_preset("a"))
    roto = Preset.model_validate(
        {
            "id": "roto",
            "nombre": "r",
            "estilo": "x",
            "bloques": [
                {"tipo": "reverb", "plugin": "dragonfly-hall"},
                {"tipo": "limitador", "plugin": "zam-maximx2"},
            ],
        }
    )
    with pytest.raises(PluginNoEncontrado):
        host.cargar_preset(roto)
    assert host.estado().preset_activo == "a"
    assert not entorno.procesos[0].terminado


def test_si_el_nuevo_carla_no_responde_se_restaura_el_preset_anterior(tmp_path):
    entorno = Entorno(tmp_path)
    entorno.host.iniciar(CONFIG)
    entorno.host.cargar_preset(_preset("a"))
    entorno.respuestas = [False, True]  # el nuevo Carla no responde; el relanzado sí
    entorno.host.bypass_bloque(TipoBloque.DELAY, True)
    with pytest.raises(ErrorDeHost, match="no respondió"):
        entorno.host.cargar_preset(_preset("b"))
    assert entorno.procesos[1].matado or entorno.procesos[1].terminado
    assert ("active", 1, False) in entorno.cliente.eventos  # bypass previo reaplicado
    assert entorno.host.estado().preset_activo == "a"
    assert len(entorno.procesos) == 3  # el anterior relanzado
    assert "<Name>gate</Name>" in entorno.proyectos[2]


def test_si_carla_no_responde_al_arrancar_falla_y_limpia(tmp_path):
    entorno = Entorno(tmp_path, responde=False)
    entorno.host.iniciar(CONFIG)
    with pytest.raises(ErrorDeHost, match="no respondió"):
        entorno.host.cargar_preset(_preset())
    assert entorno.procesos[0].terminado or entorno.procesos[0].matado
    assert entorno.host.estado().preset_activo is None


def test_si_carla_se_cierra_solo_al_arrancar_se_informa(entorno, host):
    original = entorno._lanzar

    def muere(args):
        proceso = original(args)
        proceso.codigo = 1
        return proceso

    host._lanzar = muere
    with pytest.raises(ErrorDeHost, match="se cerró"):
        host.cargar_preset(_preset())


def test_bypass_total_apaga_todo_menos_el_limitador(entorno, host):
    host.cargar_preset(_preset())
    entorno.cliente.eventos.clear()
    host.bypass_total(True)
    assert entorno.cliente.sin_registro() == [("active", 0, False), ("active", 1, False)]
    assert host.estado().bypass_total is True


def test_quitar_bypass_total_respeta_los_bypass_individuales(entorno, host):
    host.cargar_preset(_preset())
    host.bypass_bloque(TipoBloque.DELAY, True)
    host.bypass_total(True)
    entorno.cliente.eventos.clear()
    host.bypass_total(False)
    assert entorno.cliente.sin_registro() == [("active", 0, True), ("active", 1, False)]


def test_bypass_bloque_manda_set_active_del_plugin_correcto(entorno, host):
    host.cargar_preset(_preset())
    entorno.cliente.eventos.clear()
    host.bypass_bloque(TipoBloque.DELAY, True)
    assert entorno.cliente.sin_registro() == [("active", 1, False)]
    assert host.estado().bloques_en_bypass == frozenset({TipoBloque.DELAY})
    host.bypass_bloque(TipoBloque.DELAY, False)
    assert entorno.cliente.sin_registro()[-1] == ("active", 1, True)
    assert host.estado().bloques_en_bypass == frozenset()


def test_el_limitador_nunca_se_bypasea(host):
    host.cargar_preset(_preset())
    with pytest.raises(PresetInvalido, match="limitador"):
        host.bypass_bloque(TipoBloque.LIMITADOR, True)


def test_bypass_de_un_tipo_que_no_esta_en_el_preset_falla(host):
    host.cargar_preset(_preset())
    with pytest.raises(PresetInvalido, match="reverb"):
        host.bypass_bloque(TipoBloque.REVERB, True)


def test_bypass_de_bloque_sin_preset_falla(host):
    with pytest.raises(PresetInvalido):
        host.bypass_bloque(TipoBloque.GATE, True)


def test_los_cortes_salen_del_runtime_de_carla(entorno, host):
    host.cargar_preset(_preset())
    entorno.cliente.runtime = RuntimeCarla(carga=0.1, cortes=3)
    assert host.estado().cortes == 3


def test_estado_avisa_si_carla_murio(entorno, host):
    host.cargar_preset(_preset())
    entorno.procesos[0].codigo = 1
    assert "se cerró" in host.estado().ultimo_error


def test_detener_cierra_el_proceso_y_vacia_el_estado(entorno, host):
    host.cargar_preset(_preset())
    host.detener()
    assert entorno.procesos[0].terminado
    assert entorno.cliente.cerrado
    estado = host.estado()
    assert estado.corriendo is False
    assert estado.preset_activo is None


def test_detener_mata_el_proceso_si_no_responde(tmp_path):
    entorno = Entorno(tmp_path, terco=True)
    entorno.host.iniciar(CONFIG)
    entorno.host.cargar_preset(_preset())
    entorno.host.detener()
    assert entorno.procesos[0].matado


def test_detener_es_idempotente(entorno, host):
    host.cargar_preset(_preset())
    host.detener()
    host.detener()


def test_detener_sin_iniciar_no_hace_nada(entorno):
    entorno.host.detener()
    assert entorno.host.estado().corriendo is False


def test_despues_de_detener_se_puede_iniciar_y_cargar_de_nuevo(entorno, host):
    host.cargar_preset(_preset())
    host.detener()
    host.iniciar(CONFIG)
    host.cargar_preset(_preset())
    assert host.estado().preset_activo == "p1"


def test_el_limitador_siempre_recibe_su_techo_seguro_por_osc(entorno, host):
    host.cargar_preset(_preset())
    limitador = 2  # tercer bloque de la cadena
    esperado = (limitador, 6, pytest.approx(29 / 30))  # -1 dB en el rango -30 a 0
    assert ("param", *esperado) in entorno.cliente.eventos

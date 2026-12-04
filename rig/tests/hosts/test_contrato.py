from dataclasses import FrozenInstanceError

import pytest

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDePreset, ErrorDeRig
from guitarra_rig.hosts import (
    ConfigAudio,
    DriverNoDisponible,
    ErrorDeHost,
    EstadoHost,
    HostFalso,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
    RigHost,
    config_audio_desde_settings,
)
from guitarra_rig.presets.esquema import Preset, TipoBloque


def _preset(id_: str = "d", bloques: list[dict] | None = None) -> Preset:
    bloques = bloques or [{"tipo": "limitador", "plugin": "zam-maximx2"}]
    return Preset.model_validate({"id": id_, "nombre": "D", "estilo": "x", "bloques": bloques})


def _preset_con_gate(activo: bool = True) -> Preset:
    return _preset(
        "g",
        [
            {"tipo": "gate", "plugin": "zam-gate", "activo": activo},
            {"tipo": "limitador", "plugin": "zam-maximx2"},
        ],
    )


CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))


@pytest.fixture
def host() -> HostFalso:
    h = HostFalso()
    h.iniciar(CONFIG)
    return h


def test_host_falso_cumple_el_protocolo():
    assert isinstance(HostFalso(), RigHost)


def test_objeto_cualquiera_no_cumple_el_protocolo():
    assert not isinstance(object(), RigHost)


def test_jerarquia_de_errores():
    for exc in (PresetInvalido, PluginNoEncontrado, DriverNoDisponible, HostNoIniciado):
        assert issubclass(exc, ErrorDeHost)
    assert issubclass(ErrorDeHost, ErrorDeRig)
    assert issubclass(ErrorDePreset, ErrorDeRig)


def test_config_audio_es_inmutable():
    with pytest.raises(FrozenInstanceError):
        CONFIG.buffer = 64  # type: ignore[misc]


@pytest.mark.parametrize(
    ("cambios", "mensaje"),
    [
        ({"frecuencia": 0}, "frecuencia"),
        ({"buffer": 0}, "buffer"),
        ({"canal_guitarra": -1}, "canal"),
        ({"canal_microfono": -1}, "canal"),
        ({"canales_salida": (-1,)}, "canal"),
        ({"canales_salida": ()}, "salida"),
        ({"canal_guitarra": 0, "canal_microfono": 0}, "distintos"),
    ],
)
def test_config_audio_valida(cambios, mensaje):
    base = dict(
        driver="d", frecuencia=48000, buffer=128, canal_guitarra=1, canal_microfono=0,
        canales_salida=(0, 1),
    )  # fmt: skip
    with pytest.raises(ValueError, match=mensaje):
        ConfigAudio(**{**base, **cambios})


def test_config_audio_desde_settings():
    s = RigSettings(
        _env_file=None,
        asio_driver="FlexASIO",
        sample_rate=44100,
        buffer_size=256,
        mic_channel=0,
        guitar_channel=1,
        output_channels=(2, 3),
    )
    assert config_audio_desde_settings(s) == ConfigAudio("FlexASIO", 44100, 256, 1, 0, (2, 3))


def test_estado_inicial():
    assert HostFalso().estado() == EstadoHost(
        corriendo=False,
        preset_activo=None,
        bypass_total=False,
        bloques_en_bypass=frozenset(),
        latencia_reportada_ms=None,
        cortes=0,
        ultimo_error=None,
    )


def test_iniciar_y_detener(host):
    assert host.estado().corriendo
    host.detener()
    assert not host.estado().corriendo


def test_iniciar_dos_veces_falla(host):
    with pytest.raises(ErrorDeHost, match="ya está iniciado"):
        host.iniciar(CONFIG)


def test_iniciar_con_driver_inexistente():
    h = HostFalso(drivers_disponibles={"FlexASIO"})
    with pytest.raises(DriverNoDisponible):
        h.iniciar(CONFIG)
    assert not h.estado().corriendo


def test_detener_sin_iniciar_no_hace_nada():
    h = HostFalso()
    h.detener()
    h.detener()
    assert not h.estado().corriendo


def test_cargar_preset_sin_iniciar():
    with pytest.raises(HostNoIniciado):
        HostFalso().cargar_preset(_preset())


def test_cargar_preset_deja_stream_corriendo(host):
    host.cargar_preset(_preset())
    assert host.estado().corriendo
    assert host.estado().preset_activo == "d"


def test_preset_fallido_conserva_el_anterior():
    h = HostFalso(plugins_disponibles={"zam-maximx2"})
    h.iniciar(CONFIG)
    h.cargar_preset(_preset())
    with pytest.raises(PluginNoEncontrado):
        h.cargar_preset(_preset_con_gate())
    assert h.estado().preset_activo == "d"
    assert h.estado().corriendo


def test_bloques_inactivos_del_preset_arrancan_en_bypass(host):
    host.cargar_preset(_preset_con_gate(activo=False))
    assert host.estado().bloques_en_bypass == frozenset({TipoBloque.GATE})


def test_cargar_preset_reinicia_bypass(host):
    host.cargar_preset(_preset_con_gate())
    host.bypass_bloque(TipoBloque.GATE, True)
    host.bypass_total(True)
    host.cargar_preset(_preset_con_gate())
    e = host.estado()
    assert e.bloques_en_bypass == frozenset()
    assert e.bypass_total is False


def test_bypass_bloque_y_vuelta(host):
    host.cargar_preset(_preset_con_gate())
    host.bypass_bloque(TipoBloque.GATE, True)
    assert host.estado().bloques_en_bypass == frozenset({TipoBloque.GATE})
    host.bypass_bloque(TipoBloque.GATE, False)
    assert host.estado().bloques_en_bypass == frozenset()


def test_bypass_de_bloque_que_el_preset_no_tiene(host):
    host.cargar_preset(_preset())
    with pytest.raises(PresetInvalido):
        host.bypass_bloque(TipoBloque.GATE, True)


def test_bypass_de_bloque_sin_preset_cargado(host):
    with pytest.raises(PresetInvalido):
        host.bypass_bloque(TipoBloque.GATE, True)


def test_limitador_no_se_bypasea(host):
    host.cargar_preset(_preset())
    with pytest.raises(PresetInvalido, match="limitador"):
        host.bypass_bloque(TipoBloque.LIMITADOR, True)
    assert TipoBloque.LIMITADOR not in host.estado().bloques_en_bypass


def test_bypass_total_deja_el_limitador_activo(host):
    host.cargar_preset(_preset_con_gate())
    host.bypass_total(True)
    e = host.estado()
    assert e.bypass_total
    assert TipoBloque.LIMITADOR not in e.bloques_en_bypass
    assert host.limitador_activo
    host.bypass_total(False)
    assert not host.estado().bypass_total


def test_detener_olvida_el_preset_y_el_bypass(host):
    host.cargar_preset(_preset_con_gate())
    host.bypass_total(True)
    host.detener()
    host.iniciar(CONFIG)
    estado = host.estado()
    assert estado.preset_activo is None
    assert estado.bypass_total is False
    assert estado.bloques_en_bypass == frozenset()

from dataclasses import FrozenInstanceError

import pytest

from guitarra_rig.config import RigSettings
from guitarra_rig.hosts import (
    ConfigAudio,
    DriverNoDisponible,
    ErrorDeHost,
    EstadoHost,
    HostFalso,
    PluginNoEncontrado,
    PresetInvalido,
    RigHost,
    config_audio_desde_settings,
)
from guitarra_rig.presets.esquema import Preset, TipoBloque

PRESET = Preset.model_validate(
    {
        "id": "d",
        "nombre": "D",
        "estilo": "x",
        "bloques": [{"tipo": "limitador", "plugin": "zam-maximx2"}],
    }
)
CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))


def test_host_falso_cumple_el_protocolo():
    assert isinstance(HostFalso(), RigHost)


def test_objeto_cualquiera_no_cumple_el_protocolo():
    assert not isinstance(object(), RigHost)


def test_excepciones_heredan_de_error_de_host():
    for exc in (PresetInvalido, PluginNoEncontrado, DriverNoDisponible):
        assert issubclass(exc, ErrorDeHost)


def test_config_audio_es_inmutable():
    with pytest.raises(FrozenInstanceError):
        CONFIG.buffer = 64  # type: ignore[misc]


def test_config_audio_desde_settings():
    s = RigSettings(
        asio_driver="FlexASIO", sample_rate=44100, buffer_size=256, mic_channel=0, guitar_channel=1
    )
    c = config_audio_desde_settings(s)
    assert c == ConfigAudio("FlexASIO", 44100, 256, 1, 0, (0, 1))


def test_ciclo_del_host_falso():
    h = HostFalso()
    assert h.estado() == EstadoHost(False, None, False, frozenset(), None, 0, None)
    h.iniciar(CONFIG)
    h.cargar_preset(PRESET)
    h.bypass_bloque(TipoBloque.GATE, True)
    h.bypass_total(True)
    e = h.estado()
    assert e.corriendo and e.preset_activo == "d" and e.bypass_total
    assert e.bloques_en_bypass == frozenset({TipoBloque.GATE})
    h.bypass_bloque(TipoBloque.GATE, False)
    assert h.estado().bloques_en_bypass == frozenset()
    h.detener()
    assert not h.estado().corriendo


def test_host_falso_exige_iniciar_antes_de_cargar():
    with pytest.raises(ErrorDeHost, match="iniciar"):
        HostFalso().cargar_preset(PRESET)

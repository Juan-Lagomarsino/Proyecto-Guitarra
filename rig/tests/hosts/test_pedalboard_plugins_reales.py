"""Con los VST3 reales de %USERPROFILE%\\GuitarApp\\rig\\vst3 (se omite si no están)."""

from pathlib import Path

import numpy as np
import pytest
from dobles_pedalboard import StreamFalso

from guitarra_rig.config import RigSettings
from guitarra_rig.hosts import ConfigAudio
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.presets.cargar import cargar_preset
from guitarra_rig.presets.esquema import Preset

CARPETA = RigSettings(_env_file=None).vst3_dir
NECESARIOS = [
    "ZamGate",
    "ZamDelay",
    "TAL-Chorus-LX",
    "DragonflyHallReverb",
    "DragonflyRoomReverb",
    "ZaMaximX2",
    "LoudMax",
]
pytestmark = pytest.mark.skipif(
    not all((CARPETA / f"{n}.vst3").is_dir() for n in NECESARIOS),
    reason="faltan los VST3 reales del Rig",
)
pytest.importorskip("pedalboard")

CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))
PRESETS = Path(__file__).resolve().parents[2] / "presets" / "prueba"


@pytest.fixture
def host_real(tmp_path: Path):
    streams: list[StreamFalso] = []

    def fabrica(config, callback):
        streams.append(StreamFalso(config, callback))
        return streams[-1]

    settings = RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None)
    host = PedalboardHost(settings.model_copy(update={"vst3_dir_override": CARPETA}), fabrica)
    host.iniciar(CONFIG)
    yield host, streams[0]
    host.detener()


def preset_sin_nam() -> Preset:
    return Preset.model_validate(
        {
            "id": "real",
            "nombre": "Real",
            "estilo": "x",
            "bloques": [
                {"tipo": "gate", "plugin": "zam-gate", "parametros": {"threshold_db": -50.0}},
                {"tipo": "modulacion", "plugin": "tal-chorus-lx", "parametros": {"dry_wet": 5.0}},
                {"tipo": "delay", "plugin": "zam-delay", "parametros": {"time_ms": 300.0}},
                {"tipo": "reverb", "plugin": "dragonfly-hall", "parametros": {"decay_s": 1.0}},
                {"tipo": "limitador", "plugin": "zam-maximx2", "parametros": {}},
            ],
        }
    )


def test_cadena_mixta_mono_estereo_con_plugins_reales(host_real):
    host, stream = host_real
    host.cargar_preset(preset_sin_nam())
    seno = (0.3 * np.sin(2 * np.pi * 220 * np.arange(128) / 48000)).astype(np.float32)
    salida = None
    for _ in range(400):  # ~1 s: que el gate abra y la cola de los efectos se asiente
        salida = stream.tocar(seno[:, None])
    assert np.isfinite(salida).all()
    assert np.abs(salida).max() > 0.01
    assert host.estado().ultimo_error is None


def test_cambio_de_preset_y_bypass_con_plugins_reales(host_real):
    host, stream = host_real
    host.cargar_preset(preset_sin_nam())
    host.cargar_preset(cargar_preset(PRESETS / "directo.json"))
    assert host.ultimo_cambio_ms < 1000
    host.cargar_preset(preset_sin_nam())
    assert host.ultimo_cambio_ms < 1000  # con los plugins ya en el pool
    host.bypass_total(True)
    host.bypass_total(False)
    assert stream.iniciado


@pytest.mark.parametrize("nombre", ["clean-chorus", "crunch"])
def test_los_presets_de_prueba_aplican_sus_parametros_sin_el_bloque_nam(host_real, nombre):
    """Los nombres y rangos de `parametros` de los presets son los de los plugins reales."""
    host, _ = host_real
    original = cargar_preset(PRESETS / f"{nombre}.json")
    datos = original.model_dump(mode="json")
    datos["bloques"] = [b for b in datos["bloques"] if b["plugin"] != "nam"]
    datos["modelo_nam"] = datos["ir_caja"] = None
    host.cargar_preset(Preset.model_validate(datos))
    assert host.estado().preset_activo == nombre


def test_el_limitador_de_los_presets_no_pasa_del_techo_y_no_agrega_latencia(host_real):
    host, stream = host_real
    host.cargar_preset(cargar_preset(PRESETS / "directo.json"))
    pico = (3.98 * np.sin(2 * np.pi * 220 * np.arange(128) / 48000)).astype(np.float32)  # +12 dBFS
    maximo = 0.0
    for _ in range(40):
        maximo = max(maximo, float(np.abs(stream.tocar(pico[:, None])).max()))
    techo = 10 ** (-1.0 / 20)
    assert maximo <= techo * 1.01
    assert host.latencia_plugins_ms < 2.0

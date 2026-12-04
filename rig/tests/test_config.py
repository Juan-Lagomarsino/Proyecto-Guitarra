from pathlib import Path

from guitarra_rig.config import RigSettings


def test_directorio_base_por_defecto_en_home(monkeypatch, tmp_path):
    monkeypatch.delenv("GUITAR_RIG_DIR", raising=False)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = RigSettings(_env_file=None)
    assert settings.base_dir == Path.home() / "GuitarApp" / "rig"


def test_directorio_base_por_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("GUITAR_RIG_DIR", str(tmp_path / "otro"))
    settings = RigSettings(_env_file=None)
    assert settings.base_dir == tmp_path / "otro"


def test_subcarpetas_derivan_del_directorio_base(monkeypatch, tmp_path):
    monkeypatch.setenv("GUITAR_RIG_DIR", str(tmp_path))
    monkeypatch.delenv("GUITAR_RIG_VST3_DIR", raising=False)
    settings = RigSettings(_env_file=None)
    assert settings.vst3_dir == tmp_path / "vst3"
    assert settings.downloads_dir == tmp_path / "descargas"
    assert settings.models_dir == tmp_path / "models"


def test_vst3_dir_se_puede_pisar(monkeypatch, tmp_path):
    monkeypatch.setenv("GUITAR_RIG_DIR", str(tmp_path))
    monkeypatch.setenv("GUITAR_RIG_VST3_DIR", str(tmp_path / "plugins"))
    assert RigSettings(_env_file=None).vst3_dir == tmp_path / "plugins"


def test_valores_de_audio_por_defecto(monkeypatch):
    for nombre in (
        "GUITAR_RIG_ASIO_DRIVER",
        "GUITAR_RIG_GUITAR_CHANNEL",
        "GUITAR_RIG_SAMPLE_RATE",
        "GUITAR_RIG_BUFFER_SIZE",
        "GUITAR_RIG_MIC_CHANNEL",
    ):
        monkeypatch.delenv(nombre, raising=False)
    settings = RigSettings(_env_file=None)
    assert settings.asio_driver == "ASIO4ALL v2"
    assert settings.sample_rate == 48000
    assert settings.guitar_channel == 1  # entrada 2 de la UM2 (instrumento), base 0
    assert settings.mic_channel == 0
    assert settings.buffer_size == 128


def test_audio_por_entorno(monkeypatch):
    monkeypatch.setenv("GUITAR_RIG_ASIO_DRIVER", "FlexASIO")
    monkeypatch.setenv("GUITAR_RIG_GUITAR_CHANNEL", "0")
    monkeypatch.setenv("GUITAR_RIG_BUFFER_SIZE", "64")
    settings = RigSettings(_env_file=None)
    assert (settings.asio_driver, settings.guitar_channel, settings.buffer_size) == (
        "FlexASIO",
        0,
        64,
    )


def test_canales_de_salida_por_defecto():
    assert RigSettings(_env_file=None).output_channels == (0, 1)


def test_canales_de_salida_por_entorno(monkeypatch):
    monkeypatch.setenv("GUITAR_RIG_OUTPUT_CHANNELS", "2, 3")
    assert RigSettings(_env_file=None).output_channels == (2, 3)

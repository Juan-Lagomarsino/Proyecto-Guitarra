from pathlib import Path

import pytest
from dobles_pedalboard import EntornoFalso, TableroFalso

from guitarra_rig import __main__ as rig_cli
from guitarra_rig.config import RigSettings
from guitarra_rig.hosts import pedalboard_cli
from guitarra_rig.hosts.pedalboard_host import PedalboardHost

PRESET_DIRECTO = Path(__file__).resolve().parents[2] / "presets" / "prueba" / "directo.json"


@pytest.fixture
def entorno(tmp_path: Path) -> EntornoFalso:
    return EntornoFalso(tmp_path)


@pytest.fixture
def settings(entorno: EntornoFalso, tmp_path: Path) -> RigSettings:
    return RigSettings(
        GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3, _env_file=None
    )


def test_parametros_lista_nombre_valor_y_rango(entorno, settings, capsys):
    entorno.parametros_por_plugin["ZamGate.vst3"] = {"threshold_db": (-60.0, 0.0, -60.0)}
    codigo = pedalboard_cli.main_parametros(["zam-gate"], settings, entorno.cargador)
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "threshold_db" in salida and "-60" in salida and "rango -60 a 0" in salida


def test_parametros_de_plugin_faltante_da_error_claro(entorno, settings, capsys):
    entorno.desinstalar("ZamGate.vst3")
    assert pedalboard_cli.main_parametros(["zam-gate"], settings, entorno.cargador) == 1
    assert "ZamGate.vst3" in capsys.readouterr().out


def test_host_a_corre_el_preset_e_informa(entorno, settings, capsys):
    esperas: list[float] = []

    def fabrica(config: RigSettings) -> PedalboardHost:
        return PedalboardHost(
            config,
            fabrica_stream=entorno.fabrica_stream,
            cargador=entorno.cargador,
            fabrica_tablero=TableroFalso,
        )

    codigo = pedalboard_cli.main_host_a(
        ["--preset", str(PRESET_DIRECTO), "--segundos", "3"], settings, fabrica, esperas.append
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    assert esperas == [3.0]
    assert "Cortes: 0" in salida and "Latencia reportada" in salida
    assert "Latencia declarada por los plugins" in salida
    assert entorno.stream.cerrado


def test_host_a_con_driver_ausente_sale_con_error(entorno, settings, capsys):
    from guitarra_rig.errores import DriverNoDisponible

    entorno.error_de_stream = DriverNoDisponible("El driver ASIO 'X' no está instalado.")

    def fabrica(config: RigSettings) -> PedalboardHost:
        return PedalboardHost(config, fabrica_stream=entorno.fabrica_stream)

    codigo = pedalboard_cli.main_host_a(
        ["--preset", str(PRESET_DIRECTO), "--segundos", "1"], settings, fabrica, lambda s: None
    )
    assert codigo == 1
    assert "Error: El driver ASIO" in capsys.readouterr().out


def test_el_despacho_de_main_llega_a_los_comandos(monkeypatch):
    recibidos = []
    monkeypatch.setattr(pedalboard_cli, "main_host_a", lambda argv: recibidos.append(argv) or 0)
    monkeypatch.setattr(pedalboard_cli, "main_parametros", lambda argv: recibidos.append(argv) or 0)
    assert rig_cli.main(["host-a", "--preset", "x.json"]) == 0
    assert rig_cli.main(["parametros", "zam-gate"]) == 0
    assert recibidos == [["--preset", "x.json"], ["zam-gate"]]

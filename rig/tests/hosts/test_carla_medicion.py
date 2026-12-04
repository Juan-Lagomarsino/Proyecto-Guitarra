"""Latencia DERIVADA del host B: driver medido al mismo buffer + latencia de los plugins."""

import csv
from pathlib import Path

import numpy as np
import pytest
from dobles_pedalboard import EntornoFalso

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import PresetInvalido
from guitarra_rig.hosts import carla_cli, carla_medicion
from guitarra_rig.hosts.carla_medicion import (
    OpcionesDerivada,
    correr_medicion_derivada,
    latencia_de_plugins_muestras,
)
from guitarra_rig.hosts.contrato import ConfigAudio
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.presets.cargar import cargar_preset

PRESET_DIRECTO = Path(__file__).resolve().parents[2] / "presets" / "prueba" / "directo.json"
RETARDO_DRIVER = 700
LATENCIA_PLUGINS = 480


class GrabadorFalso:
    """Driver solo: devuelve la señal retrasada (un retardo por repetición)."""

    def __init__(self, retardos, ganancia=1.0, error=None):
        self.retardos = list(retardos)
        self.ganancia = ganancia
        self.error = error
        self.llamadas = 0
        self.nombre_dispositivo = "UM2 fake"

    def reproducir_y_grabar(self, senal, frecuencia):
        if self.error:
            raise self.error
        retardo = self.retardos[self.llamadas % len(self.retardos)]
        self.llamadas += 1
        grabado = np.zeros(len(senal))
        grabado[retardo:] = senal[: len(senal) - retardo] * self.ganancia
        return grabado


@pytest.fixture
def settings(tmp_path: Path) -> RigSettings:
    return RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None)


def _correr(settings, tmp_path, grabador, plugins=LATENCIA_PLUGINS, **cambios):
    creados: list[tuple[ConfigAudio, OpcionesDerivada]] = []

    def crear_grabador(config, opciones):
        creados.append((config, opciones))
        return grabador

    opciones = OpcionesDerivada(
        preset=PRESET_DIRECTO, repeticiones=4, salida_csv=tmp_path / "m.csv", **cambios
    )
    codigo = correr_medicion_derivada(
        opciones,
        settings,
        crear_grabador=crear_grabador,
        latencia_plugins=lambda s, preset: plugins,
    )
    return codigo, creados


def _filas(tmp_path):
    with (tmp_path / "m.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_el_valor_derivado_es_driver_mas_plugins_y_se_marca_derivado(settings, tmp_path, capsys):
    codigo, _ = _correr(settings, tmp_path, GrabadorFalso([RETARDO_DRIVER, RETARDO_DRIVER + 5]))
    assert codigo == 0
    filas = _filas(tmp_path)
    esperados = [RETARDO_DRIVER + LATENCIA_PLUGINS, RETARDO_DRIVER + 5 + LATENCIA_PLUGINS] * 2
    assert [int(f["retardo_muestras"]) for f in filas] == pytest.approx(esperados, abs=1)
    assert {f["metodo"] for f in filas} == {"derivado_cota_inferior"}
    assert {f["dispositivo"] for f in filas} == {"UM2 fake"}
    assert filas[0]["host"] == "host-b" and filas[0]["preset"] == "directo"
    assert filas[0]["latencia_plugins_ms"] == "10.000"
    salida = capsys.readouterr().out
    assert "DERIVADO" in salida and "no medido" in salida and "Mediana" in salida
    assert "cota inferior" in salida


def test_mide_el_driver_con_el_buffer_pedido_y_los_canales_de_la_sesion(settings, tmp_path):
    _, creados = _correr(settings, tmp_path, GrabadorFalso([RETARDO_DRIVER]), buffer=64)
    config, _opciones = creados[0]
    assert config.buffer == 64 and config.driver == settings.asio_driver
    assert config.canal_guitarra == settings.guitar_channel
    assert config.canales_salida[0] == 0  # loopback por defecto: salida L


def test_sin_chirp_no_inventa_numero_y_sale_con_2(settings, tmp_path, capsys):
    codigo, _ = _correr(settings, tmp_path, GrabadorFalso([RETARDO_DRIVER], ganancia=0.0))
    assert codigo == 2
    assert "loopback" in capsys.readouterr().err
    assert not (tmp_path / "m.csv").exists()


def test_un_driver_que_no_abre_sale_con_3(settings, tmp_path, capsys):
    grabador = GrabadorFalso([0], error=RuntimeError("ASIO ocupado"))
    codigo, _ = _correr(settings, tmp_path, grabador)
    assert codigo == 3
    assert "ASIO ocupado" in capsys.readouterr().err


def test_la_latencia_de_plugins_se_consulta_con_el_preset_cargado(tmp_path):
    entorno = EntornoFalso(tmp_path)
    settings = RigSettings(
        GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3, _env_file=None
    )

    def cargador(ruta):
        plugin = entorno.cargador(ruta)
        plugin.reported_latency_samples = LATENCIA_PLUGINS
        return plugin

    def fabrica_host(settings, fabrica_stream):
        return PedalboardHost(
            settings,
            fabrica_stream=fabrica_stream,
            cargador=cargador,
            fabrica_tablero=lambda activas, bloque: None,
        )

    preset = cargar_preset(PRESET_DIRECTO)
    muestras = latencia_de_plugins_muestras(settings, preset, fabrica_host=fabrica_host)
    assert muestras == LATENCIA_PLUGINS  # el limitador de `directo`


def test_un_preset_que_no_se_puede_cargar_falla_antes_de_tocar_el_audio(tmp_path):
    entorno = EntornoFalso(tmp_path)
    entorno.desinstalar("ZaMaximX2.vst3")
    settings = RigSettings(
        GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=entorno.carpeta_vst3, _env_file=None
    )
    llamadas = []
    opciones = OpcionesDerivada(preset=PRESET_DIRECTO, salida_csv=tmp_path / "m.csv")

    def fabrica_host(settings, fabrica_stream):
        return PedalboardHost(settings, fabrica_stream=fabrica_stream, cargador=entorno.cargador)

    with pytest.raises(Exception, match="ZaMaximX2"):
        correr_medicion_derivada(
            opciones,
            settings,
            crear_grabador=lambda *a: llamadas.append(a),
            latencia_plugins=lambda s, preset: latencia_de_plugins_muestras(
                s, preset, fabrica_host=fabrica_host
            ),
        )
    assert llamadas == []


def test_la_derivada_pide_al_menos_una_repeticion():
    with pytest.raises(ValueError, match="repetición"):
        OpcionesDerivada(preset=PRESET_DIRECTO, repeticiones=0)


def test_la_cli_de_host_b_delega_sin_lanzar_carla(monkeypatch, tmp_path):
    recibidas = []
    monkeypatch.setattr(
        carla_medicion,
        "correr_medicion_derivada",
        lambda opciones, settings, **kw: recibidas.append(opciones) or 0,
    )

    def no_debe_crear_carla(settings):
        raise AssertionError("la medición derivada no lanza Carla")

    codigo = carla_cli.main(
        [
            "--medir-latencia",
            "--preset",
            str(PRESET_DIRECTO),
            "--repeticiones",
            "7",
            "--canal-loopback-salida",
            "1",
            "--buffer",
            "256",
            "--salida-csv",
            str(tmp_path / "x.csv"),
        ],
        crear_host=no_debe_crear_carla,
        settings=RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None),
    )
    assert codigo == 0
    assert recibidas == [
        OpcionesDerivada(
            preset=PRESET_DIRECTO,
            repeticiones=7,
            canal_loopback_salida=1,
            buffer=256,
            salida_csv=tmp_path / "x.csv",
        )
    ]


def test_un_error_de_preset_en_la_cli_sale_con_1(monkeypatch, tmp_path):
    def falla(opciones, settings, **kw):
        raise PresetInvalido("preset roto")

    monkeypatch.setattr(carla_medicion, "correr_medicion_derivada", falla)
    salida = []
    codigo = carla_cli.main(
        ["--medir-latencia", "--preset", str(PRESET_DIRECTO)],
        crear_host=lambda s: None,
        imprimir=salida.append,
        settings=RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None),
    )
    assert codigo == 1 and "preset roto" in salida[0]


def test_la_ayuda_de_host_b_avisa_que_la_latencia_es_cota_inferior(capsys):
    with pytest.raises(SystemExit):
        carla_cli.main(["--help"])
    ayuda = " ".join(capsys.readouterr().out.split()).lower()
    assert "cota inferior" in ayuda and "no medido" in ayuda

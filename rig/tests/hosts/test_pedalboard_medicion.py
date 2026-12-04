"""Medición de latencia dentro del host A, con un stream falso de retardo conocido."""

import csv
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from dobles_pedalboard import EntornoFalso, StreamFalso

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDeHost
from guitarra_rig.hosts import pedalboard_cli, pedalboard_medicion
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.hosts.pedalboard_medicion import (
    ESTABILIZACION_S,
    OpcionesMedicion,
    correr_medicion,
)
from guitarra_rig.medicion.analisis import estimar_retardo
from guitarra_rig.medicion.senal import generar_senal_prueba

PRESET_DIRECTO = Path(__file__).resolve().parents[2] / "presets" / "prueba" / "directo.json"
FRECUENCIA = 48_000
LATENCIA_PLUGINS = 480  # muestras: 10 ms, lo que declara ZaMaximX2
RETARDO_DRIVER = 700  # muestras de salida + entrada del driver (el cable no agrega nada)
GANANCIA_CADENA = 0.25


class TableroConRetardo:
    """Cadena falsa: retrasa lo que declaran los plugins (como un limitador con lookahead)."""

    def __init__(self, instancias, max_frames: int = 0) -> None:
        self.retardo = sum(int(i.plugin.reported_latency_samples) for i in instancias)
        self._cola: np.ndarray | None = None

    def process(self, bloque: np.ndarray, frecuencia: float, reset: bool = False) -> np.ndarray:
        if self._cola is None:
            self._cola = np.zeros((bloque.shape[0], self.retardo), dtype=bloque.dtype)
        completo = np.concatenate([self._cola, bloque * GANANCIA_CADENA], axis=1)
        self._cola = completo[:, bloque.shape[1] :]
        return completo[:, : bloque.shape[1]]


class StreamConCable(StreamFalso):
    """Stream falso con cable de loopback: lo que sale por `canal_cable` entra a la guitarra
    `retardo` muestras después (retardo >= bloque, como en cualquier driver real)."""

    def __init__(
        self, config, callback, retardo, bloque, ganancia_cable=1.0, canal_cable=0, cortes_en=None
    ):
        super().__init__(config, callback)
        self.cortes_en = cortes_en or (lambda bloque: False)
        self.bloques = 0
        self.retardo, self.bloque = retardo, bloque
        self.ganancia_cable, self.canal_cable = ganancia_cable, canal_cable
        self.emitido = np.zeros(0, dtype=np.float32)
        self.salidas: list[np.ndarray] = []

    def avanzar(self, segundos: float) -> None:
        for _ in range(max(1, round(segundos * FRECUENCIA / self.bloque))):
            inicio = self.emitido.size
            entrada = np.zeros(self.bloque, dtype=np.float32)
            for n in range(self.bloque):
                origen = inicio + n - self.retardo
                if origen >= 0:
                    entrada[n] = self.emitido[origen] * self.ganancia_cable
            salida = self.tocar(entrada.reshape(-1, 1), input_overflow=self.cortes_en(self.bloques))
            self.bloques += 1
            self.salidas.append(salida)
            self.emitido = np.concatenate([self.emitido, salida[:, self.canal_cable]])


class Escenario:
    def __init__(self, tmp_path: Path, **opciones_stream) -> None:
        self.entorno = EntornoFalso(tmp_path)
        self.settings = RigSettings(
            GUITAR_RIG_DIR=tmp_path, GUITAR_RIG_VST3_DIR=self.entorno.carpeta_vst3, _env_file=None
        )
        self.opciones_stream = {"retardo": RETARDO_DRIVER, "bloque": 128, **opciones_stream}
        self.stream: StreamConCable | None = None
        self.tablero = TableroConRetardo
        self.callbacks_envueltos: list = []

    def cargador(self, ruta):
        plugin = self.entorno.cargador(ruta)
        plugin.reported_latency_samples = LATENCIA_PLUGINS
        return plugin

    def fabrica_host(self, settings, fabrica_stream):
        return PedalboardHost(
            settings,
            fabrica_stream=fabrica_stream,
            cargador=self.cargador,
            fabrica_tablero=self.tablero,
        )

    def abrir_stream(self, config, callback):
        self.stream = StreamConCable(config, callback, **self.opciones_stream)
        return self.stream

    def dormir(self, segundos: float) -> None:
        if self.stream is not None:
            self.stream.avanzar(segundos)

    def correr(self, tmp_path: Path, **cambios) -> int:
        opciones = OpcionesMedicion(
            preset=PRESET_DIRECTO,
            repeticiones=3,
            salida_csv=tmp_path / "m.csv",
            **cambios,
        )
        return correr_medicion(
            opciones,
            self.settings,
            fabrica_host=self.fabrica_host,
            abrir_stream=self.abrir_stream,
            dormir=self.dormir,
            nombre_dispositivo=lambda config: "UM2 (ASIO4ALL)",
        )


@pytest.fixture
def escenario(tmp_path: Path) -> Escenario:
    return Escenario(tmp_path)


def _filas(tmp_path: Path) -> list[dict[str, str]]:
    with (tmp_path / "m.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_mide_el_retardo_del_driver_mas_la_latencia_de_los_plugins(escenario, tmp_path, capsys):
    assert escenario.correr(tmp_path) == 0
    filas = _filas(tmp_path)
    assert len(filas) == 3
    for fila in filas:
        assert abs(int(fila["retardo_muestras"]) - (RETARDO_DRIVER + LATENCIA_PLUGINS)) <= 1
        assert fila["host"] == "host-a" and fila["preset"] == "directo"
        assert fila["metodo"] == "medido" and fila["latencia_plugins_ms"] == "10.000"
    salida = capsys.readouterr().out
    assert "Mediana" in salida and "medido" in salida and "CSV:" in salida


def test_con_directo_coincide_con_medir_latencia_del_driver_solo(escenario, tmp_path):
    # medir-latencia del driver solo, al mismo retardo, con el grabador falso del medidor
    senal = generar_senal_prueba(FRECUENCIA)
    grabado = np.zeros(len(senal))
    grabado[RETARDO_DRIVER:] = senal[: len(senal) - RETARDO_DRIVER]
    driver_solo = estimar_retardo(senal, grabado).retardo_muestras
    escenario.correr(tmp_path)
    for fila in _filas(tmp_path):
        assert abs(int(fila["retardo_muestras"]) - (driver_solo + LATENCIA_PLUGINS)) <= 1


def test_sin_plugins_con_latencia_mide_el_driver_solo(tmp_path):
    escenario = Escenario(tmp_path)
    escenario.cargador = lambda ruta: escenario.entorno.cargador(ruta)  # latencia declarada 0
    assert escenario.correr(tmp_path) == 0
    for fila in _filas(tmp_path):
        assert abs(int(fila["retardo_muestras"]) - RETARDO_DRIVER) <= 1
        assert fila["latencia_plugins_ms"] == "0.000"


def test_el_canal_de_loopback_nunca_recibe_la_salida_de_la_cadena(escenario, tmp_path):
    assert escenario.correr(tmp_path) == 0
    loopback = np.concatenate([s[:, 0] for s in escenario.stream.salidas])
    proceso = np.concatenate([s[:, 1] for s in escenario.stream.salidas])
    senal = generar_senal_prueba(FRECUENCIA).astype(np.float32)
    # solo el chirp crudo (amplitud 0,5), repetido, y silencio: nunca la cadena (x0,25)
    assert np.max(np.abs(loopback)) == pytest.approx(np.max(np.abs(senal)), rel=1e-3)
    inicio = estimar_retardo(senal, loopback.astype(np.float64)).retardo_muestras
    assert np.allclose(loopback[inicio : inicio + len(senal)], senal, atol=1e-6)
    # la salida procesada va al otro canal, atenuada por la cadena
    assert np.max(np.abs(proceso)) == pytest.approx(GANANCIA_CADENA * 0.5, rel=1e-2)


def test_sin_cable_no_inventa_un_numero_y_sale_con_2(tmp_path, capsys):
    escenario = Escenario(tmp_path, ganancia_cable=0.0)
    assert escenario.correr(tmp_path) == 2
    assert "loopback" in capsys.readouterr().err
    assert not (tmp_path / "m.csv").exists()
    assert escenario.stream.cerrado


def test_registra_el_buffer_efectivo_que_entrega_el_driver(tmp_path):
    escenario = Escenario(tmp_path, bloque=64)
    escenario.correr(tmp_path)
    assert {f["buffer_efectivo"] for f in _filas(tmp_path)} == {"64"}


def test_un_error_en_el_callback_sale_con_3_y_lo_dice(escenario, tmp_path, capsys):
    class TableroRoto:
        def __init__(self, instancias, max_frames=0):
            pass

        def process(self, bloque, frecuencia, reset=False):
            raise RuntimeError("plugin roto")

    escenario.tablero = TableroRoto
    assert escenario.correr(tmp_path) == 3
    assert "plugin roto" in capsys.readouterr().err
    assert escenario.stream.cerrado


def test_si_el_stream_no_entrega_audio_falla_claro(escenario, tmp_path):
    escenario.dormir = lambda segundos: None
    with pytest.raises(ErrorDeHost, match="no entregó audio"):
        escenario.correr(tmp_path)
    assert escenario.stream.cerrado


BLOQUES_DE_ESTABILIZACION = round(ESTABILIZACION_S * FRECUENCIA / 128)
BLOQUES_POR_REPETICION = 188  # 0,5 s a 48 kHz en bloques de 128


def _bloque_en_repeticion(repeticion: int, desplazamiento: int = 5) -> int:
    return BLOQUES_DE_ESTABILIZACION + repeticion * BLOQUES_POR_REPETICION + desplazamiento


def test_el_csv_lleva_cortes_cero_y_el_nombre_real_del_dispositivo(escenario, tmp_path):
    escenario.correr(tmp_path)
    filas = _filas(tmp_path)
    assert {f["cortes"] for f in filas} == {"0"}
    assert {f["dispositivo"] for f in filas} == {"UM2 (ASIO4ALL)"}


def test_una_repeticion_con_cortes_se_descarta_y_se_reintenta(tmp_path, capsys):
    corte = _bloque_en_repeticion(1)
    escenario = Escenario(tmp_path, cortes_en=lambda bloque: bloque == corte)
    assert escenario.correr(tmp_path) == 0
    filas = _filas(tmp_path)
    assert len(filas) == 3 and {f["cortes"] for f in filas} == {"0"}
    for fila in filas:
        assert abs(int(fila["retardo_muestras"]) - (RETARDO_DRIVER + LATENCIA_PLUGINS)) <= 1
    salida = capsys.readouterr().out
    assert "1 repetición" in salida and "1 reintentos" in salida


def test_con_cortes_que_no_se_van_sale_con_4_y_el_csv_los_muestra(tmp_path, capsys):
    escenario = Escenario(tmp_path, cortes_en=lambda bloque: bloque % 50 == 0)
    assert escenario.correr(tmp_path) == 4
    captura = capsys.readouterr()
    assert "medición con cortes, no válida" in captura.err
    assert "2 reintentos" in captura.out and "NO VÁLIDA" in captura.out
    assert all(int(f["cortes"]) > 0 for f in _filas(tmp_path))
    assert escenario.stream.cerrado


def test_los_canales_de_loopback_y_proceso_tienen_que_ser_distintos():
    with pytest.raises(ValueError, match="distintos"):
        OpcionesMedicion(preset=PRESET_DIRECTO, canal_loopback_salida=1, canal_proceso_salida=1)


def test_la_cli_de_host_a_delega_en_la_medicion(monkeypatch, tmp_path):
    recibidas = []
    monkeypatch.setattr(
        pedalboard_medicion,
        "correr_medicion",
        lambda opciones, settings, **kw: recibidas.append(opciones) or 0,
    )
    codigo = pedalboard_cli.main_host_a(
        [
            "--medir-latencia",
            "--preset",
            str(PRESET_DIRECTO),
            "--repeticiones",
            "5",
            "--canal-loopback-salida",
            "1",
            "--canal-proceso-salida",
            "0",
            "--buffer",
            "64",
            "--salida-csv",
            str(tmp_path / "x.csv"),
        ],
        RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None),
    )
    assert codigo == 0
    opciones = recibidas[0]
    assert opciones == OpcionesMedicion(
        preset=PRESET_DIRECTO,
        repeticiones=5,
        canal_loopback_salida=1,
        canal_proceso_salida=0,
        buffer=64,
        salida_csv=tmp_path / "x.csv",
    )


def test_sin_medir_latencia_los_argumentos_de_medicion_no_cambian_host_a(monkeypatch, tmp_path):
    esperas = []
    host = SimpleNamespace(
        iniciar=lambda config: None,
        cargar_preset=lambda preset: None,
        detener=lambda: None,
        estado=lambda: SimpleNamespace(cortes=0, latencia_reportada_ms=None, ultimo_error=None),
        cortes=SimpleNamespace(entrada=0, salida=0, tardios=0),
        latencia_plugins_ms=0.0,
        ultimo_cambio_ms=None,
    )
    codigo = pedalboard_cli.main_host_a(
        ["--preset", str(PRESET_DIRECTO), "--segundos", "2"],
        RigSettings(GUITAR_RIG_DIR=tmp_path, _env_file=None),
        lambda settings: host,
        esperas.append,
    )
    assert codigo == 0 and esperas == [2.0]

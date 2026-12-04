import csv
from datetime import UTC, datetime

from guitarra_rig.medicion.salida import (
    COLUMNAS_CSV,
    Configuracion,
    escribir_csv,
    ruta_csv_por_defecto,
)

CONFIG = Configuracion(
    driver="FlexASIO", dispositivo="UM2", buffer=128, frecuencia=48_000
)
FECHA = datetime(2026, 12, 4, 15, 30, 0, tzinfo=UTC)


def _primera_fila(destino):
    with destino.open(encoding="utf-8", newline="") as f:
        return next(csv.DictReader(f))


def test_csv_tiene_las_columnas_esperadas(tmp_path):
    destino = tmp_path / "sub" / "m.csv"
    escribir_csv(destino, CONFIG, [480, 500], FECHA)
    with destino.open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    assert COLUMNAS_CSV == (
        "fecha",
        "driver",
        "dispositivo",
        "buffer",
        "frecuencia",
        "repeticion",
        "retardo_muestras",
        "retardo_ms",
        "buffer_efectivo",
        "latencia_reportada_ms",
    )
    assert list(filas[0].keys()) == list(COLUMNAS_CSV)
    assert len(filas) == 2
    assert filas[0]["fecha"] == "2026-12-04T15:30:00+00:00"
    assert filas[1]["repeticion"] == "2"
    assert filas[0]["retardo_ms"] == "10.000"


def test_csv_incluye_buffer_efectivo_y_latencia_reportada(tmp_path):
    config = Configuracion(
        driver="FlexASIO",
        dispositivo="UM2",
        buffer=128,
        frecuencia=48_000,
        buffer_efectivo=256,
        latencia_reportada_ms=12.5,
    )
    escribir_csv(tmp_path / "m.csv", config, [480], FECHA)
    fila = _primera_fila(tmp_path / "m.csv")
    assert fila["buffer_efectivo"] == "256"
    assert fila["latencia_reportada_ms"] == "12.500"


def test_csv_deja_vacio_lo_que_no_se_pudo_leer(tmp_path):
    escribir_csv(tmp_path / "m.csv", CONFIG, [480], FECHA)
    fila = _primera_fila(tmp_path / "m.csv")
    assert fila["buffer_efectivo"] == "" and fila["latencia_reportada_ms"] == ""


def test_ruta_por_defecto(monkeypatch):
    monkeypatch.delenv("GUITAR_RIG_MEDICIONES", raising=False)
    ruta = ruta_csv_por_defecto(CONFIG, FECHA)
    assert ruta.name == "latencia-FlexASIO-128-20261204-153000.csv"
    assert ruta.parent.parts[-3:] == ("fases", "fase-4a", "mediciones")


def test_ruta_por_defecto_respeta_variable_de_entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("GUITAR_RIG_MEDICIONES", str(tmp_path))
    assert ruta_csv_por_defecto(CONFIG, FECHA).parent == tmp_path

"""Persistencia de la medición: CSV y ruta por defecto."""

import csv
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

COLUMNAS_CSV = (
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

VARIABLE_CARPETA = "GUITAR_RIG_MEDICIONES"

# rig/src/guitarra_rig/medicion/salida.py -> raíz del repo
_RAIZ_REPO = Path(__file__).resolve().parents[4]
_CARPETA_POR_DEFECTO = _RAIZ_REPO / "docs" / "fases" / "fase-4a" / "mediciones"


@dataclass(frozen=True)
class Configuracion:
    driver: str
    dispositivo: str
    buffer: int
    frecuencia: int
    buffer_efectivo: int | None = None
    latencia_reportada_ms: float | None = None


def _carpeta_mediciones() -> Path:
    configurada = os.environ.get(VARIABLE_CARPETA)
    return Path(configurada) if configurada else _CARPETA_POR_DEFECTO


def ruta_csv_por_defecto(config: Configuracion, fecha: datetime) -> Path:
    sello = fecha.strftime("%Y%m%d-%H%M%S")
    return (
        _carpeta_mediciones() / f"latencia-{config.driver}-{config.buffer}-{sello}.csv"
    )


def escribir_csv(
    destino: Path,
    config: Configuracion,
    retardos_muestras: Sequence[int],
    fecha: datetime,
) -> None:
    """`fecha` debe llevar zona horaria explícita (UTC o America/Montevideo)."""
    if fecha.tzinfo is None:
        raise ValueError("la fecha necesita zona horaria explícita")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(COLUMNAS_CSV)
        for numero, muestras in enumerate(retardos_muestras, start=1):
            milisegundos = muestras * 1000.0 / config.frecuencia
            escritor.writerow(
                [
                    fecha.isoformat(),
                    config.driver,
                    config.dispositivo,
                    config.buffer,
                    config.frecuencia,
                    numero,
                    muestras,
                    f"{milisegundos:.3f}",
                    _o_vacio(config.buffer_efectivo),
                    _o_vacio(config.latencia_reportada_ms, "{:.3f}"),
                ]
            )


def _o_vacio(valor: float | None, formato: str = "{}") -> str:
    return "" if valor is None else formato.format(valor)

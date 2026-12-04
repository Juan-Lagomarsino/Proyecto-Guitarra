"""Salida de la medición por host: tabla en castellano y CSV con host, preset y método.

La comparten el host A (medido desde adentro del callback) y el host B (derivado).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

from guitarra_rig.medicion.analisis import Aviso
from guitarra_rig.medicion.resumen import resumir
from guitarra_rig.medicion.salida import (
    Configuracion,
    escribir_csv,
    ruta_csv_por_defecto,
)
from guitarra_rig.medicion.tabla import (
    imprimir_avisos,
    imprimir_buffer_efectivo,
    imprimir_filas,
)

COLUMNAS_EXTRA = ("host", "preset", "metodo", "latencia_plugins_ms", "cortes")

AVISO_DERIVADO = (
    "COTA INFERIOR: no incluye buffers ni retardos propios de Carla; no comparar contra un "
    "valor medido como si fuera igual.\n"
    "DERIVADO, no medido: es la latencia del driver medida a este buffer más la latencia que "
    "declaran los plugins (no hay forma de grabar dentro de Carla con un solo cliente ASIO)."
)
AVISO_CORTES = "MEDICIÓN CON CORTES, NO VÁLIDA: quedaron repeticiones con cortes de audio."


class Metodo(Enum):
    MEDIDO = "medido"
    DERIVADO = "derivado_cota_inferior"


@dataclass(frozen=True)
class ResultadoHost:
    host: str
    preset: str
    metodo: Metodo
    latencia_plugins_ms: float
    config: Configuracion
    retardos_muestras: list[int]
    avisos: frozenset[Aviso]
    cortes: list[int] | None = None  # por repetición; None si no hay stream (host B)
    reintentos: int = 0
    descartadas: int = 0  # repeticiones descartadas por cortes en algún intento


def publicar(
    resultado: ResultadoHost,
    salida_csv: Path | None,
    imprimir: Callable[[str], None] = print,
    fecha: datetime | None = None,
) -> Path:
    """Escribe el CSV, imprime la tabla y devuelve la ruta del CSV."""
    fecha = fecha or datetime.now(UTC)
    destino = salida_csv or ruta_csv_por_defecto(resultado.config, fecha, resultado.host)
    extras = {
        "host": resultado.host,
        "preset": resultado.preset,
        "metodo": resultado.metodo.value,
        "latencia_plugins_ms": f"{resultado.latencia_plugins_ms:.3f}",
    }
    cortes = resultado.cortes
    por_fila = {
        "cortes": [str(c) for c in cortes]
        if cortes is not None
        else [""] * len(resultado.retardos_muestras)
    }
    escribir_csv(destino, resultado.config, resultado.retardos_muestras, fecha, extras, por_fila)
    _imprimir_tabla(resultado, imprimir)
    imprimir(f"CSV: {destino}")
    return destino


def _imprimir_tabla(resultado: ResultadoHost, imprimir: Callable[[str], None]) -> None:
    config = resultado.config
    medido = resultado.metodo is Metodo.MEDIDO
    etiqueta = "medido" if medido else "DERIVADO, no medido, cota inferior"
    imprimir(
        f"Latencia guitarra -> salida, {resultado.host}, preset {resultado.preset!r}, "
        f"driver {config.driver}, buffer {config.buffer} [método: {etiqueta}]"
    )
    imprimir_buffer_efectivo(config, imprimir)
    imprimir(f"Latencia declarada por los plugins: {resultado.latencia_plugins_ms:.1f} ms")
    imprimir_filas(
        resumir(resultado.retardos_muestras, config.frecuencia), config.frecuencia, imprimir
    )
    if resultado.metodo is Metodo.DERIVADO:
        imprimir(AVISO_DERIVADO)
    _imprimir_cortes(resultado, imprimir)
    imprimir_avisos(resultado.avisos, imprimir)


def _imprimir_cortes(resultado: ResultadoHost, imprimir: Callable[[str], None]) -> None:
    if resultado.reintentos:
        imprimir(
            f"Cortes de audio: {resultado.descartadas} repetición(es) descartada(s) y repetida(s), "
            f"{resultado.reintentos} reintentos."
        )
    if resultado.cortes and any(resultado.cortes):
        imprimir(AVISO_CORTES)

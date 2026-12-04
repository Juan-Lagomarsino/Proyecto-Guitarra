"""Resumen estadístico de N repeticiones de la medición."""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Resumen:
    repeticiones: int
    frecuencia: int
    mediana_muestras: float
    peor_muestras: int
    mejor_muestras: int

    def _ms(self, muestras: float) -> float:
        return muestras * 1000.0 / self.frecuencia

    @property
    def mediana_ms(self) -> float:
        return self._ms(self.mediana_muestras)

    @property
    def peor_ms(self) -> float:
        return self._ms(self.peor_muestras)

    @property
    def mejor_ms(self) -> float:
        return self._ms(self.mejor_muestras)


def resumir(retardos_muestras: Sequence[int], frecuencia: int) -> Resumen:
    if not retardos_muestras:
        raise ValueError("no hay repeticiones que resumir")
    return Resumen(
        repeticiones=len(retardos_muestras),
        frecuencia=frecuencia,
        mediana_muestras=statistics.median(retardos_muestras),
        peor_muestras=max(retardos_muestras),
        mejor_muestras=min(retardos_muestras),
    )

"""Estimación del retardo por correlación cruzada (dominio puro, solo numpy)."""

from dataclasses import dataclass
from enum import Enum

import numpy as np

UMBRAL_PICO_SOBRE_RUIDO = 12.0
# Correlación normalizada mínima entre la plantilla y la ventana grabada alineada.
# Vale 1 para una copia exacta y 0,5 equivale a una relación señal/ruido de
# unos -5 dB en la ventana: un cable con ruido fuerte todavía pasa, pero un
# click aislado (~0,05), un zumbido o ruido blanco (< 0,2) no.
UMBRAL_CORRELACION_NORMALIZADA = 0.5
UMBRAL_RECORTE = 0.99
UMBRAL_NIVEL_BAJO = 0.05


class Aviso(Enum):
    RECORTE = "recorte"
    NIVEL_BAJO = "nivel bajo"


class ImpulsoNoDetectado(Exception):
    """El pico de correlación no se distingue del ruido o no se parece a la señal."""


class RetardoFueraDeRango(Exception):
    """El retardo deja la señal cortada al final de la grabación: valor sesgado."""


@dataclass(frozen=True)
class Medicion:
    retardo_muestras: int
    avisos: tuple[Aviso, ...]


def _correlacion_cruzada(senal: np.ndarray, grabado: np.ndarray) -> np.ndarray:
    """corr[k] = sum_n grabado[n + k] * senal[n], para k >= 0."""
    tamano = 1 << (len(senal) + len(grabado)).bit_length()
    espectro = np.fft.rfft(grabado, tamano) * np.conj(np.fft.rfft(senal, tamano))
    return np.fft.irfft(espectro, tamano)[: len(grabado)]


def _avisos(grabado: np.ndarray) -> tuple[Aviso, ...]:
    pico = float(np.max(np.abs(grabado)))
    avisos = []
    if pico >= UMBRAL_RECORTE:
        avisos.append(Aviso.RECORTE)
    if pico < UMBRAL_NIVEL_BAJO:
        avisos.append(Aviso.NIVEL_BAJO)
    return tuple(avisos)


def _correlacion_normalizada(
    plantilla: np.ndarray, grabado: np.ndarray, retardo: int, pico: float
) -> float:
    ventana = grabado[retardo : retardo + len(plantilla)]
    # si la señal queda cortada al final, se compara solo la parte que entró
    normas = np.linalg.norm(plantilla[: len(ventana)]) * np.linalg.norm(ventana)
    return pico / normas if normas > 0 else 0.0


def estimar_retardo(senal: np.ndarray, grabado: np.ndarray) -> Medicion:
    """Retardo (en muestras) con que `grabado` contiene a `senal`; ±1 muestra."""
    plantilla = np.trim_zeros(senal, "b")
    correlacion = np.abs(_correlacion_cruzada(plantilla, grabado))
    retardo = int(np.argmax(correlacion))
    pico = float(correlacion[retardo])
    ruido = float(np.median(correlacion))
    if pico <= 1e-9 or pico < UMBRAL_PICO_SOBRE_RUIDO * ruido:
        raise ImpulsoNoDetectado("el pico de correlación no supera al ruido")
    normalizada = _correlacion_normalizada(plantilla, grabado, retardo, pico)
    if normalizada < UMBRAL_CORRELACION_NORMALIZADA:
        raise ImpulsoNoDetectado(
            f"lo grabado no se parece a la señal (correlación {normalizada:.2f})"
        )
    if retardo + len(plantilla) > len(grabado):
        raise RetardoFueraDeRango(
            f"el retardo ({retardo} muestras) corta la señal al final de la grabación"
        )
    return Medicion(retardo, _avisos(grabado))

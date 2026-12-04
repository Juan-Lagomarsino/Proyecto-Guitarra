"""Señal de prueba para medir la latencia de ida y vuelta.

Se usa un chirp corto en vez de un impulso de una muestra: un impulso puro
pierde casi toda su energía en el filtro de reconstrucción del conversor y
queda enterrado en el ruido; el chirp concentra más energía, atraviesa bien
el cable y su correlación con la plantilla da un pico agudo (precisión de
una muestra) con mucha relación señal/ruido.
"""

import numpy as np

AMPLITUD = 0.5
DURACION_CHIRP_S = 0.02
FRECUENCIA_INICIAL_HZ = 500.0
FRECUENCIA_FINAL_HZ = 10_000.0
DURACION_TOTAL_S = 0.5  # deja lugar a latencias de cientos de ms al final


def generar_senal_prueba(frecuencia: int) -> np.ndarray:
    """Chirp lineal con ventana de Hann seguido de silencio hasta completar el buffer."""
    muestras_chirp = round(DURACION_CHIRP_S * frecuencia)
    t = np.arange(muestras_chirp) / frecuencia
    barrido = (FRECUENCIA_FINAL_HZ - FRECUENCIA_INICIAL_HZ) / DURACION_CHIRP_S
    fase = 2 * np.pi * (FRECUENCIA_INICIAL_HZ * t + 0.5 * barrido * t**2)
    chirp = AMPLITUD * np.sin(fase) * np.hanning(muestras_chirp)
    senal = np.zeros(round(DURACION_TOTAL_S * frecuencia))
    senal[:muestras_chirp] = chirp
    return senal

"""Puerto hacia el audio real: el dominio no conoce sounddevice."""

from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class InfoBuffer:
    """Lo que el stream abierto informa (None si no se pudo leer).

    Con ASIO4ALL o FlexASIO el buffer real lo fija el driver (su panel o su
    configuración), no el que pedimos: por eso se registra aparte.
    """

    buffer_efectivo: int | None = None
    latencia_reportada_ms: float | None = None


class GrabadorDuplex(Protocol):
    """Opcionalmente expone `nombre_dispositivo` (str) e `info_buffer` (InfoBuffer)."""

    def reproducir_y_grabar(self, senal: np.ndarray, frecuencia: int) -> np.ndarray:
        """Reproduce `senal` (mono) y devuelve lo grabado en simultáneo, del mismo largo."""
        ...

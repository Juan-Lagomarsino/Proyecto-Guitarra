"""Grabador falso: aplica un retardo y ruido conocidos a lo que "reproduce"."""

import numpy as np
import pytest


class GrabadorFalso:
    def __init__(
        self,
        retardo: int | list[int] = 0,
        ruido: float = 0.0,
        ganancia: float = 1.0,
        semilla: int = 1,
        info_buffer=None,
    ) -> None:
        if info_buffer is not None:
            self.info_buffer = info_buffer
        self._retardos = [retardo] if isinstance(retardo, int) else list(retardo)
        self._ruido = ruido
        self._ganancia = ganancia
        self._rng = np.random.default_rng(semilla)
        self.llamadas = 0

    def reproducir_y_grabar(self, senal: np.ndarray, frecuencia: int) -> np.ndarray:
        retardo = self._retardos[self.llamadas % len(self._retardos)]
        self.llamadas += 1
        grabado = np.zeros(len(senal))
        grabado[retardo:] = senal[: len(senal) - retardo] * self._ganancia
        if self._ruido:
            grabado += self._rng.normal(0.0, self._ruido, len(senal))
        return np.clip(grabado, -1.0, 1.0)


@pytest.fixture
def falso():
    return GrabadorFalso

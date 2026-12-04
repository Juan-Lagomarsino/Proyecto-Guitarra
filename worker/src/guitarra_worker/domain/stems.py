"""Mezcla de pistas separadas (dominio puro: solo numpy, nada de Demucs ni de archivos)."""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

CEILING = 1.0  # 0 dBFS
GUITAR = "guitar"


@dataclass(frozen=True)
class SeparatedStems:
    """Pistas separadas de una canción: nombre -> audio `(canales, muestras)`, y su frecuencia."""

    tracks: dict[str, np.ndarray]
    sample_rate: int


def mix_without(
    tracks: Mapping[str, np.ndarray], excluded: str, ceiling: float = CEILING
) -> np.ndarray:
    """Suma de todas las pistas menos `excluded`, con el nivel bajado si pasa de `ceiling`.

    Cada pista tiene forma `(canales, muestras)`. Si el pico de la suma supera el techo se aplica
    una única ganancia a toda la señal (no se recorta); si no lo supera, queda como está.

    Raises: ValueError si falta la pista a excluir, no quedan otras o las formas no coinciden.
    """
    if excluded not in tracks:
        raise ValueError(f"No hay una pista '{excluded}' (hay: {', '.join(tracks) or 'ninguna'})")
    others = [track for name, track in tracks.items() if name != excluded]
    if not others:
        raise ValueError(f"No hay otras pistas además de '{excluded}'")
    if len({track.shape for track in others}) != 1:
        raise ValueError("Las pistas tienen distinta forma (canales o largo)")
    mix = np.sum(others, axis=0, dtype=np.float32)
    peak = float(np.abs(mix).max()) if mix.size else 0.0
    if peak > ceiling:
        mix *= np.float32(ceiling / peak)
    return mix

"""Rutas y canciones compartidas por los scripts del spike F3-T01 (audio fuera del repo)."""

import os
from pathlib import Path

CACHE = Path(os.environ.get("GUITAR_CACHE_DIR", Path.home() / "GuitarApp" / "cache"))
SPIKE = (
    CACHE / "spike"
)  # los 5 WAV 48 kHz del spike de análisis (Flaca == <cache>/UCF9oHXhDMU/original.wav)
SALIDA = CACHE / "f3-spike"  # stems, recortes y render de Rubber Band: nunca dentro del repo
CANCIONES = [
    "flaca",
    "de-musica-ligera",
    "boys-dont-cry",
    "no-voy-en-tren",
    "cerca-del-fuego",
]

STEMS_6 = {"drums", "bass", "other", "vocals", "guitar", "piano"}  # pistas de htdemucs_6s

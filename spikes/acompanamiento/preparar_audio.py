"""Prepara el audio de la página de escucha (todo fuera del repo, en <SALIDA>/clips).

Uso: python preparar_audio.py clips   # recortes de 30 s del original + plan B (ffmpeg)
     python preparar_audio.py stems   # recortes de 30 s de las mezclas de Demucs
"""

import os
import shutil
import subprocess
import sys

import numpy as np
import soundfile as sf

from comun import CANCIONES, SALIDA, SPIKE, STEMS_6

INICIO_S = 60  # un tramo con la banda completa, lejos de la intro
DURACION_S = 30
SR = 44100
CLIPS = SALIDA / "clips"
FFMPEG = os.environ.get("GUITAR_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def ffmpeg(*args: str) -> None:
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def senales_de_prueba() -> None:
    """Clics cada 1 s (posición, empalme) y seno de 440 Hz (clics del lazo), más su plan B."""
    t = np.arange(DURACION_S * SR) / SR
    clics = np.zeros_like(t)
    n_clic = int(0.002 * SR)
    pulso = 0.9 * np.hanning(n_clic) * np.sin(2 * np.pi * 2000 * np.arange(n_clic) / SR)
    for segundo in range(1, DURACION_S):
        clics[segundo * SR : segundo * SR + n_clic] = pulso
    señales = {"click": clics, "tono": 0.5 * np.sin(2 * np.pi * 440 * t)}
    for nombre, x in señales.items():
        destino = CLIPS / f"{nombre}-30s.wav"
        sf.write(destino, np.stack([x, x], axis=1), SR, subtype="PCM_16")
        for pct in (50, 75):
            ffmpeg(
                "-i",
                str(destino),
                "-af",
                f"rubberband=tempo={pct / 100}",
                "-c:a",
                "pcm_s16le",
                str(CLIPS / f"{nombre}-30s-x{pct}.wav"),
            )


def clips() -> None:
    CLIPS.mkdir(parents=True, exist_ok=True)
    senales_de_prueba()
    for cancion in CANCIONES:
        destino = CLIPS / f"{cancion}-30s.wav"
        ffmpeg(
            "-ss",
            str(INICIO_S),
            "-t",
            str(DURACION_S),
            "-i",
            str(SPIKE / f"{cancion}.wav"),
            "-ar",
            str(SR),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(destino),
        )
        for pct in (
            50,
            75,
        ):  # plan B: render fijo en el worker (aquí con el filtro rubberband de ffmpeg)
            ffmpeg(
                "-i",
                str(destino),
                "-af",
                f"rubberband=tempo={pct / 100}",
                "-c:a",
                "pcm_s16le",
                str(CLIPS / f"{cancion}-30s-x{pct}.wav"),
            )


def stems() -> None:
    inicio, fin = INICIO_S * SR, (INICIO_S + DURACION_S) * SR
    for cancion in CANCIONES:
        base = SALIDA / "demucs" / "htdemucs_6s" / cancion
        pistas = {
            p.stem: sf.read(p, dtype="float32")[0] for p in base.glob("*.wav") if p.stem in STEMS_6
        }
        todas = sum(pistas.values())
        mezclas = {
            "singuitarra": todas - pistas["guitar"],
            "sinvoz": todas - pistas["vocals"],
            "guitarra": pistas["guitar"],
        }
        for nombre, x in mezclas.items():
            sf.write(
                CLIPS / f"{cancion}-30s-{nombre}.wav",
                x[inicio:fin].clip(-1, 1),
                SR,
                subtype="PCM_16",
            )
        for nombre in ("singuitarra", "sinvoz"):  # canción entera, para medir acordes
            sf.write(
                base / f"{nombre}.wav",
                mezclas[nombre].clip(-1, 1),
                SR,
                subtype="PCM_16",
            )
        base4 = (
            SALIDA / "demucs" / "htdemucs" / cancion
        )  # modelo de 4 pistas: la guitarra queda dentro de "other"
        if base4.exists():
            sin_voz4 = sum(
                sf.read(base4 / f"{p}.wav", dtype="float32")[0] for p in ("drums", "bass", "other")
            )
            sf.write(base4 / "sinvoz.wav", sin_voz4.clip(-1, 1), SR, subtype="PCM_16")
            sf.write(
                CLIPS / f"{cancion}-30s-sinvoz4.wav",
                sin_voz4[inicio:fin].clip(-1, 1),
                SR,
                subtype="PCM_16",
            )


if __name__ == "__main__":
    {"clips": clips, "stems": stems}[sys.argv[1]]()

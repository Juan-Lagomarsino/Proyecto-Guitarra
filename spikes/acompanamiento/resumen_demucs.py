"""Junta las mediciones de Demucs (tiempo, RAM), la energía por pista y la fidelidad de la suma.

Uso: python resumen_demucs.py   -> resultados/demucs.json
"""

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from comun import CANCIONES, SALIDA, SPIKE

MODELOS = ["htdemucs_6s", "htdemucs"]


def rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x**2)) + 1e-9))


def main() -> None:
    salida: dict = {}
    for modelo in MODELOS:
        salida[modelo] = {}
        for cancion in CANCIONES:
            carpeta = SALIDA / "demucs" / modelo / cancion
            datos = json.loads((carpeta / "resultado.json").read_text(encoding="utf-8"))
            pistas = {
                p.stem: sf.read(p, dtype="float32")
                for p in carpeta.glob("*.wav")
                if p.stem in {"drums", "bass", "other", "vocals", "guitar", "piano"}
            }
            suma = sum(x for x, _ in pistas.values())
            original, sr = sf.read(SPIKE / f"{cancion}.wav", dtype="float32")
            if sr != 44100:  # demucs trabaja a 44.1 kHz: se compara contra el original remuestreado
                import julius
                import torch

                original = (
                    julius.resample_frac(torch.from_numpy(original.T.copy()), sr, 44100).numpy().T
                )
            n = min(len(original), len(suma))
            error = original[:n] - suma[:n]
            datos["snr_suma_vs_original_db"] = round(rms_db(original[:n]) - rms_db(error), 1)
            datos["nivel_pistas_db"] = {
                nombre: round(rms_db(x), 1) for nombre, (x, _) in pistas.items()
            }
            datos["nivel_mezcla_db"] = round(rms_db(original[:n]), 1)
            salida[modelo][cancion] = datos
    destino = Path(__file__).parent / "resultados" / "demucs.json"
    destino.parent.mkdir(exist_ok=True)
    destino.write_text(json.dumps(salida, indent=2), encoding="utf-8")
    for modelo, por_cancion in salida.items():
        for cancion, d in por_cancion.items():
            print(
                modelo,
                cancion,
                d["duracion_s"],
                d["tiempo_s"],
                d["x_tiempo_real"],
                d["ram_pico_mb"],
                d["snr_suma_vs_original_db"],
                d["nivel_pistas_db"],
            )


if __name__ == "__main__":
    main()

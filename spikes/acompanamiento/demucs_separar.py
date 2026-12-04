"""Separa UNA canción con UN modelo de Demucs y mide tiempo y RAM pico (un proceso por corrida).

Uso: python demucs_separar.py <modelo> <cancion> [--device cpu] [--segundos N]
Salida: <SALIDA>/demucs/<modelo>/<cancion>/<stem>.wav + resultado.json
"""

import argparse
import ctypes
import json
import time
from ctypes import wintypes

import soundfile as sf
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model

from comun import SALIDA, SPIKE


def ram_pico_mb() -> float:
    """PeakWorkingSetSize del proceso (Windows), en MB."""

    class Contadores(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t)
            for n in (
                "PeakWorkingSetSize WorkingSetSize QuotaPeakPagedPoolUsage QuotaPagedPoolUsage "
                "QuotaPeakNonPagedPoolUsage QuotaNonPagedPoolUsage PagefileUsage PeakPagefileUsage"
            ).split()
        ]

    c = Contadores()
    c.cb = ctypes.sizeof(c)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.PeakWorkingSetSize / 2**20


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("modelo")
    p.add_argument("cancion")
    p.add_argument("--device", default="cpu")
    p.add_argument("--segundos", type=float, default=0, help="recorta al inicio (0 = entera)")
    p.add_argument("--salida", default="demucs", help="subcarpeta de SALIDA")
    a = p.parse_args()

    modelo = get_model(a.modelo)
    modelo.eval()
    sr = modelo.samplerate
    datos, sr_in = sf.read(SPIKE / f"{a.cancion}.wav", dtype="float32", always_2d=True)
    audio = torch.from_numpy(datos.T.copy())
    if sr_in != sr:
        import julius

        audio = julius.resample_frac(audio, sr_in, sr)
    if a.segundos:
        audio = audio[:, : int(a.segundos * sr)]
    duracion = audio.shape[1] / sr
    ref = audio.mean(0)
    audio = (audio - ref.mean()) / (ref.std() + 1e-8)

    dispositivo = torch.device(a.device)
    t0 = time.perf_counter()
    with torch.no_grad():
        stems = apply_model(
            modelo,
            audio[None],
            device=dispositivo,
            split=True,
            overlap=0.25,
            progress=False,
        )[0]
    segundos = time.perf_counter() - t0
    stems = stems.cpu() * (ref.std() + 1e-8) + ref.mean()

    carpeta = SALIDA / a.salida / a.modelo / a.cancion
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre, x in zip(modelo.sources, stems, strict=True):
        sf.write(carpeta / f"{nombre}.wav", x.T.numpy().clip(-1, 1), sr, subtype="PCM_16")
    resultado = {
        "modelo": a.modelo,
        "cancion": a.cancion,
        "device": a.device,
        "duracion_s": round(duracion, 1),
        "tiempo_s": round(segundos, 1),
        "x_tiempo_real": round(segundos / duracion, 2),
        "ram_pico_mb": round(ram_pico_mb()),
        "stems": list(modelo.sources),
    }
    (carpeta / "resultado.json").write_text(json.dumps(resultado, indent=2), encoding="utf-8")
    print(json.dumps(resultado))


if __name__ == "__main__":
    main()

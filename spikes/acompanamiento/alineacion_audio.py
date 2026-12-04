r"""F3-T11b: alineación del audio que sirve la API.

Para cada canción baja con GET el original.ogg y el no_guitar.ogg (probando de paso Range: 206 con
Content-Range), los decodifica con ffmpeg a mono 48 kHz y mide por correlación cruzada, en tres
tramos de 20 s (inicio, medio y final, para detectar deriva):

- desfase del original.ogg contra el original.wav de la caché del worker (debe ser < 10 ms);
- desfase y correlación del no_guitar.ogg contra el original.ogg (misma grabación: lag ~ 0 y
  correlación alta; si es otra grabación, la correlación cae y las duraciones no coinciden).

Uso (desde worker/, con su venv):

    .\.venv\Scripts\python ..\spikes\acompanamiento\alineacion_audio.py ID=CARPETA ...

Lee GUITAR_API_URL y GUITAR_API_TOKEN del .env de la raíz. No imprime el token.
"""

import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import correlate

RAIZ = Path(__file__).resolve().parents[2]
CACHE = Path.home() / "GuitarApp" / "cache"
SR = 48000
TRAMO_S = 20


def leer_env() -> dict[str, str]:
    pares = (
        linea.strip().split("=", 1)
        for linea in (RAIZ / ".env").read_text(encoding="utf-8").splitlines()
        if "=" in linea and not linea.startswith("#")
    )
    return dict(pares)


def pedir(url: str, token: str, rango: str | None = None) -> tuple[int, dict[str, str], bytes]:
    headers = {"Authorization": f"Bearer {token}"}
    if rango:
        headers["Range"] = rango
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as r:
        return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()


def decodificar(ogg: Path) -> np.ndarray:
    wav = ogg.with_suffix(".dec.wav")
    comando = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(ogg)]
    subprocess.run([*comando, "-ac", "1", "-ar", str(SR), str(wav)], check=True)
    datos, _ = sf.read(wav, dtype="float32")
    return datos


def comparar(ref: np.ndarray, otro: np.ndarray, inicio_s: float) -> tuple[float, float]:
    """Desfase en ms (> 0: `otro` llega tarde) y correlación normalizada en el mejor desfase."""
    a = int(inicio_s * SR)
    n = TRAMO_S * SR
    x, y = ref[a : a + n], otro[a : a + n]
    corr = correlate(y, x, mode="full", method="fft")
    mejor = int(np.argmax(corr))
    norma = float(np.sqrt(np.sum(x**2) * np.sum(y**2))) or 1.0
    return (mejor - (len(x) - 1)) / SR * 1000, float(corr[mejor]) / norma


def tramos(ref: np.ndarray, otro: np.ndarray) -> list[tuple[float, float]]:
    n = min(len(ref), len(otro))
    dur = n / SR
    puntos = [2, dur / 2 - TRAMO_S / 2, dur - TRAMO_S - 2]
    return [comparar(ref[:n], otro[:n], p) for p in puntos]


def formato(resultados: list[tuple[float, float]]) -> str:
    lags = " / ".join(f"{lag:+.2f}" for lag, _ in resultados)
    corrs = " / ".join(f"{c:.3f}" for _, c in resultados)
    return f"desfase inicio/medio/fin {lags} ms; correlación {corrs}"


def bajar(base: str, token: str, song_id: str, tipo: str, destino: Path) -> tuple[int, int, str]:
    url = f"{base}/api/v1/songs/{song_id}/audio/{tipo}"
    estado, _, cuerpo = pedir(url, token)
    destino.write_bytes(cuerpo)
    parcial, cabeceras, trozo = pedir(url, token, "bytes=0-1023")
    return (
        estado,
        len(cuerpo),
        f"Range {parcial} ({len(trozo)} B, {cabeceras.get('content-range')})",
    )


def main() -> int:
    env = leer_env()
    base = env.get("GUITAR_API_URL", "http://localhost:8000")
    for par in sys.argv[1:]:
        song_id, carpeta = par.split("=", 1)
        with tempfile.TemporaryDirectory() as tmp:
            ogg_orig, ogg_sin = Path(tmp) / "original.ogg", Path(tmp) / "no_guitar.ogg"
            estado, peso, rango = bajar(
                base, env["GUITAR_API_TOKEN"], song_id, "original", ogg_orig
            )
            print(f"cancion {song_id} ({carpeta}): GET original {estado}, {peso} B, {rango}")
            wav = sf.read(CACHE / carpeta / "original.wav", dtype="float32")[0]
            wav = wav.mean(axis=1) if wav.ndim > 1 else wav
            orig = decodificar(ogg_orig)
            print(
                f"  original.ogg vs original.wav (wav {len(wav) / SR:.2f} s, "
                f"ogg {len(orig) / SR:.2f} s): {formato(tramos(wav, orig))}"
            )
            estado, peso, rango = bajar(
                base, env["GUITAR_API_TOKEN"], song_id, "no_guitar", ogg_sin
            )
            sin = decodificar(ogg_sin)
            print(
                f"  no_guitar.ogg vs original.ogg (GET {estado}, {peso} B, {rango}; "
                f"no_guitar {len(sin) / SR:.2f} s): {formato(tramos(orig, sin))}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Acordes de BTC sobre la mezcla original y sobre mezclas separadas por Demucs (ADR 0007).

Reusa BTC y la métrica de spikes/analisis (ADR 0006). Escribe resultados/acordes_sin_voz.json.
Uso: python acordes_sin_voz.py
"""

import json
import sys
import time
from pathlib import Path

import soundfile as sf

from comun import CANCIONES, SALIDA, SPIKE

ANALISIS = Path(__file__).resolve().parents[1] / "analisis"
sys.path.insert(0, str(ANALISIS))

from acordes_btc import cargar, reconocer  # noqa: E402
from evaluar_acordes import (  # noqa: E402
    UMBRAL,
    cargar_referencia,
    limpiar_detectado,
    normalizar,
    puntaje_seccion,
)

TMP = SALIDA / "acordes-tmp"
HOP_S = 0.1


def mezclas(cancion: str) -> dict[str, Path]:
    """Rutas de WAV por variante; las combinaciones de pistas se escriben en TMP."""
    base = SALIDA / "demucs" / "htdemucs_6s" / cancion
    pistas = {
        p.stem: sf.read(p, dtype="float32")
        for p in base.glob("[a-z]*.wav")
        if p.stem in {"drums", "bass", "other", "vocals", "guitar", "piano"}
    }
    sr = next(iter(pistas.values()))[1]
    suma = lambda *nombres: sum(pistas[n][0] for n in nombres)  # noqa: E731
    variantes = {
        "sin_voz": suma("drums", "bass", "other", "guitar", "piano"),
        "sin_guitarra": suma("drums", "bass", "other", "vocals", "piano"),
        "armonica": suma("bass", "other", "guitar", "piano"),  # sin voz ni batería
    }
    TMP.mkdir(parents=True, exist_ok=True)
    rutas = {"original": SPIKE / f"{cancion}.wav"}
    for nombre, x in variantes.items():
        rutas[nombre] = TMP / f"{cancion}-{nombre}.wav"
        sf.write(rutas[nombre], x.clip(-1, 1), sr, subtype="PCM_16")
    return rutas


def acuerdo_temporal(a: list, b: list, duracion: float) -> float:
    """Fracción del tiempo con el mismo (raíz, mayor/menor) entre dos líneas de acordes."""

    def en(tramos, t):
        for ini, fin, etiqueta in tramos:
            if ini <= t < fin:
                return normalizar(etiqueta)
        return None

    pasos = [i * HOP_S for i in range(int(duracion / HOP_S))]
    return sum(en(a, t) == en(b, t) and en(a, t) is not None for t in pasos) / len(pasos)


def metrica(tramos: list, slug: str) -> dict | None:
    ref = cargar_referencia(slug)
    if (
        ref is None or not ref["secciones"]
    ):  # cerca-del-fuego: la fixture no trae acordes por sección
        return None
    detectado = limpiar_detectado(tramos)
    puntajes = [puntaje_seccion(a, detectado, ref["capo"]) for _, a in ref["secciones"]]
    return {
        "secciones": len(puntajes),
        "coincide": round(sum(p >= UMBRAL for p in puntajes) / len(puntajes), 3),
        "exacta": round(sum(p >= 1.0 for p in puntajes) / len(puntajes), 3),
        "puntaje_medio": round(sum(puntajes) / len(puntajes), 3),
    }


if __name__ == "__main__":
    config, modelo, media, desv, etiquetas = cargar(voca=True)
    salida = {}
    for cancion in CANCIONES:
        salida[cancion] = {}
        lineas = {}
        for variante, ruta in mezclas(cancion).items():
            t0 = time.perf_counter()
            lineas[variante] = reconocer(ruta, config, modelo, media, desv, etiquetas)
            segundos = time.perf_counter() - t0
            salida[cancion][variante] = {
                "btc_s": round(segundos, 1),
                "metrica": metrica(lineas[variante], cancion),
            }
            print(cancion, variante, salida[cancion][variante], flush=True)
        duracion = lineas["original"][-1][1]
        for variante in lineas:
            if variante != "original":
                salida[cancion][variante]["acuerdo_con_original"] = round(
                    acuerdo_temporal(lineas["original"], lineas[variante], duracion), 3
                )
    destino = Path(__file__).parent / "resultados" / "acordes_sin_voz.json"
    destino.parent.mkdir(exist_ok=True)
    destino.write_text(json.dumps(salida, indent=2, ensure_ascii=False), encoding="utf-8")
    print("listo:", destino)

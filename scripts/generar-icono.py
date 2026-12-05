"""Genera scripts/assets/guitarra.ico: una púa ámbar sobre el fondo oscuro de la UI.

Solo biblioteca estándar (sin Pillow). Colores de ui/src/theme/tokens.css.
Uso: python scripts/generar-icono.py
"""

import math
import struct
import zlib
from pathlib import Path

FONDO = (0x14, 0x12, 0x1F, 255)  # --bg
PUA = (0xFF, 0xB5, 0x34, 255)  # --accent
AGUJERO = (0x1B, 0x14, 0x05, 255)  # --accent-ink
TAMANIOS = (16, 32, 48, 64, 256)
SUBMUESTRAS = 3  # supersampling NxN para suavizar bordes

# Triángulo de la púa en coordenadas 0..1 (punta hacia abajo) y radio de redondeo.
TRIANGULO = ((0.2, 0.22), (0.8, 0.22), (0.5, 0.82))
REDONDEO = 0.09
AGUJERO_CENTRO = (0.5, 0.42)
AGUJERO_RADIO = 0.055
ESQUINA_FONDO = 0.2


def _distancia_segmento(p, a, b):
    ax, ay = a
    abx, aby = b[0] - ax, b[1] - ay
    t = ((p[0] - ax) * abx + (p[1] - ay) * aby) / (abx * abx + aby * aby)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (ax + t * abx), p[1] - (ay + t * aby))


def _dentro_triangulo(p, tri):
    signos = []
    for i in range(3):
        a, b = tri[i], tri[(i + 1) % 3]
        signos.append((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0)
    return all(signos) or not any(signos)


def _centroide(tri):
    return (sum(v[0] for v in tri) / 3, sum(v[1] for v in tri) / 3)


def _encoger(tri, delta):
    """Acerca cada vértice al centroide `delta` unidades (aprox. para un triángulo isósceles)."""
    cx, cy = _centroide(tri)
    res = []
    for x, y in tri:
        d = math.hypot(x - cx, y - cy)
        k = (d - delta) / d
        res.append((cx + (x - cx) * k, cy + (y - cy) * k))
    return tuple(res)


def _en_pua(p, nucleo):
    if _dentro_triangulo(p, nucleo):
        return True
    return min(_distancia_segmento(p, nucleo[i], nucleo[(i + 1) % 3]) for i in range(3)) <= REDONDEO


def _en_fondo(p):
    x, y = p
    dx = max(ESQUINA_FONDO - x, 0, x - (1 - ESQUINA_FONDO))
    dy = max(ESQUINA_FONDO - y, 0, y - (1 - ESQUINA_FONDO))
    return math.hypot(dx, dy) <= ESQUINA_FONDO


def _color_en(p, nucleo):
    if not _en_fondo(p):
        return (0, 0, 0, 0)
    if math.hypot(p[0] - AGUJERO_CENTRO[0], p[1] - AGUJERO_CENTRO[1]) <= AGUJERO_RADIO:
        return AGUJERO
    return PUA if _en_pua(p, nucleo) else FONDO


def _pixel(x, y, tam, nucleo):
    acumulado = [0, 0, 0, 0]
    for sy in range(SUBMUESTRAS):
        for sx in range(SUBMUESTRAS):
            p = ((x + (sx + 0.5) / SUBMUESTRAS) / tam, (y + (sy + 0.5) / SUBMUESTRAS) / tam)
            r, g, b, a = _color_en(p, nucleo)
            acumulado[0] += r * a
            acumulado[1] += g * a
            acumulado[2] += b * a
            acumulado[3] += a
    n = SUBMUESTRAS * SUBMUESTRAS
    alfa = acumulado[3]
    if alfa == 0:
        return (0, 0, 0, 0)
    return (
        round(acumulado[0] / alfa),
        round(acumulado[1] / alfa),
        round(acumulado[2] / alfa),
        round(alfa / n),
    )


def _chunk(tipo, datos):
    cuerpo = tipo + datos
    return struct.pack(">I", len(datos)) + cuerpo + struct.pack(">I", zlib.crc32(cuerpo))


def _png(tam):
    nucleo = _encoger(TRIANGULO, REDONDEO)
    filas = bytearray()
    for y in range(tam):
        filas.append(0)
        for x in range(tam):
            filas.extend(_pixel(x, y, tam, nucleo))
    cabecera = struct.pack(">IIBBBBB", tam, tam, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", cabecera)
        + _chunk(b"IDAT", zlib.compress(bytes(filas), 9))
        + _chunk(b"IEND", b"")
    )


def construir_ico():
    imagenes = [(tam, _png(tam)) for tam in TAMANIOS]
    salida = bytearray(struct.pack("<HHH", 0, 1, len(imagenes)))
    desplazamiento = 6 + 16 * len(imagenes)
    for tam, datos in imagenes:
        lado = 0 if tam >= 256 else tam
        salida += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(datos), desplazamiento)
        desplazamiento += len(datos)
    for _, datos in imagenes:
        salida += datos
    return bytes(salida)


if __name__ == "__main__":
    destino = Path(__file__).resolve().parent / "assets" / "guitarra.ico"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(construir_ico())
    print(f"Escrito {destino} ({destino.stat().st_size} bytes)")

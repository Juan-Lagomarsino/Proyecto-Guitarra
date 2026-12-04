"""SHA-256 de archivos descargados."""

import hashlib
from pathlib import Path

_BLOQUE = 1024 * 1024


def sha256_de(ruta: Path) -> str:
    digest = hashlib.sha256()
    with ruta.open("rb") as archivo:
        while bloque := archivo.read(_BLOQUE):
            digest.update(bloque)
    return digest.hexdigest()


def verificar_hash(ruta: Path, esperado: str) -> bool:
    if not ruta.is_file():
        return False
    return sha256_de(ruta) == esperado.lower()

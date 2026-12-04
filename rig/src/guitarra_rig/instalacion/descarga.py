"""Descarga con verificación de hash: nunca deja un archivo a medias ni con hash malo."""

import shutil
import urllib.request
from pathlib import Path

from guitarra_rig.instalacion.hashes import verificar_hash

_USER_AGENT = "guitarra-rig-instalador"


class DescargaFallida(Exception):
    pass


def descargar_verificado(url: str, destino: Path, sha256: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    try:
        _bajar(url, parcial)
        if not verificar_hash(parcial, sha256):
            raise DescargaFallida(f"El SHA-256 de lo bajado de {url} no coincide con el esperado")
        parcial.replace(destino)
    except OSError as error:
        raise DescargaFallida(f"No se pudo bajar {url}: {error}") from error
    finally:
        parcial.unlink(missing_ok=True)


def _bajar(url: str, parcial: Path) -> None:
    pedido = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(pedido, timeout=60) as respuesta, parcial.open("wb") as salida:
        shutil.copyfileobj(respuesta, salida)

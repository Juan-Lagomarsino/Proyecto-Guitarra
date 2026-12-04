"""Extracción de una carpeta de un zip, atómica y a prueba de rutas que se escapan."""

import shutil
import zipfile
from pathlib import Path, PurePosixPath


def extraer_zip(
    zip_path: Path, origen: str, carpeta_destino: Path, marca: str | None = None
) -> Path:
    """Copia `origen` (carpeta dentro del zip) a `carpeta_destino/<nombre>` y devuelve esa ruta.

    Si hay `marca`, se escribe en `.version` antes del renombrado atómico. Si `origen` es un
    archivo `.vst3` suelto (módulo de un solo archivo, como LoudMax), se lo envuelve en un bundle
    `nombre.vst3/Contents/x86_64-win/nombre.vst3` para que se resuelva igual que los demás.
    """
    nombre = PurePosixPath(origen).name
    final = carpeta_destino / nombre
    temporal = carpeta_destino / f"{nombre}.tmp"
    shutil.rmtree(temporal, ignore_errors=True)
    temporal.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            miembros = [m for m in zf.infolist() if _pertenece(m.filename, origen)]
            if not miembros:
                raise ValueError(f"{origen} no está en {zip_path.name}")
            if _es_ambiguo(miembros, origen):
                raise ValueError(
                    f"{origen} es ambiguo en {zip_path.name}: es un archivo y una carpeta a la vez"
                )
            for miembro in miembros:
                _extraer_miembro(zf, miembro, origen, temporal, _es_modulo_suelto(miembros, origen))
        if marca is not None:
            (temporal / ".version").write_text(marca, encoding="utf-8")
        shutil.rmtree(final, ignore_errors=True)
        temporal.replace(final)
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    return final


def _es_ambiguo(miembros: list[zipfile.ZipInfo], origen: str) -> bool:
    es_archivo = any(m.filename == origen and not m.is_dir() for m in miembros)
    return es_archivo and len(miembros) > 1


def _es_modulo_suelto(miembros: list[zipfile.ZipInfo], origen: str) -> bool:
    return (
        origen.lower().endswith(".vst3")
        and len(miembros) == 1
        and miembros[0].filename == origen
        and not miembros[0].is_dir()
    )


def _pertenece(nombre_en_zip: str, origen: str) -> bool:
    return nombre_en_zip == origen or nombre_en_zip.startswith(origen + "/")


def _extraer_miembro(
    zf: zipfile.ZipFile, miembro: zipfile.ZipInfo, origen: str, base: Path, suelto: bool = False
) -> None:
    relativo = miembro.filename[len(origen) :].lstrip("/")
    if suelto:
        relativo = f"Contents/x86_64-win/{PurePosixPath(origen).name}"
    destino = (base / relativo).resolve()
    if not destino.is_relative_to(base.resolve()):
        raise ValueError(f"{miembro.filename} apunta fuera de la carpeta de destino")
    if miembro.is_dir():
        destino.mkdir(parents=True, exist_ok=True)
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(miembro) as entrada, destino.open("wb") as salida:
        shutil.copyfileobj(entrada, salida)

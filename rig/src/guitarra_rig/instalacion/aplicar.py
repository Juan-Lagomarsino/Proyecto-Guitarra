"""Lleva cada pieza externa al estado "lista" o "pendiente de un humano". Idempotente."""

import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from guitarra_rig.instalacion.catalogo import Catalogo, Pieza
from guitarra_rig.instalacion.estado import Entorno, Estado, decidir_estado, marca_de
from guitarra_rig.instalacion.extraccion import extraer_zip

Descargar = Callable[[str, Path, str], None]


class Resultado(Enum):
    YA_ESTABA = "ya_estaba"
    EXTRAIDA = "extraida"
    PENDIENTE_INSTALADOR = "pendiente_instalador"  # bajado y verificado; lo corre una persona
    PENDIENTE_MANUAL = "pendiente_manual"  # sin descarga directa estable
    FALLO = "fallo"


@dataclass(frozen=True)
class Resumen:
    pieza_id: str
    resultado: Resultado
    bajada: bool = False
    ejecutable: Path | None = None
    motivo: str = ""


def aplicar(
    catalogo: Catalogo,
    entorno: Entorno,
    descargar: Descargar,
    al_avanzar: Callable[[Resumen], None] | None = None,
) -> list[Resumen]:
    """Procesa cada pieza por separado: el fallo de una no frena a las demás."""
    resumenes = []
    for pieza in catalogo.piezas:
        resumen = _aplicar_aislada(pieza, entorno, descargar)
        resumenes.append(resumen)
        if al_avanzar:
            al_avanzar(resumen)
    return resumenes


def _aplicar_aislada(pieza: Pieza, entorno: Entorno, descargar: Descargar) -> Resumen:
    try:
        return _aplicar_pieza(pieza, entorno, descargar)
    except Exception as error:  # descarga, zip corrupto, disco: se informa y se sigue
        return Resumen(pieza.id, Resultado.FALLO, motivo=f"{type(error).__name__}: {error}")


def _aplicar_pieza(pieza: Pieza, entorno: Entorno, descargar: Descargar) -> Resumen:
    estado = decidir_estado(pieza, entorno)
    if estado is Estado.INSTALADA:
        return Resumen(pieza.id, Resultado.YA_ESTABA)
    if estado is Estado.MANUAL_PENDIENTE:
        return Resumen(pieza.id, Resultado.PENDIENTE_MANUAL)
    bajada = estado in (Estado.FALTA_DESCARGAR, Estado.HASH_INCORRECTO)
    if bajada:
        _bajar(pieza, entorno, descargar)
    if pieza.tipo == "zip":
        _extraer_todo(pieza, entorno)
        return Resumen(pieza.id, Resultado.EXTRAIDA, bajada)
    return Resumen(
        pieza.id, Resultado.PENDIENTE_INSTALADOR, bajada, _preparar_instalador(pieza, entorno)
    )


def _bajar(pieza: Pieza, entorno: Entorno, descargar: Descargar) -> None:
    assert pieza.sha256
    destino = entorno.archivo_descargado(pieza)
    destino.unlink(missing_ok=True)
    descargar(pieza.url, destino, pieza.sha256)


def _extraer_todo(pieza: Pieza, entorno: Entorno) -> None:
    archivo = entorno.archivo_descargado(pieza)
    for extraccion in pieza.extraer:
        extraer_zip(
            archivo, extraccion.origen, entorno.destinos[extraccion.destino], marca_de(pieza)
        )


def _preparar_instalador(pieza: Pieza, entorno: Entorno) -> Path:
    """Devuelve el ejecutable a lanzar; si vino comprimido, lo descomprime antes."""
    archivo = entorno.archivo_descargado(pieza)
    if not pieza.ejecutable:
        return archivo
    carpeta = archivo.parent / "instalador"
    ejecutable = carpeta / pieza.ejecutable
    if not ejecutable.exists():
        carpeta.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archivo) as zf:
            zf.extract(pieza.ejecutable, carpeta)
    return ejecutable

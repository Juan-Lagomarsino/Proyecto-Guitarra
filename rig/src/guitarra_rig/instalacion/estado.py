"""Decide, sin tocar nada, en qué estado está cada pieza externa."""

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath

from guitarra_rig.instalacion.catalogo import Pieza
from guitarra_rig.instalacion.hashes import verificar_hash

MARCA = ".version"  # archivo dentro de cada carpeta extraída: qué versión y qué zip la generaron


def marca_de(pieza: Pieza) -> str:
    return f"{pieza.version}\n{pieza.sha256}"


class Estado(Enum):
    INSTALADA = "instalada"
    FALTA_DESCARGAR = "falta_descargar"
    HASH_INCORRECTO = "hash_incorrecto"
    FALTA_INSTALAR = "falta_instalar"  # descargada y verificada, falta extraer/instalar
    MANUAL_PENDIENTE = "manual_pendiente"


def _registro_asio_de_windows(nombre: str) -> bool:
    """True si el driver está registrado bajo HKLM\\SOFTWARE\\ASIO (vistas de 64 y 32 bits)."""
    if sys.platform != "win32":
        return False
    import winreg

    for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, f"SOFTWARE\\ASIO\\{nombre}", 0, winreg.KEY_READ | vista
            ):
                return True
        except OSError:
            continue
    return False


@dataclass(frozen=True)
class Entorno:
    """Dónde mira y deja cosas la instalación."""

    descargas: Path
    destinos: dict[str, Path]
    registro_asio: Callable[[str], bool] = field(default=_registro_asio_de_windows)

    def archivo_descargado(self, pieza: Pieza) -> Path:
        assert pieza.archivo
        return self.descargas / pieza.id / pieza.archivo

    def carpeta_extraida(self, destino: str, origen: str) -> Path:
        return self.destinos[destino] / PurePosixPath(origen).name


def _extraccion_vigente(carpeta: Path, pieza: Pieza) -> bool:
    marca = carpeta / MARCA
    return marca.is_file() and marca.read_text(encoding="utf-8").strip() == marca_de(pieza)


def _extracciones_completas(pieza: Pieza, entorno: Entorno) -> bool:
    return all(
        _extraccion_vigente(entorno.carpeta_extraida(e.destino, e.origen), pieza)
        for e in pieza.extraer
    )


def _comprobacion_cumplida(pieza: Pieza, entorno: Entorno) -> bool:
    comprobacion = pieza.comprobacion
    if comprobacion is None:
        return False
    if comprobacion.tipo == "registro_asio":
        return entorno.registro_asio(comprobacion.valor)
    return Path(os.path.expandvars(comprobacion.valor)).exists()


def ya_instalada(pieza: Pieza, entorno: Entorno) -> bool:
    if pieza.tipo == "zip":
        return _extracciones_completas(pieza, entorno)
    return _comprobacion_cumplida(pieza, entorno)


def decidir_estado(pieza: Pieza, entorno: Entorno) -> Estado:
    if ya_instalada(pieza, entorno):
        return Estado.INSTALADA
    if pieza.tipo == "manual":
        return Estado.MANUAL_PENDIENTE
    archivo = entorno.archivo_descargado(pieza)
    if not archivo.exists():
        return Estado.FALTA_DESCARGAR
    assert pieza.sha256
    if not verificar_hash(archivo, pieza.sha256):
        return Estado.HASH_INCORRECTO
    return Estado.FALTA_INSTALAR

"""Lectura de presets desde disco y resolución de rutas de modelo e IR."""

import json
from pathlib import Path, PurePosixPath, PureWindowsPath

from pydantic import ValidationError

from guitarra_rig.errores import ErrorDePreset
from guitarra_rig.presets.esquema import Preset

__all__ = ["ErrorDePreset", "cargar_preset", "listar_presets", "resolver_ir", "resolver_modelo"]


def cargar_preset(ruta: Path) -> Preset:
    if not ruta.is_file():
        raise ErrorDePreset(f"El preset {ruta.name} no existe ({ruta}).")
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return Preset.model_validate(datos)
    except json.JSONDecodeError as exc:
        raise ErrorDePreset(f"El preset {ruta.name} no es un JSON válido: {exc}") from exc
    except ValidationError as exc:
        detalle = "; ".join(e["msg"] for e in exc.errors())
        raise ErrorDePreset(f"El preset {ruta.name} es inválido: {detalle}") from exc


def listar_presets(carpeta: Path) -> list[Preset]:
    """Presets de la carpeta ordenados por nombre de archivo. El primero roto corta e informa."""
    if not carpeta.is_dir():
        raise ErrorDePreset(f"La carpeta de presets {carpeta} no existe.")
    return [cargar_preset(ruta) for ruta in sorted(carpeta.glob("*.json"))]


def resolver_modelo(preset: Preset, carpeta_modelos: Path) -> Path | None:
    return _resolver(preset.modelo_nam, carpeta_modelos)


def resolver_ir(preset: Preset, carpeta_ir: Path) -> Path | None:
    return _resolver(preset.ir_caja, carpeta_ir)


def _resolver(relativa: str | None, carpeta: Path) -> Path | None:
    """Ruta absoluta y normalizada dentro de `carpeta`; rechaza absolutas y escapes (`..`)."""
    if relativa is None:
        return None
    if _es_absoluta_o_con_unidad(relativa):
        raise ErrorDePreset(f"La ruta {relativa!r} tiene que ser relativa a la carpeta {carpeta}.")
    base = carpeta.resolve()
    ruta = (base / relativa).resolve()
    if not ruta.is_relative_to(base):
        raise ErrorDePreset(f"La ruta {relativa!r} se sale de la carpeta {carpeta}.")
    return ruta


def _es_absoluta_o_con_unidad(texto: str) -> bool:
    """Detecta como absolutas las rutas de Windows y POSIX sin importar el SO donde corre."""
    windows = PureWindowsPath(texto)
    return bool(windows.drive or windows.root or PurePosixPath(texto).is_absolute())

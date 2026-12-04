"""Lectura de presets desde disco y resolución de rutas de modelo e IR."""

import json
from pathlib import Path

from pydantic import ValidationError

from guitarra_rig.presets.esquema import Preset


class ErrorDePreset(Exception):
    """Un archivo de preset no existe, no es JSON o no cumple el esquema."""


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
    return [cargar_preset(ruta) for ruta in sorted(carpeta.glob("*.json"))]


def resolver_modelo(preset: Preset, carpeta_modelos: Path) -> Path | None:
    return _resolver(preset.modelo_nam, carpeta_modelos)


def resolver_ir(preset: Preset, carpeta_ir: Path) -> Path | None:
    return _resolver(preset.ir_caja, carpeta_ir)


def _resolver(relativa: str | None, carpeta: Path) -> Path | None:
    if relativa is None:
        return None
    base = carpeta.resolve()
    ruta = (base / relativa).resolve()
    if not ruta.is_relative_to(base):
        raise ErrorDePreset(f"La ruta {relativa!r} se sale de la carpeta {carpeta}.")
    return carpeta / relativa

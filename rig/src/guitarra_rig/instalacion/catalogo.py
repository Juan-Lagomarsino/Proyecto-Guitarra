"""Lectura y validación de rig/instaladores.json (piezas externas del Rig)."""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

# El catálogo vive en rig/instaladores.json; este módulo está en rig/src/guitarra_rig/instalacion/.
RUTA_CATALOGO = Path(__file__).resolve().parents[3] / "instaladores.json"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class Comprobacion(BaseModel):
    """Cómo saber si una pieza que instala un tercero ya está instalada."""

    model_config = ConfigDict(extra="forbid")

    tipo: Literal["ruta", "registro_asio"]
    valor: str  # ruta (admite %VARIABLES%) o nombre del driver bajo HKLM\SOFTWARE\ASIO


class Extraccion(BaseModel):
    """Carpeta de un zip que se copia a uno de los destinos conocidos del Rig."""

    model_config = ConfigDict(extra="forbid")

    origen: str  # prefijo dentro del zip, sin barra final
    destino: Literal["vst3", "carla"]


class Pieza(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    nombre: str
    version: str
    url: str  # sitio oficial: página (manual) o descarga directa
    sha256: str | None = None
    licencia: str
    tipo: Literal["instalador", "zip", "manual"]
    archivo: str | None = None
    ejecutable: str | None = None  # dentro del zip, si el instalador viene comprimido
    extraer: list[Extraccion] = []
    comprobacion: Comprobacion | None = None
    aviso: str = ""  # en castellano: qué va a abrir el instalador
    notas: str = ""

    @field_validator("url")
    @classmethod
    def _solo_https(cls, url: str) -> str:
        if not url.startswith("https://"):
            raise ValueError("la URL oficial tiene que ser https")
        return url

    @model_validator(mode="after")
    def _coherencia_por_tipo(self) -> "Pieza":
        if self.tipo == "manual":
            if self.sha256 or self.archivo:
                raise ValueError("una pieza manual no tiene archivo ni hash fijos")
        else:
            if not self.archivo or not self.sha256 or not _SHA256.match(self.sha256):
                raise ValueError("falta el archivo o el sha256 (64 hex en minúscula)")
        if self.tipo == "zip" and not self.extraer:
            raise ValueError("un zip necesita al menos una extracción")
        if self.tipo != "zip" and self.extraer:
            raise ValueError("solo los zip llevan extracciones")
        if self.tipo != "zip" and not self.comprobacion:
            raise ValueError("falta cómo comprobar que ya está instalada")
        return self


class Catalogo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    piezas: list[Pieza]

    @model_validator(mode="after")
    def _ids_unicos(self) -> "Catalogo":
        ids = [p.id for p in self.piezas]
        if len(ids) != len(set(ids)):
            raise ValueError("hay ids de pieza repetidos")
        return self


def leer_catalogo(ruta: Path = RUTA_CATALOGO) -> Catalogo:
    return Catalogo.model_validate(json.loads(ruta.read_text(encoding="utf-8")))

"""Configuración del Rig por variables de entorno GUITAR_RIG_*."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _directorio_base_por_defecto() -> Path:
    return Path.home() / "GuitarApp" / "rig"


class RigSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GUITAR_RIG_", env_file=".env", extra="ignore")

    base_dir: Path = Field(
        default_factory=_directorio_base_por_defecto, validation_alias="GUITAR_RIG_DIR"
    )
    vst3_dir_override: Path | None = Field(default=None, validation_alias="GUITAR_RIG_VST3_DIR")
    asio_driver: str = "ASIO4ALL v2"
    sample_rate: int = 48000
    buffer_size: int = 128
    # Canales de entrada ASIO (base 0). UM2: entrada 1 = micrófono XLR, entrada 2 = instrumento.
    mic_channel: int = 0
    guitar_channel: int = 1
    # Canales de salida ASIO (base 0), separados por comas en GUITAR_RIG_OUTPUT_CHANNELS="0,1".
    output_channels: Annotated[tuple[int, ...], NoDecode] = (0, 1)

    @field_validator("output_channels", mode="before")
    @classmethod
    def _canales_desde_texto(cls, valor: object) -> object:
        if isinstance(valor, str):
            return tuple(int(parte) for parte in valor.split(",") if parte.strip())
        return valor

    @property
    def vst3_dir(self) -> Path:
        return self.vst3_dir_override or self.base_dir / "vst3"

    @property
    def downloads_dir(self) -> Path:
        return self.base_dir / "descargas"

    @property
    def models_dir(self) -> Path:
        return self.base_dir / "models"

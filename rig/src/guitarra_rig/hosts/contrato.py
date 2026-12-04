"""Contrato común de los hosts de audio (pedalboard, Carla). Sin dependencias de audio."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from guitarra_rig.config import RigSettings
from guitarra_rig.presets.esquema import Preset, TipoBloque


class ErrorDeHost(Exception):
    """Base de los errores del host."""


class PresetInvalido(ErrorDeHost):
    """El preset no se puede aplicar en este host."""


class PluginNoEncontrado(ErrorDeHost):
    """Falta un plugin VST3 que el preset necesita."""


class DriverNoDisponible(ErrorDeHost):
    """El driver ASIO configurado no está instalado o no abre."""


@dataclass(frozen=True)
class ConfigAudio:
    driver: str
    frecuencia: int
    buffer: int  # muestras
    canal_guitarra: int  # base 0
    canal_microfono: int  # base 0
    canales_salida: tuple[int, ...]  # base 0


def config_audio_desde_settings(settings: RigSettings) -> ConfigAudio:
    return ConfigAudio(
        driver=settings.asio_driver,
        frecuencia=settings.sample_rate,
        buffer=settings.buffer_size,
        canal_guitarra=settings.guitar_channel,
        canal_microfono=settings.mic_channel,
        canales_salida=(0, 1),
    )


@dataclass(frozen=True)
class EstadoHost:
    corriendo: bool = False
    preset_activo: str | None = None
    bypass_total: bool = False
    bloques_en_bypass: frozenset[TipoBloque] = frozenset()
    latencia_reportada_ms: float | None = None
    cortes: int = 0
    ultimo_error: str | None = None


@runtime_checkable
class RigHost(Protocol):
    def iniciar(self, config: ConfigAudio) -> None: ...

    def detener(self) -> None: ...

    def cargar_preset(self, preset: Preset) -> None: ...

    def bypass_total(self, activo: bool) -> None: ...

    def bypass_bloque(self, tipo: TipoBloque, activo: bool) -> None: ...

    def estado(self) -> EstadoHost: ...

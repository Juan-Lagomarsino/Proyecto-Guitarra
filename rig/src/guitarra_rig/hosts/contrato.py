"""Contrato común de los hosts de audio (pedalboard, Carla). Sin audio ni config."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from guitarra_rig.errores import (
    DriverNoDisponible,
    ErrorDeHost,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
)
from guitarra_rig.presets.esquema import Preset, TipoBloque

__all__ = [
    "ConfigAudio",
    "DriverNoDisponible",
    "ErrorDeHost",
    "EstadoHost",
    "HostNoIniciado",
    "PluginNoEncontrado",
    "PresetInvalido",
    "RigHost",
]


@dataclass(frozen=True)
class ConfigAudio:
    driver: str
    frecuencia: int
    buffer: int  # muestras
    canal_guitarra: int  # base 0
    canal_microfono: int  # base 0
    canales_salida: tuple[int, ...]  # base 0

    def __post_init__(self) -> None:
        if self.frecuencia <= 0:
            raise ValueError("La frecuencia de muestreo tiene que ser mayor que 0.")
        if self.buffer <= 0:
            raise ValueError("El buffer tiene que ser mayor que 0 muestras.")
        if not self.canales_salida:
            raise ValueError("Hace falta al menos un canal de salida.")
        canales = (self.canal_guitarra, self.canal_microfono, *self.canales_salida)
        if any(c < 0 for c in canales):
            raise ValueError("Los canales no pueden ser negativos (se cuentan desde 0).")
        if self.canal_guitarra == self.canal_microfono:
            raise ValueError("Los canales de guitarra y de micrófono tienen que ser distintos.")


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
    """Host de audio en vivo. Todo cambio de preset o de bypass tiene que tardar menos de 1 s."""

    def iniciar(self, config: ConfigAudio) -> None:
        """Abre el stream ASIO. Lanza DriverNoDisponible si el driver no abre y
        ErrorDeHost("ya está iniciado") si ya estaba corriendo."""
        ...

    def detener(self) -> None:
        """Cierra el stream y olvida preset y bypass. Idempotente: sin iniciar no hace nada."""
        ...

    def cargar_preset(self, preset: Preset) -> None:
        """Aplica el preset en caliente, sin cortar el stream. Exige iniciar (HostNoIniciado).
        Lanza PluginNoEncontrado o PresetInvalido; si falla queda el preset anterior.
        Los bloques con activo=False arrancan en bypass; se reinicia el bypass a lo que dice
        el preset y bypass_total queda en False."""
        ...

    def bypass_total(self, en_bypass: bool) -> None:
        """True deja pasar la guitarra sin cadena, salvo el limitador, que siempre queda activo
        (seguridad de los auriculares)."""
        ...

    def bypass_bloque(self, tipo: TipoBloque, en_bypass: bool) -> None:
        """True saltea el bloque. Lanza PresetInvalido si el preset activo no tiene ese tipo,
        si no hay preset cargado o si el tipo es el limitador (nunca se bypasea)."""
        ...

    def estado(self) -> EstadoHost: ...

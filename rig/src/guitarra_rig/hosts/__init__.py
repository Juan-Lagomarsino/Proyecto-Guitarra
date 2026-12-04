"""Hosts de audio del Rig: contrato común y host falso para tests."""

from guitarra_rig.hosts.contrato import (
    ConfigAudio,
    DriverNoDisponible,
    ErrorDeHost,
    EstadoHost,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
    RigHost,
)
from guitarra_rig.hosts.desde_settings import config_audio_desde_settings
from guitarra_rig.hosts.falso import HostFalso

__all__ = [
    "ConfigAudio",
    "DriverNoDisponible",
    "ErrorDeHost",
    "EstadoHost",
    "HostFalso",
    "HostNoIniciado",
    "PluginNoEncontrado",
    "PresetInvalido",
    "RigHost",
    "config_audio_desde_settings",
]

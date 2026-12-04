"""Hosts de audio del Rig: contrato común y host falso para tests."""

from guitarra_rig.hosts.contrato import (
    ConfigAudio,
    DriverNoDisponible,
    ErrorDeHost,
    EstadoHost,
    PluginNoEncontrado,
    PresetInvalido,
    RigHost,
    config_audio_desde_settings,
)
from guitarra_rig.hosts.falso import HostFalso

__all__ = [
    "ConfigAudio",
    "DriverNoDisponible",
    "ErrorDeHost",
    "EstadoHost",
    "HostFalso",
    "PluginNoEncontrado",
    "PresetInvalido",
    "RigHost",
    "config_audio_desde_settings",
]

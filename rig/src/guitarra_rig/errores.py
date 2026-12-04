"""Jerarquía de errores del Rig: una base común para que el CLI y la API los atrapen juntos."""


class ErrorDeRig(Exception):
    """Base de los errores esperables del Rig (mensajes en castellano, para mostrar)."""


class ErrorDeHost(ErrorDeRig):
    """Base de los errores del host de audio."""


class ErrorDePreset(ErrorDeRig):
    """Un archivo de preset no existe, no es JSON o no cumple el esquema."""


class PresetInvalido(ErrorDeHost):
    """El preset (o la operación sobre él) no se puede aplicar en este host."""


class PluginNoEncontrado(ErrorDeHost):
    """Falta un plugin VST3 que el preset necesita."""


class DriverNoDisponible(ErrorDeHost):
    """El driver ASIO configurado no está instalado o no abre."""


class HostNoIniciado(ErrorDeHost):
    """Se pidió algo que exige el host corriendo."""

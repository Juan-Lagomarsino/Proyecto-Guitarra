"""Registro de plugins del host de pedalboard: id del preset -> binario VST3 en disco."""

from collections.abc import Iterable
from pathlib import Path

from guitarra_rig.config import RigSettings
from guitarra_rig.diagnostico import binario_vst3, carpetas_vst3
from guitarra_rig.errores import PluginNoEncontrado, PresetInvalido

# id de plugin que usan los presets -> nombre del bundle .vst3
CATALOGO_VST3: dict[str, str] = {
    "nam": "NeuralAmpModeler.vst3",
    "zam-gate": "ZamGate.vst3",
    "zam-delay": "ZamDelay.vst3",
    "zam-maximx2": "ZaMaximX2.vst3",
    "loudmax": "LoudMax.vst3",
    "tal-chorus-lx": "TAL-Chorus-LX.vst3",
    "dragonfly-room": "DragonflyRoomReverb.vst3",
    "dragonfly-hall": "DragonflyHallReverb.vst3",
}


def carpetas_de_busqueda(settings: RigSettings) -> list[Path]:
    """Carpeta propia del Rig primero y después las estándar de VST3 de Windows."""
    return carpetas_vst3(settings)


def resolver_plugin(plugin_id: str, carpetas: Iterable[Path]) -> Path:
    """Ruta del binario VST3 (lo que carga pedalboard). Lanza si el id o el archivo no existen."""
    bundle = CATALOGO_VST3.get(plugin_id)
    if bundle is None:
        conocidos = ", ".join(sorted(CATALOGO_VST3))
        raise PresetInvalido(f"Plugin desconocido {plugin_id!r}. Los conocidos son: {conocidos}.")
    buscadas: list[Path] = []
    for carpeta in carpetas:
        binario = binario_vst3(carpeta / bundle)
        if binario.is_file():
            return binario
        buscadas.append(binario)
    detalle = "; ".join(str(r) for r in buscadas) or "(sin carpetas de búsqueda)"
    raise PluginNoEncontrado(
        f"No se encontró el plugin {plugin_id!r} ({bundle}). Se buscó en: {detalle}. "
        "Corré scripts\\install.ps1."
    )

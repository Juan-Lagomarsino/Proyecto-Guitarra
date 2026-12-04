"""Plugins VST3 que sabe cargar el host de Carla: id del preset -> bundle, etiqueta y puertos."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from guitarra_rig.diagnostico import binario_vst3, buscar_vst3
from guitarra_rig.errores import PluginNoEncontrado
from guitarra_rig.presets.esquema import PLUGIN_NAM


@dataclass(frozen=True)
class PluginCarla:
    archivo: str  # nombre del bundle .vst3
    etiqueta: str  # <Label> del proyecto; es el nombre que informa carla-discovery
    entradas: int  # entradas de audio que se conectan
    salidas: int


# Entradas, salidas y etiquetas medidas con carla-discovery 2.5.10 sobre los bundles del catálogo.
# ZamGate tiene una segunda entrada (sidechain) que no se conecta.
# NAM: puertos y etiqueta sin verificar (todavía no está instalado).
CATALOGO_CARLA: dict[str, PluginCarla] = {
    "zam-gate": PluginCarla("ZamGate.vst3", "ZamGate", 1, 1),
    "zam-delay": PluginCarla("ZamDelay.vst3", "ZamDelay", 1, 1),
    "zam-maximx2": PluginCarla("ZaMaximX2.vst3", "ZaMaximX2", 2, 2),
    "loudmax": PluginCarla("LoudMax.vst3", "LoudMax", 2, 2),
    "tal-chorus-lx": PluginCarla("TAL-Chorus-LX.vst3", "TAL-Chorus-LX", 2, 2),
    "dragonfly-hall": PluginCarla("DragonflyHallReverb.vst3", "Dragonfly Hall Reverb", 2, 2),
    "dragonfly-room": PluginCarla("DragonflyRoomReverb.vst3", "Dragonfly Room Reverb", 2, 2),
    PLUGIN_NAM: PluginCarla("NeuralAmpModeler.vst3", "NeuralAmpModeler", 1, 1),
}


def definicion_de(plugin_id: str) -> PluginCarla:
    try:
        return CATALOGO_CARLA[plugin_id]
    except KeyError:
        conocidos = ", ".join(sorted(CATALOGO_CARLA))
        raise PluginNoEncontrado(
            f"El plugin {plugin_id!r} no está en el catálogo de Carla (conocidos: {conocidos})."
        ) from None


def buscar_binario(definicion: PluginCarla, carpetas: Iterable[Path]) -> Path:
    """DLL dentro del bundle `.vst3` buscado en las carpetas; PluginNoEncontrado si falta."""
    for bundle in buscar_vst3(list(carpetas)):
        if bundle.name.lower() == definicion.archivo.lower():
            return binario_vst3(bundle)
    raise PluginNoEncontrado(
        f"No se encontró {definicion.archivo} en las carpetas de VST3 del Rig."
    )

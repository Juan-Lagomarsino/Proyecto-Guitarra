"""Genera el proyecto de Carla (.carxp) desde un preset: cadena en serie en modo patchbay.

Formato copiado de un proyecto guardado por Carla 2.5.10 (`carla_save_project`). El audio entra
por `Audio Input` (Left/Right = canales 0 y 1 del dispositivo ASIO) y sale por `Audio Output`.
"""

import base64
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from guitarra_rig.errores import ErrorDeHost, PresetInvalido
from guitarra_rig.hosts.carla_parametros import Catalogo, resolver_parametros
from guitarra_rig.hosts.carla_plugins import PluginCarla, buscar_binario, definicion_de
from guitarra_rig.hosts.contrato import ConfigAudio
from guitarra_rig.presets.cargar import resolver_ir, resolver_modelo
from guitarra_rig.presets.esquema import PLUGIN_NAM, Bloque, Preset, TipoBloque

CABECERA = "<?xml version='1.0' encoding='UTF-8'?>\n<!DOCTYPE CARLA-PROJECT>\n"
PUERTOS_DEL_MOTOR = ("Left", "Right")  # Carla expone dos entradas y dos salidas de audio

# (modelo .nam resuelto, IR resuelta) -> estado del plugin NAM (chunk del VST3)
EstadoNam = Callable[[Path, Path | None], bytes]


@dataclass(frozen=True)
class BloqueEnCadena:
    tipo: TipoBloque
    plugin: str
    definicion: PluginCarla
    binario: Path
    parametros: tuple[tuple[int, float], ...]
    activo: bool
    estado: bytes | None = None

    @property
    def nombre(self) -> str:
        """Nombre del cliente en el patchbay de Carla (único: un bloque por tipo)."""
        return self.tipo.value


@dataclass(frozen=True)
class CarpetasDeArchivos:
    """Dónde viven los modelos .nam y las IR a las que apunta el preset."""

    modelos: Path
    ir: Path


def resolver_cadena(
    preset: Preset,
    carpetas: Iterable[Path],
    estado_nam: EstadoNam,
    archivos: CarpetasDeArchivos,
    catalogo: Catalogo | None = None,
) -> list[BloqueEnCadena]:
    """Un plugin por bloque, en el orden del preset. El IR de NAM va dentro del plugin de NAM."""
    carpetas = list(carpetas)
    cadena = []
    for bloque in preset.bloques:
        if _es_ir_integrado_en_nam(bloque, preset):
            continue
        definicion = definicion_de(bloque.plugin)
        binario = buscar_binario(definicion, carpetas)
        cadena.append(
            BloqueEnCadena(
                tipo=bloque.tipo,
                plugin=bloque.plugin,
                definicion=definicion,
                binario=binario,
                parametros=resolver_parametros(bloque.plugin, bloque.parametros, catalogo),
                activo=bloque.activo,
                estado=_estado_de(bloque, preset, estado_nam, archivos),
            )
        )
    return cadena


def generar_proyecto(cadena: list[BloqueEnCadena], config: ConfigAudio) -> str:
    raiz = ET.Element("CARLA-PROJECT", VERSION="2.5")
    _agregar_motor(raiz)
    for bloque in cadena:
        _agregar_plugin(raiz, bloque)
    _agregar_conexiones(raiz, cadena, config)
    ET.indent(raiz, space=" ")
    return CABECERA + ET.tostring(raiz, encoding="unicode") + "\n"


def _es_ir_integrado_en_nam(bloque: Bloque, preset: Preset) -> bool:
    if bloque.tipo is not TipoBloque.IR or bloque.plugin != PLUGIN_NAM:
        return False
    if not any(b.tipo is TipoBloque.AMP and b.plugin == PLUGIN_NAM for b in preset.bloques):
        raise PresetInvalido("Un bloque ir con plugin nam necesita un amp con plugin nam.")
    return True


def _estado_de(
    bloque: Bloque, preset: Preset, estado_nam: EstadoNam, archivos: CarpetasDeArchivos
) -> bytes | None:
    if bloque.plugin != PLUGIN_NAM:
        return None
    modelo = resolver_modelo(preset, archivos.modelos)
    if modelo is None:
        raise PresetInvalido("Un amp con plugin nam necesita modelo_nam.")
    return estado_nam(modelo, resolver_ir(preset, archivos.ir))


def _agregar_motor(raiz: ET.Element) -> None:
    motor = ET.SubElement(raiz, "EngineSettings")
    for etiqueta, valor in (
        ("ForceStereo", "false"),
        ("PreferPluginBridges", "false"),
        ("PreferUiBridges", "false"),
    ):
        ET.SubElement(motor, etiqueta).text = valor


def _agregar_plugin(raiz: ET.Element, bloque: BloqueEnCadena) -> None:
    plugin = ET.SubElement(raiz, "Plugin")
    info = ET.SubElement(plugin, "Info")
    ET.SubElement(info, "Type").text = "VST3"
    ET.SubElement(info, "Name").text = bloque.nombre
    ET.SubElement(info, "Binary").text = bloque.binario.as_posix()
    ET.SubElement(info, "Label").text = bloque.definicion.etiqueta
    datos = ET.SubElement(plugin, "Data")
    ET.SubElement(datos, "Active").text = "Yes" if bloque.activo else "No"
    ET.SubElement(datos, "ControlChannel").text = "1"
    if bloque.estado is not None:
        ET.SubElement(datos, "Chunk").text = base64.b64encode(bloque.estado).decode("ascii")


def _agregar_conexiones(raiz: ET.Element, cadena: list[BloqueEnCadena], cfg: ConfigAudio) -> None:
    patchbay = ET.SubElement(raiz, "Patchbay")
    origenes = [f"Audio Input:{_puerto_del_motor(cfg.canal_guitarra, 'entrada')}"]
    for bloque in cadena:
        for i in range(bloque.definicion.entradas):
            _conectar(
                patchbay, origenes[min(i, len(origenes) - 1)], f"{bloque.nombre}:input_{i + 1}"
            )
        origenes = [f"{bloque.nombre}:output_{i + 1}" for i in range(bloque.definicion.salidas)]
    for i, canal in enumerate(cfg.canales_salida):
        destino = f"Audio Output:{_puerto_del_motor(canal, 'salida')}"
        _conectar(patchbay, origenes[min(i, len(origenes) - 1)], destino)


def _puerto_del_motor(canal: int, sentido: str) -> str:
    if canal >= len(PUERTOS_DEL_MOTOR):
        raise ErrorDeHost(
            f"El canal de {sentido} {canal} no se puede usar: Carla expone solo "
            f"{len(PUERTOS_DEL_MOTOR)} canales de audio (0 y 1)."
        )
    return PUERTOS_DEL_MOTOR[canal]


def _conectar(patchbay: ET.Element, origen: str, destino: str) -> None:
    conexion = ET.SubElement(patchbay, "Connection")
    ET.SubElement(conexion, "Source").text = origen
    ET.SubElement(conexion, "Target").text = destino

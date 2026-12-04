"""Catálogo de parámetros de los plugins para Carla: nombre de preset -> índice y rango real.

El preset nombra los parámetros como los expone pedalboard (host A): el nombre del plugin en
minúsculas con guiones bajos, más la unidad (`threshold_db`, `attack_ms`) y el valor REAL del
plugin, no el normalizado. El catálogo se genera con `carla_parametros_gen` y se versiona.
Carla, en cambio, recibe el valor NORMALIZADO 0 a 1 en `set_parameter_value` de los VST3
(medido: ZamGate Threshold 0.5 -> -30 dB), así que acá se convierte (los parámetros del
catálogo son lineales, el generador lo comprueba).
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from guitarra_rig.errores import PresetInvalido
from guitarra_rig.presets.esquema import ValorParametro

RUTA_CATALOGO = Path(__file__).with_name("carla_parametros.json")

Catalogo = dict[str, dict[str, dict]]

# Parámetros que DPF agrega a todos sus plugins para informar el entorno; no son del sonido.
PARAMETROS_INTERNOS_DPF = frozenset({"buffer_size_frames", "sample_rate_frames", "latency_frames"})
PUNTOS_DE_LINEALIDAD = (0.10, 0.37, 0.80)
TOLERANCIA_DE_LINEALIDAD = 0.02


def es_interno_de_dpf(clave: str) -> bool:
    return clave in PARAMETROS_INTERNOS_DPF


def es_lineal(plugin: Any, clave: str) -> bool:
    """Fija el 10, 37 y 80 % del rango real y comprueba que el normalizado del plugin coincida.

    `plugin` es un plugin de pedalboard (o algo con `parameters` y atributos por clave).
    Un parámetro que no es float (bool, texto) cuenta como lineal.
    """
    parametro = plugin.parameters[clave]
    if parametro.type is not float:
        return True
    ancho = parametro.max_value - parametro.min_value
    for punto in PUNTOS_DE_LINEALIDAD:
        setattr(plugin, clave, parametro.min_value + punto * ancho)
        if abs(float(parametro.raw_value) - punto) > TOLERANCIA_DE_LINEALIDAD:
            return False
    return True


def _a_snake(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_")


def nombre_de_parametro(nombre: str, unidad: str = "") -> str:
    """Clave del parámetro en el preset: `snake(nombre)` + `_snake(unidad)` si la unidad aporta."""
    base = _a_snake(nombre)
    sufijo = _a_snake(unidad)
    return f"{base}_{sufijo}" if sufijo else base


@cache
def _catalogo_versionado() -> Catalogo:
    return json.loads(RUTA_CATALOGO.read_text(encoding="utf-8"))


def cargar_catalogo(ruta: Path | None = None) -> Catalogo:
    if ruta is None:
        return _catalogo_versionado()
    return json.loads(ruta.read_text(encoding="utf-8"))


def resolver_parametros(
    plugin_id: str, parametros: dict[str, ValorParametro], catalogo: Catalogo | None = None
) -> tuple[tuple[int, float], ...]:
    """Pares (índice, valor normalizado 0 a 1) para fijar en Carla. Valida nombre, tipo y rango."""
    if not parametros:
        return ()
    catalogo = cargar_catalogo() if catalogo is None else catalogo
    if plugin_id not in catalogo:
        raise PresetInvalido(
            f"No hay catálogo de parámetros de {plugin_id!r} para Carla: regeneralo con "
            "python -m guitarra_rig.hosts.carla_parametros_gen."
        )
    disponibles = catalogo[plugin_id]
    resueltos = []
    for nombre, valor in parametros.items():
        datos = _datos_o_error(plugin_id, nombre, disponibles)
        resueltos.append((datos["indice"], _normalizado(plugin_id, nombre, valor, datos)))
    return tuple(resueltos)


def _datos_o_error(plugin_id: str, nombre: str, disponibles: dict[str, dict]) -> dict:
    if nombre not in disponibles:
        raise PresetInvalido(
            f"El plugin {plugin_id!r} no tiene el parámetro {nombre!r}. "
            f"Los que tiene: {', '.join(sorted(disponibles))}."
        )
    return disponibles[nombre]


def _normalizado(plugin_id: str, nombre: str, valor: ValorParametro, datos: dict) -> float:
    if isinstance(valor, str):
        raise PresetInvalido(
            f"Parámetro {nombre!r} de {plugin_id!r}: tiene que ser un número o un booleano."
        )
    numero = float(valor)
    if not datos["minimo"] <= numero <= datos["maximo"]:
        raise PresetInvalido(
            f"Parámetro {nombre!r} de {plugin_id!r}: {numero:g} está fuera del rango "
            f"{datos['minimo']:g} a {datos['maximo']:g}."
        )
    ancho = datos["maximo"] - datos["minimo"]
    return (numero - datos["minimo"]) / ancho if ancho else 0.0

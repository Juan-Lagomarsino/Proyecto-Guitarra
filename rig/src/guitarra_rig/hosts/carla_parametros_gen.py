"""Regenera `carla_parametros.json`: nombre de parámetro -> índice y rango real en Carla.

Uso (en Windows, con Carla y los VST3 instalados):
    python -m guitarra_rig.hosts.carla_parametros_gen

Carga cada plugin del catálogo en el motor de Carla (libcarla_standalone2.dll por ctypes, con el
driver DirectSound para no ocupar el ASIO) y lee nombre, unidad, rango y tipo de cada parámetro.
La clave del preset y el rango REAL salen de pedalboard (host A), así un preset sirve en los dos
hosts. Carla, en cambio, recibe valores normalizados 0 a 1 en los VST3 (medido: ZamGate Threshold
0.5 -> -30 dB), así que acá se comprueba que cada parámetro sea lineal (en 3 puntos) y se
guarda el rango real para convertir. Se excluyen los parámetros internos de DPF. Un parámetro
no lineal o que pedalboard no ve se omite con aviso.
"""

import ctypes as ct
import json
import os
import sys
from pathlib import Path
from typing import Any

from guitarra_rig.config import RigSettings
from guitarra_rig.diagnostico import carpetas_vst3
from guitarra_rig.errores import PluginNoEncontrado
from guitarra_rig.hosts.carla_parametros import (
    RUTA_CATALOGO,
    es_interno_de_dpf,
    es_lineal,
    nombre_de_parametro,
)
from guitarra_rig.hosts.carla_plugins import CATALOGO_CARLA, buscar_binario

BINARIO_WIN64 = 4
PLUGIN_VST3 = 6
PARAMETRO_ENTRADA = 1
SIN_UNIQUE_ID = 0


class _InfoParametro(ct.Structure):
    _fields_ = [
        ("nombre", ct.c_char_p),
        ("simbolo", ct.c_char_p),
        ("unidad", ct.c_char_p),
        ("comentario", ct.c_char_p),
        ("grupo", ct.c_char_p),
        ("puntos_de_escala", ct.c_uint32),
    ]


class _Rangos(ct.Structure):
    _fields_ = [(n, ct.c_float) for n in ("defecto", "minimo", "maximo", "paso", "chico", "grande")]


class _DatosParametro(ct.Structure):
    _fields_ = [
        ("tipo", ct.c_int),
        ("hints", ct.c_uint),
        ("indice", ct.c_int32),
        ("rindice", ct.c_int32),
        ("canal_midi", ct.c_uint8),
        ("control_mapeado", ct.c_int16),
        ("minimo_mapeado", ct.c_float),
        ("maximo_mapeado", ct.c_float),
    ]


def _cargar_dll(carpeta: Path) -> Any:
    os.add_dll_directory(str(carpeta))
    dll = ct.CDLL(str(carpeta / "libcarla_standalone2.dll"))
    manejador = ct.c_void_p
    dll.carla_standalone_host_init.restype = ct.c_void_p
    dll.carla_engine_init.argtypes = [manejador, ct.c_char_p, ct.c_char_p]
    dll.carla_engine_init.restype = ct.c_bool
    dll.carla_engine_close.argtypes = [manejador]
    dll.carla_add_plugin.argtypes = [
        manejador, ct.c_int, ct.c_int, ct.c_char_p, ct.c_char_p, ct.c_char_p,
        ct.c_int64, ct.c_void_p, ct.c_uint,
    ]  # fmt: skip
    dll.carla_add_plugin.restype = ct.c_bool
    dll.carla_remove_all_plugins.argtypes = [manejador]
    dll.carla_get_parameter_count.argtypes = [manejador, ct.c_uint]
    dll.carla_get_parameter_count.restype = ct.c_uint32
    for nombre, tipo in (
        ("carla_get_parameter_info", _InfoParametro),
        ("carla_get_parameter_ranges", _Rangos),
        ("carla_get_parameter_data", _DatosParametro),
    ):
        funcion = getattr(dll, nombre)
        funcion.argtypes = [manejador, ct.c_uint, ct.c_uint32]
        funcion.restype = ct.POINTER(tipo)
    return dll


def _carga_pedalboard(binario: Path) -> Any:
    from pedalboard import load_plugin

    return load_plugin(str(binario))


def _leer_plugin(
    dll: Any, manejador: Any, binario: Path, etiqueta: str, avisos: list[str]
) -> dict[str, dict]:
    dll.carla_remove_all_plugins(manejador)
    ruta = str(binario).encode()
    if not dll.carla_add_plugin(
        manejador,
        BINARIO_WIN64,
        PLUGIN_VST3,
        ruta,
        b"gen",
        etiqueta.encode(),
        SIN_UNIQUE_ID,
        None,
        0,
    ):
        raise RuntimeError(f"Carla no pudo cargar {binario}")
    plugin = _carga_pedalboard(binario)
    de_pedalboard = plugin.parameters
    parametros: dict[str, dict] = {}
    for indice in range(dll.carla_get_parameter_count(manejador, 0)):
        datos = dll.carla_get_parameter_data(manejador, 0, indice).contents
        if datos.tipo != PARAMETRO_ENTRADA:
            continue
        info = dll.carla_get_parameter_info(manejador, 0, indice).contents
        nombre = (info.nombre or b"").decode("utf-8", "replace")
        unidad = (info.unidad or b"").decode("utf-8", "replace")
        clave = nombre_de_parametro(nombre, unidad)
        if es_interno_de_dpf(clave):
            continue
        parametro = de_pedalboard.get(clave)
        if parametro is None:
            avisos.append(f"{etiqueta}: {clave!r} no existe en pedalboard; se omite")
            continue
        if parametro.type not in (float, bool):
            avisos.append(f"{etiqueta}: {clave!r} no es numérico; se omite")
            continue
        if not es_lineal(plugin, clave):
            avisos.append(f"{etiqueta}: {clave!r} no es lineal; se omite")
            continue
        es_bool = parametro.type is bool
        parametros[clave] = {
            "indice": indice,
            "nombre": nombre,
            "minimo": 0.0 if es_bool else round(float(parametro.min_value), 6),
            "maximo": 1.0 if es_bool else round(float(parametro.max_value), 6),
        }
    return parametros


def generar_catalogo(
    settings: RigSettings | None = None,
) -> tuple[dict[str, dict[str, dict]], list[str]]:
    from guitarra_rig.hosts.carla_host import buscar_ejecutable

    settings = settings or RigSettings()
    carpetas = carpetas_vst3(settings)
    dll = _cargar_dll(buscar_ejecutable(settings).parent)
    manejador = ct.c_void_p(dll.carla_standalone_host_init())
    if not dll.carla_engine_init(manejador, b"DirectSound", b"guitarra-rig-gen"):
        raise RuntimeError("No arrancó el motor de Carla.")
    catalogo: dict[str, dict[str, dict]] = {}
    avisos: list[str] = []
    try:
        for plugin_id, definicion in sorted(CATALOGO_CARLA.items()):
            try:
                binario = buscar_binario(definicion, carpetas)
            except PluginNoEncontrado as exc:  # p. ej. NAM sin instalar
                avisos.append(f"Se omite {plugin_id}: {exc}")
                continue
            catalogo[plugin_id] = _leer_plugin(dll, manejador, binario, definicion.etiqueta, avisos)
    finally:
        dll.carla_engine_close(manejador)
    return catalogo, avisos


def main() -> int:
    catalogo, avisos = generar_catalogo(RigSettings())
    for aviso in avisos:
        print(f"AVISO: {aviso}", file=sys.stderr)
    RUTA_CATALOGO.write_text(
        json.dumps(catalogo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Catálogo escrito en {RUTA_CATALOGO} ({len(catalogo)} plugins).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

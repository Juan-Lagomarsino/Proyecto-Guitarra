"""Comandos `host-a` (corre un preset en vivo) y `parametros` (lista los de un VST3)."""

import argparse
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDeRig
from guitarra_rig.hosts import pedalboard_medicion
from guitarra_rig.hosts.desde_settings import config_audio_desde_settings
from guitarra_rig.hosts.pedalboard_host import PedalboardHost, cargar_plugin_pedalboard
from guitarra_rig.hosts.pedalboard_plugins import carpetas_de_busqueda, resolver_plugin
from guitarra_rig.presets.cargar import cargar_preset


def _configurar_salida() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]


def main_host_a(
    argv: list[str],
    settings: RigSettings | None = None,
    fabrica_host: Callable[[RigSettings], Any] = PedalboardHost,
    dormir: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(prog="host-a", description="Corre un preset en vivo")
    parser.add_argument("--preset", type=Path, required=True)
    parser.add_argument("--segundos", type=float, default=None, help="sin esto, hasta Ctrl+C")
    parser.add_argument("--driver", default=None)
    parser.add_argument("--buffer", type=int, default=None)
    _agregar_argumentos_de_medicion(parser)
    args = parser.parse_args(argv)
    _configurar_salida()
    settings = settings or RigSettings()
    try:
        if args.medir_latencia:
            return _medir(parser, args, settings)
        return _correr(args, settings, fabrica_host(settings), dormir)
    except ErrorDeRig as error:
        print(f"Error: {error}")
        return 1


def _agregar_argumentos_de_medicion(parser: argparse.ArgumentParser) -> None:
    grupo = parser.add_argument_group(
        "medición de latencia", "guitarra -> cadena -> salida, medida desde adentro del host"
    )
    grupo.add_argument("--medir-latencia", action="store_true")
    grupo.add_argument("--repeticiones", type=int, default=20)
    grupo.add_argument("--canal-loopback-salida", type=int, default=0)
    grupo.add_argument("--canal-proceso-salida", type=int, default=1)
    grupo.add_argument("--salida-csv", type=Path, default=None)


def _medir(parser: argparse.ArgumentParser, args: argparse.Namespace, settings: RigSettings) -> int:
    try:
        opciones = pedalboard_medicion.OpcionesMedicion(
            preset=args.preset,
            repeticiones=args.repeticiones,
            canal_loopback_salida=args.canal_loopback_salida,
            canal_proceso_salida=args.canal_proceso_salida,
            driver=args.driver,
            buffer=args.buffer,
            salida_csv=args.salida_csv,
        )
    except ValueError as error:
        parser.error(str(error))
    return pedalboard_medicion.correr_medicion(opciones, settings)


def _correr(args: argparse.Namespace, settings: RigSettings, host: Any, dormir: Any) -> int:
    preset = cargar_preset(args.preset)
    config = config_audio_desde_settings(settings)
    if args.driver:
        config = replace(config, driver=args.driver)
    if args.buffer:
        config = replace(config, buffer=args.buffer)
    host.iniciar(config)
    try:
        host.cargar_preset(preset)
        print(f"Preset {preset.id!r} corriendo en {config.driver} ({config.buffer} muestras).")
        _esperar(args.segundos, dormir)
        _informar(host)
    finally:
        host.detener()
    return 0


def _esperar(segundos: float | None, dormir: Callable[[float], None]) -> None:
    try:
        if segundos is None:
            print("Ctrl+C para terminar.")
            while True:
                dormir(1.0)
        else:
            dormir(segundos)
    except KeyboardInterrupt:
        pass


def _informar(host: Any) -> None:
    estado = host.estado()
    cortes = host.cortes
    print(
        f"Cortes: {estado.cortes} (entrada {cortes.entrada}, salida {cortes.salida}, "
        f"callback tardío {cortes.tardios})"
    )
    if estado.latencia_reportada_ms is not None:
        print(f"Latencia reportada por el stream: {estado.latencia_reportada_ms:.1f} ms")
    print(f"Latencia declarada por los plugins activos: {host.latencia_plugins_ms:.1f} ms")
    if host.ultimo_cambio_ms is not None:
        print(f"Carga del preset: {host.ultimo_cambio_ms:.0f} ms")
    if estado.ultimo_error:
        print(f"Último error: {estado.ultimo_error}")


def describir_parametros(plugin: Any) -> list[str]:
    """Una línea por parámetro: nombre para el preset | nombre en el plugin | valor | rango."""
    lineas = []
    for clave, parametro in plugin.parameters.items():
        valor = getattr(plugin, clave, "?")
        lineas.append(
            f"  {clave} | {parametro.name!r} | valor {valor!r} | {_rango(parametro)}".rstrip()
        )
    return lineas


def _rango(parametro: Any) -> str:
    tipo = getattr(parametro, "type", None)
    if tipo is bool:
        return "bool"
    if tipo is str:
        return "texto"
    unidad = f" {parametro.label}" if getattr(parametro, "label", "") else ""
    return f"rango {parametro.min_value:g} a {parametro.max_value:g}{unidad}"


def main_parametros(
    argv: list[str],
    settings: RigSettings | None = None,
    cargador: Callable[[Path], Any] = cargar_plugin_pedalboard,
) -> int:
    parser = argparse.ArgumentParser(
        prog="parametros", description="Lista los parámetros de un VST3"
    )
    parser.add_argument("plugin", help="id del plugin del preset, por ejemplo zam-gate")
    args = parser.parse_args(argv)
    _configurar_salida()
    settings = settings or RigSettings()
    try:
        ruta = resolver_plugin(args.plugin, carpetas_de_busqueda(settings))
        plugin = cargador(ruta)
    except ErrorDeRig as error:
        print(f"Error: {error}")
        return 1
    print(f"{args.plugin} ({ruta})")
    print("\n".join(describir_parametros(plugin)))
    return 0

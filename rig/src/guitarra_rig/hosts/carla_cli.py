"""Comando `host-b`: arranca Carla sin ventana con un preset, informa el estado y la cierra."""

import argparse
import time
from collections.abc import Callable
from pathlib import Path

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDeRig
from guitarra_rig.hosts import carla_medicion
from guitarra_rig.hosts.contrato import RigHost
from guitarra_rig.hosts.desde_settings import config_audio_desde_settings
from guitarra_rig.presets.cargar import cargar_preset

SEGUNDOS_POR_DEFECTO = 10


def _crear_carla(settings: RigSettings) -> RigHost:
    from guitarra_rig.hosts.carla_host import CarlaHost
    from guitarra_rig.hosts.carla_nam import estado_nam_sin_verificar

    return CarlaHost(settings, estado_nam=estado_nam_sin_verificar)


def _segundos(texto: str) -> int:
    valor = int(texto)
    if valor < 0:
        raise argparse.ArgumentTypeError("tiene que ser 0 o más")
    return valor


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="host-b", description=__doc__)
    parser.add_argument("--preset", type=Path, required=True, help="ruta del preset (JSON)")
    parser.add_argument("--segundos", type=_segundos, default=SEGUNDOS_POR_DEFECTO)
    grupo = parser.add_argument_group(
        "latencia (derivada, no medida)",
        "valor DERIVADO, no medido, y es una COTA INFERIOR: driver solo medido a este buffer "
        "+ latencia de los plugins; no incluye buffers ni retardos propios de Carla y no se "
        "puede comparar con un valor medido como si fuera igual. No lanza Carla.",
    )
    grupo.add_argument("--medir-latencia", action="store_true")
    grupo.add_argument("--repeticiones", type=int, default=20)
    grupo.add_argument("--canal-loopback-salida", type=int, default=0)
    grupo.add_argument("--driver", default=None)
    grupo.add_argument("--buffer", type=int, default=None)
    grupo.add_argument("--salida-csv", type=Path, default=None)
    return parser


def _medir_latencia_derivada(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
    settings: RigSettings,
    imprimir: Callable[[str], None],
) -> int:
    try:
        opciones = carla_medicion.OpcionesDerivada(
            preset=args.preset,
            repeticiones=args.repeticiones,
            canal_loopback_salida=args.canal_loopback_salida,
            driver=args.driver,
            buffer=args.buffer,
            salida_csv=args.salida_csv,
        )
    except ValueError as error:
        parser.error(str(error))
    try:
        return carla_medicion.correr_medicion_derivada(opciones, settings, imprimir=imprimir)
    except ErrorDeRig as exc:
        imprimir(f"Error: {exc}")
        return 1


def main(
    argv: list[str],
    *,
    crear_host: Callable[[RigSettings], RigHost] = _crear_carla,
    dormir: Callable[[float], None] = time.sleep,
    imprimir: Callable[[str], None] = print,
    settings: RigSettings | None = None,
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    settings = settings or RigSettings()
    if args.medir_latencia:
        return _medir_latencia_derivada(parser, args, settings, imprimir)
    host = crear_host(settings)
    try:
        preset = cargar_preset(args.preset)
        host.iniciar(config_audio_desde_settings(settings))
        host.cargar_preset(preset)
        imprimir(f"Carla corriendo sin ventana con el preset {preset.id!r}.")
        _informar(host, args.segundos, dormir, imprimir)
    except ErrorDeRig as exc:
        imprimir(f"Error: {exc}")
        return 1
    finally:
        host.detener()
    imprimir("Carla cerrada.")
    return 0


def _informar(
    host: RigHost, segundos: int, dormir: Callable[[float], None], imprimir: Callable[[str], None]
) -> None:
    for segundo in range(1, segundos + 1):
        dormir(1.0)
        estado = host.estado()
        error = f" error={estado.ultimo_error}" if estado.ultimo_error else ""
        imprimir(
            f"t={segundo}s corriendo={estado.corriendo} preset={estado.preset_activo} "
            f"cortes={estado.cortes}{error}"
        )

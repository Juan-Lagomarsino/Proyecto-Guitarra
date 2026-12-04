"""Comando `host-b`: arranca Carla sin ventana con un preset, informa el estado y la cierra."""

import argparse
import time
from collections.abc import Callable
from pathlib import Path

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDeRig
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
    return parser


def main(
    argv: list[str],
    *,
    crear_host: Callable[[RigSettings], RigHost] = _crear_carla,
    dormir: Callable[[float], None] = time.sleep,
    imprimir: Callable[[str], None] = print,
    settings: RigSettings | None = None,
) -> int:
    args = _parser().parse_args(argv)
    settings = settings or RigSettings()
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

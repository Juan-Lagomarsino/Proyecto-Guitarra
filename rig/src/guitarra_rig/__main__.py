"""CLI del Rig: `--diagnostico` o los subcomandos `medir-latencia`, `host-a`, `host-b`, etc."""

import argparse
import sys


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="guitarra_rig", description="Agente Rig de audio")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument(
        "--diagnostico",
        action="store_true",
        help="lista dispositivos de audio (ASIO) y carga cada VST3 instalado",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["medir-latencia"]:
        from guitarra_rig.medicion.cli import main as medir_latencia

        return medir_latencia(argv[1:])
    if argv[:1] == ["host-a"]:
        from guitarra_rig.hosts.pedalboard_cli import main_host_a

        return main_host_a(argv[1:])
    if argv[:1] == ["parametros"]:
        from guitarra_rig.hosts.pedalboard_cli import main_parametros

        return main_parametros(argv[1:])
    if argv[:1] == ["host-b"]:
        from guitarra_rig.hosts.carla_cli import main as host_b

        return host_b(argv[1:])
    args = construir_parser().parse_args(argv)
    if args.diagnostico:
        from guitarra_rig.diagnostico import diagnosticar

        return diagnosticar()
    return 2  # inalcanzable: el grupo es obligatorio


if __name__ == "__main__":
    sys.exit(main())

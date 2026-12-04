"""CLI del Rig: `python -m guitarra_rig <subcomando>`."""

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
    args = construir_parser().parse_args(argv)
    if args.diagnostico:
        from guitarra_rig.diagnostico import diagnosticar

        return diagnosticar()
    return 2  # inalcanzable: el grupo es obligatorio


if __name__ == "__main__":
    sys.exit(main())

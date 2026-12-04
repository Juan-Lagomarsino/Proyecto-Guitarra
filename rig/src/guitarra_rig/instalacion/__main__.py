"""`python -m guitarra_rig.instalacion aplicar|estado`: lo que llama scripts/install.ps1.

Las líneas `PENDIENTE_INSTALADOR|id|ruta|aviso` son para que PowerShell sepa qué lanzar; el resto
es texto para la persona.
"""

import argparse
import sys
from collections.abc import Sequence

from guitarra_rig.config import RigSettings
from guitarra_rig.instalacion.aplicar import Descargar, Resultado, Resumen, aplicar
from guitarra_rig.instalacion.catalogo import Catalogo, Pieza, leer_catalogo
from guitarra_rig.instalacion.descarga import descargar_verificado
from guitarra_rig.instalacion.estado import Entorno, Estado, decidir_estado


def entorno_desde(settings: RigSettings) -> Entorno:
    return Entorno(
        descargas=settings.downloads_dir,
        destinos={"vst3": settings.vst3_dir, "carla": settings.base_dir / "carla"},
    )


def _describir(pieza: Pieza, resumen: Resumen) -> str:
    nombre = f"{pieza.nombre} {pieza.version}"
    bajada = " (descargada y verificada)" if resumen.bajada else ""
    match resumen.resultado:
        case Resultado.YA_ESTABA:
            return f"[ya está] {nombre}"
        case Resultado.EXTRAIDA:
            return f"[listo] {nombre}{bajada}"
        case Resultado.PENDIENTE_INSTALADOR:
            return f"[pendiente de instalar] {nombre}{bajada}"
        case Resultado.PENDIENTE_MANUAL:
            return f"[pendiente, a mano] {nombre}: {pieza.aviso}"
        case Resultado.FALLO:
            return f"[falló] {nombre}: {resumen.motivo}"


def _comando_aplicar(catalogo: Catalogo, entorno: Entorno, descargar: Descargar) -> int:
    piezas = {p.id: p for p in catalogo.piezas}

    def mostrar(resumen: Resumen) -> None:
        pieza = piezas[resumen.pieza_id]
        print(_describir(pieza, resumen), flush=True)
        if resumen.resultado is Resultado.PENDIENTE_INSTALADOR:
            print(f"PENDIENTE_INSTALADOR|{pieza.id}|{resumen.ejecutable}|{pieza.aviso}", flush=True)

    resumenes = aplicar(catalogo, entorno, descargar, al_avanzar=mostrar)
    return _imprimir_resumen(resumenes)


def _imprimir_resumen(resumenes: list[Resumen]) -> int:
    fallos = [r for r in resumenes if r.resultado is Resultado.FALLO]
    pendientes = [r for r in resumenes if r.resultado.name.startswith("PENDIENTE")]
    print(
        f"Resumen: {len(resumenes)} pieza(s), {len(pendientes)} pendiente(s), "
        f"{len(fallos)} fallo(s)."
    )
    if fallos:
        print(f"ERROR: {len(fallos)} pieza(s) fallaron: " + ", ".join(r.pieza_id for r in fallos))
    return 1 if fallos else 0


def _comando_estado(catalogo: Catalogo, entorno: Entorno) -> int:
    for pieza in catalogo.piezas:
        print(f"{pieza.id}: {decidir_estado(pieza, entorno).value}")
    return 0


def _comando_comprobar(catalogo: Catalogo, entorno: Entorno, pieza_id: str | None) -> int:
    """Código 0 si la pieza quedó instalada; lo usa install.ps1 después de un asistente."""
    pieza = next((p for p in catalogo.piezas if p.id == pieza_id), None)
    if pieza is None:
        print(f"ERROR: no hay una pieza '{pieza_id}' en el catálogo", file=sys.stderr)
        return 1
    return 0 if decidir_estado(pieza, entorno) is Estado.INSTALADA else 1


def ejecutar(
    argv: Sequence[str], catalogo: Catalogo, entorno: Entorno, descargar: Descargar
) -> int:
    parser = argparse.ArgumentParser(prog="guitarra_rig.instalacion")
    parser.add_argument("comando", choices=["aplicar", "estado", "comprobar"])
    parser.add_argument("pieza", nargs="?", help="id de la pieza (solo para comprobar)")
    args = parser.parse_args(argv)
    if args.comando == "aplicar":
        return _comando_aplicar(catalogo, entorno, descargar)
    if args.comando == "comprobar":
        return _comando_comprobar(catalogo, entorno, args.pieza)
    return _comando_estado(catalogo, entorno)


def main() -> int:
    return ejecutar(
        sys.argv[1:], leer_catalogo(), entorno_desde(RigSettings()), descargar_verificado
    )


if __name__ == "__main__":
    sys.exit(main())

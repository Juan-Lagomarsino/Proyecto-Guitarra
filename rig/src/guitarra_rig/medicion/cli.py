"""Comando `medir-latencia`: latencia de ida y vuelta del driver solo (sin plugins)."""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from guitarra_rig.medicion.analisis import Aviso, ImpulsoNoDetectado, estimar_retardo
from guitarra_rig.medicion.puertos import GrabadorDuplex, InfoBuffer
from guitarra_rig.medicion.resumen import Resumen, resumir
from guitarra_rig.medicion.salida import (
    Configuracion,
    escribir_csv,
    ruta_csv_por_defecto,
)
from guitarra_rig.medicion.senal import generar_senal_prueba

MENSAJE_SIN_IMPULSO = (
    "No se detectó el impulso en la entrada. ¿Está puesto el cable de loopback "
    "(salida -> entrada)? ¿El volumen de salida y la ganancia de entrada están subidos?"
)
EPILOGO_BUFFER = (
    "Nota: --buffer es el tamaño que se PIDE. Con ASIO4ALL o FlexASIO el buffer "
    "real lo fija el driver (su panel o su configuración) y puede ser otro; por "
    "eso la tabla y el CSV registran también buffer_efectivo y la latencia que "
    "informa el stream (latencia_reportada_ms). Esa latencia solo se anota: "
    "lo que cuenta es el retardo medido por correlación."
)
MENSAJE_AVISOS = {
    Aviso.RECORTE: "AVISO: la grabación recorta (clipping); bajá el volumen o la ganancia.",
    Aviso.NIVEL_BAJO: "AVISO: nivel de entrada muy bajo; subí el volumen o la ganancia.",
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="medir-latencia", description=__doc__, epilog=EPILOGO_BUFFER
    )
    parser.add_argument(
        "--driver", default="predeterminado", help="ASIO4ALL, FlexASIO, ..."
    )
    parser.add_argument(
        "--dispositivo", default=None, help="parte del nombre del dispositivo"
    )
    parser.add_argument("--buffer", type=int, choices=(64, 128, 256), default=128)
    parser.add_argument("--frecuencia", type=int, default=48_000)
    parser.add_argument("--repeticiones", type=int, default=20)
    parser.add_argument("--canal-entrada", type=int, default=2)
    parser.add_argument("--canal-salida", type=int, default=1)
    parser.add_argument("--salida-csv", type=Path, default=None)
    return parser


def _imprimir_buffer_efectivo(config: Configuracion) -> None:
    if config.buffer_efectivo is not None:
        print(f"Buffer efectivo del stream: {config.buffer_efectivo} muestras")
        if config.buffer_efectivo != config.buffer:
            print(
                f"AVISO: el buffer efectivo ({config.buffer_efectivo}) es distinto del "
                f"pedido ({config.buffer}); lo fijó el driver. Revisá su panel."
            )
    if config.latencia_reportada_ms is not None:
        print(f"Latencia que informa el driver: {config.latencia_reportada_ms:.1f} ms")


def _imprimir_resumen(resumen: Resumen, config: Configuracion) -> None:
    print(f"Latencia de ida y vuelta, driver {config.driver}, buffer {config.buffer}")
    _imprimir_buffer_efectivo(config)
    print(f"{'':10}{'muestras':>10}{'ms':>10}")
    filas = (
        ("Mejor", resumen.mejor_muestras, resumen.mejor_ms),
        ("Mediana", resumen.mediana_muestras, resumen.mediana_ms),
        ("Peor", resumen.peor_muestras, resumen.peor_ms),
    )
    for nombre, muestras, ms in filas:
        print(f"{nombre:10}{muestras:>10.1f}{ms:>10.2f}")
    print(f"({resumen.repeticiones} repeticiones a {config.frecuencia} Hz)")


def _medir(grabador: GrabadorDuplex, frecuencia: int, repeticiones: int):
    senal = generar_senal_prueba(frecuencia)
    mediciones = [
        estimar_retardo(senal, grabador.reproducir_y_grabar(senal, frecuencia))
        for _ in range(repeticiones)
    ]
    return [m.retardo_muestras for m in mediciones], {
        a for m in mediciones for a in m.avisos
    }


def _crear_grabador_real(args: argparse.Namespace) -> GrabadorDuplex:
    from guitarra_rig.medicion.grabador_sounddevice import GrabadorSounddevice

    return GrabadorSounddevice(
        args.driver,
        args.dispositivo,
        args.buffer,
        args.canal_entrada,
        args.canal_salida,
    )


def main(argv: list[str] | None = None, grabador: GrabadorDuplex | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        grabador = grabador or _crear_grabador_real(args)
        dispositivo = getattr(
            grabador, "nombre_dispositivo", args.dispositivo or args.driver
        )  # antes de medir: si falla, no se pierde nada
        retardos, avisos = _medir(grabador, args.frecuencia, args.repeticiones)
    except ImpulsoNoDetectado:
        print(MENSAJE_SIN_IMPULSO, file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 - dispositivo ausente, driver caído, etc.
        print(f"No se pudo medir: {error}", file=sys.stderr)
        return 3
    info = getattr(grabador, "info_buffer", InfoBuffer())
    fecha = datetime.now(UTC)
    config = Configuracion(
        driver=args.driver,
        dispositivo=dispositivo,
        buffer=args.buffer,
        frecuencia=args.frecuencia,
        buffer_efectivo=info.buffer_efectivo,
        latencia_reportada_ms=info.latencia_reportada_ms,
    )
    destino = args.salida_csv or ruta_csv_por_defecto(config, fecha)
    escribir_csv(destino, config, retardos, fecha)
    _imprimir_resumen(resumir(retardos, args.frecuencia), config)
    for aviso in sorted(avisos, key=lambda a: a.value):
        print(MENSAJE_AVISOS[aviso])
    print(f"CSV: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

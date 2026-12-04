"""Partes de la tabla en castellano que comparten `medir-latencia` y la medición por host."""

from collections.abc import Callable, Iterable

from guitarra_rig.medicion.analisis import Aviso
from guitarra_rig.medicion.resumen import Resumen
from guitarra_rig.medicion.salida import Configuracion

MENSAJE_SIN_IMPULSO = (
    "No se detectó el impulso en la entrada. ¿Está puesto el cable de loopback "
    "(salida -> entrada)? ¿El volumen de salida y la ganancia de entrada están subidos?"
)
MENSAJE_AVISOS = {
    Aviso.RECORTE: "AVISO: la grabación recorta (clipping); bajá el volumen o la ganancia.",
    Aviso.NIVEL_BAJO: "AVISO: nivel de entrada muy bajo; subí el volumen o la ganancia.",
}


def imprimir_buffer_efectivo(
    config: Configuracion, imprimir: Callable[[str], None] = print
) -> None:
    if config.buffer_efectivo is not None:
        imprimir(f"Buffer efectivo del stream: {config.buffer_efectivo} muestras")
        if config.buffer_efectivo != config.buffer:
            imprimir(
                f"AVISO: el buffer efectivo ({config.buffer_efectivo}) es distinto del "
                f"pedido ({config.buffer}); lo fijó el driver. Revisá su panel."
            )
    if config.latencia_reportada_ms is not None:
        imprimir(f"Latencia que informa el driver: {config.latencia_reportada_ms:.1f} ms")


def imprimir_filas(
    resumen: Resumen, frecuencia: int, imprimir: Callable[[str], None] = print
) -> None:
    imprimir(f"{'':10}{'muestras':>10}{'ms':>10}")
    filas = (
        ("Mejor", resumen.mejor_muestras, resumen.mejor_ms),
        ("Mediana", resumen.mediana_muestras, resumen.mediana_ms),
        ("Peor", resumen.peor_muestras, resumen.peor_ms),
    )
    for nombre, muestras, ms in filas:
        imprimir(f"{nombre:10}{muestras:>10.1f}{ms:>10.2f}")
    imprimir(f"({resumen.repeticiones} repeticiones a {frecuencia} Hz)")


def imprimir_avisos(avisos: Iterable[Aviso], imprimir: Callable[[str], None] = print) -> None:
    for aviso in sorted(avisos, key=lambda a: a.value):
        imprimir(MENSAJE_AVISOS[aviso])

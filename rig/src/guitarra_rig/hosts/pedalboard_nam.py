"""Carga del modelo .nam y de la IR en el plugin de NAM sin abrir su ventana.

SIN VERIFICAR CON EL PLUGIN REAL (en esta PC no estaba instalado al escribirlo). El plugin de NAM
está hecho con iPlug2 y guarda las dos rutas dentro del estado del plugin: un encabezado
`###NeuralAmpModeler###`, la versión, la ruta del modelo y la ruta de la IR, cada una como cadena
con prefijo de largo (int32 little endian), y después los parámetros. Acá se lee `raw_state`, se
reemplazan esas cadenas y se vuelve a escribir. Después se relee y se comprueba que el plugin las
tomó; si el formato no es el esperado se falla con un error claro en vez de seguir en silencio.
"""

import struct
from pathlib import Path
from typing import Any

from guitarra_rig.errores import ErrorDeHost, PresetInvalido

ENCABEZADO = b"###NeuralAmpModeler###"
_INT32 = struct.Struct("<i")


class ModeloNamNoEncontrado(PresetInvalido):
    """El archivo .nam del preset no existe."""


class IrNoEncontrada(PresetInvalido):
    """El archivo de IR del preset no existe."""


class EstadoNamNoReconocido(ErrorDeHost):
    """El estado del plugin de NAM no tiene la forma esperada."""


def _cadena(texto: bytes) -> bytes:
    return _INT32.pack(len(texto)) + texto


def _leer_cadena(datos: bytes, pos: int) -> tuple[bytes, int]:
    if pos + 4 > len(datos):
        raise EstadoNamNoReconocido("El estado de NAM está truncado.")
    (largo,) = _INT32.unpack_from(datos, pos)
    fin = pos + 4 + largo
    if largo < 0 or fin > len(datos):
        raise EstadoNamNoReconocido("El estado de NAM tiene una cadena con largo inválido.")
    return datos[pos + 4 : fin], fin


def _inicio_del_encabezado(estado: bytes) -> int:
    indice = estado.find(ENCABEZADO)
    if indice < 4 or _INT32.unpack_from(estado, indice - 4)[0] != len(ENCABEZADO):
        raise EstadoNamNoReconocido(
            "No se reconoce el estado del plugin de NAM (falta el encabezado esperado). "
            "Esta versión de NAM guarda su estado de otra forma: hay que revisar "
            "guitarra_rig.hosts.pedalboard_nam."
        )
    return indice


def leer_rutas_estado_nam(estado: bytes) -> tuple[str, str]:
    """(ruta del modelo, ruta de la IR) guardadas en el estado; cadenas vacías si no hay."""
    pos = _inicio_del_encabezado(estado) + len(ENCABEZADO)
    _, pos = _leer_cadena(estado, pos)  # versión
    modelo, pos = _leer_cadena(estado, pos)
    ir, _ = _leer_cadena(estado, pos)
    return modelo.decode("utf-8"), ir.decode("utf-8")


def reescribir_estado_nam(estado: bytes, modelo: str | None, ir: str | None) -> bytes:
    """Estado nuevo con las rutas dadas (None conserva la que había). El resto queda igual."""
    indice = _inicio_del_encabezado(estado)
    pos = indice + len(ENCABEZADO)
    version, pos = _leer_cadena(estado, pos)
    modelo_actual, pos = _leer_cadena(estado, pos)
    ir_actual, pos = _leer_cadena(estado, pos)
    nuevo_modelo = modelo_actual if modelo is None else modelo.encode("utf-8")
    nueva_ir = ir_actual if ir is None else ir.encode("utf-8")
    cuerpo = _cadena(ENCABEZADO) + _cadena(version) + _cadena(nuevo_modelo) + _cadena(nueva_ir)
    nuevo = estado[: indice - 4] + cuerpo + estado[pos:]
    return _corregir_largo_del_chunk(estado, nuevo, indice - 4)


def _corregir_largo_del_chunk(viejo: bytes, nuevo: bytes, inicio_chunk: int) -> bytes:
    """Si justo antes del chunk hay su largo total (int32), lo actualiza al largo nuevo."""
    if inicio_chunk < 4:
        return nuevo
    (declarado,) = _INT32.unpack_from(viejo, inicio_chunk - 4)
    if declarado != len(viejo) - inicio_chunk:
        return nuevo
    corregido = _INT32.pack(len(nuevo) - inicio_chunk)
    return nuevo[: inicio_chunk - 4] + corregido + nuevo[inicio_chunk:]


def verificar_archivos_nam(modelo: Path | None, ir: Path | None) -> None:
    if modelo is not None and not modelo.is_file():
        raise ModeloNamNoEncontrado(f"No se encontró el modelo de NAM: {modelo}.")
    if ir is not None and not ir.is_file():
        raise IrNoEncontrada(f"No se encontró la IR de la caja: {ir}.")


def configurar_nam(plugin: Any, modelo: Path | None, ir: Path | None) -> None:
    """Fija modelo e IR en el plugin por su estado y verifica que los tomó.

    None no hereda lo que tenía la instancia (venía de otro preset): deja la ruta vacía."""
    verificar_archivos_nam(modelo, ir)
    esperado_modelo = "" if modelo is None else str(modelo)
    esperada_ir = "" if ir is None else str(ir)
    plugin.raw_state = reescribir_estado_nam(plugin.raw_state, esperado_modelo, esperada_ir)
    modelo_leido, ir_leida = leer_rutas_estado_nam(plugin.raw_state)
    if modelo_leido != esperado_modelo:
        raise EstadoNamNoReconocido("NAM no tomó el modelo por su estado (sin verificar).")
    if ir_leida != esperada_ir:
        raise EstadoNamNoReconocido("NAM no tomó la IR por su estado (sin verificar).")


_NOMBRES_INTERRUPTOR_IR = ("ir_toggle", "irtoggle", "ir_enabled", "ir")


def _interruptor_ir(plugin: Any) -> str | None:
    return next((n for n in _NOMBRES_INTERRUPTOR_IR if n in plugin.parameters), None)


def conmutar_ir_integrada(plugin: Any, activa: bool) -> None:
    """Enciende o apaga el cargador de IR de NAM. Sin verificar (depende del nombre)."""
    nombre = _interruptor_ir(plugin)
    if nombre is None:
        raise PresetInvalido(
            "No se puede bypassear la IR: NAM no expone un interruptor de IR entre sus parámetros."
        )
    setattr(plugin, nombre, activa)


def fijar_ir_integrada(plugin: Any, activa: bool) -> None:
    """Estado inicial del interruptor de IR al cargar un preset (siempre se fija, para no heredar
    el de otro preset). Si NAM no tiene interruptor, solo falla cuando hay que apagarla."""
    if _interruptor_ir(plugin) is None and activa:
        return
    conmutar_ir_integrada(plugin, activa)

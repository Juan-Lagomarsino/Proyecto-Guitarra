"""Medición de latencia del host A: guitarra -> cadena -> salida, desde adentro del callback.

ASIO4ALL admite un solo cliente: con el host corriendo, `medir-latencia` no puede abrir el
dispositivo. Por eso la mide el propio host, con el mismo stream que usa en vivo:

- Por el canal de loopback sale el chirp CRUDO (sin pasar por la cadena). Un cable lo lleva de
  vuelta a la entrada de la guitarra.
- Esa entrada entra por el camino normal del host (la cadena del preset) y el callback graba,
  en un buffer prealocado, lo que la cadena entrega. Esa salida procesada va a OTRO canal
  (`canal_proceso_salida`): el canal de loopback se sobrescribe en cada callback con el chirp o
  silencio, así que nunca recibe la salida de la cadena y no hay realimentación.

Por qué el número es el del camino guitarra -> auriculares: la posición del chirp en la salida
de la cadena, contada desde que se emitió, suma (1) la latencia de salida del driver, (2) la de
entrada del driver y (3) lo que retrasa la cadena (la latencia de los plugins). Una nota de la
guitarra recorre (2), (3) y (1) en ese mismo orden con el mismo callback dúplex: el cable solo
cierra el lazo salida -> entrada y no suma retardo propio.
"""

import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import ErrorDeHost
from guitarra_rig.hosts.contrato import ConfigAudio
from guitarra_rig.hosts.desde_settings import config_audio_desde_settings
from guitarra_rig.hosts.pedalboard_audio import (
    Callback,
    FabricaDeStream,
    abrir_stream_sounddevice,
    buscar_dispositivo_asio,
)
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.medicion.analisis import (
    ImpulsoNoDetectado,
    RetardoFueraDeRango,
    estimar_retardo,
)
from guitarra_rig.medicion.informe_host import (
    Metodo,
    ResultadoHost,
    publicar,
)
from guitarra_rig.medicion.salida import Configuracion
from guitarra_rig.medicion.senal import DURACION_TOTAL_S, generar_senal_prueba
from guitarra_rig.medicion.tabla import MENSAJE_SIN_IMPULSO
from guitarra_rig.presets.cargar import cargar_preset
from guitarra_rig.presets.esquema import Preset

NOMBRE_HOST = "host-a"
SALIDA_SIN_IMPULSO = 2
SALIDA_NO_SE_PUDO_MEDIR = 3
SALIDA_CON_CORTES = 4
MAX_REINTENTOS = 2  # veces que se repiten las repeticiones con cortes
ESTABILIZACION_S = 0.3  # deja correr la cadena antes de emitir el primer chirp
PASO_DE_ESPERA_S = 0.1
COLUMNA_LOOPBACK = 0  # orden de los canales del stream: (loopback, proceso)
COLUMNA_PROCESO = 1

FabricaDeHost = Callable[[RigSettings, FabricaDeStream], Any]
AbridorDeStream = FabricaDeStream


@dataclass(frozen=True)
class OpcionesMedicion:
    preset: Path
    repeticiones: int = 20
    canal_loopback_salida: int = 0
    canal_proceso_salida: int = 1
    driver: str | None = None
    buffer: int | None = None
    salida_csv: Path | None = None

    def __post_init__(self) -> None:
        if self.repeticiones < 1:
            raise ValueError("Hace falta al menos una repetición.")
        if self.canal_loopback_salida == self.canal_proceso_salida:
            raise ValueError(
                "Los canales de salida de loopback y de proceso tienen que ser distintos: "
                "si no, la cadena se realimentaría."
            )


class RegistroDeMedicion:
    """Emite el chirp por el loopback y graba la salida de la cadena. Sin reservas en el callback:
    los arrays se crean en `preparar` (hilo de control) y el callback solo copia trozos.

    Cuenta los cortes de audio por repetición: la fuente es el contador del host (`conectar`)."""

    def __init__(self, senal: np.ndarray) -> None:
        self._senal = senal
        self._largo_ventana = len(senal)
        self._armado = False
        self._fuente_de_cortes: Callable[[], int] | None = None
        self._cortes_vistos = 0
        self.bloque_efectivo: int | None = None  # tamaño real de los callbacks del driver
        self.cortes: list[int] = []  # por repetición de la pasada actual
        self.preparar(0)

    def conectar_cortes(self, fuente: Callable[[], int]) -> None:
        self._fuente_de_cortes = fuente

    def detener(self) -> None:
        """Deja de emitir. Hay que dejar pasar un callback antes de `preparar`."""
        self._armado = False

    def preparar(self, repeticiones: int) -> None:
        """Arma una pasada de `repeticiones` chirps seguidos; se arma al final, con todo listo."""
        self._armado = False
        self._emision = np.tile(self._senal, repeticiones).astype(np.float32)
        self._grabacion = np.zeros_like(self._emision)
        self._posicion = 0
        self.cortes = [0] * repeticiones
        self._armado = repeticiones > 0

    @property
    def completo(self) -> bool:
        return self._posicion >= len(self._emision)

    def ventanas(self) -> list[np.ndarray]:
        """Lo grabado en cada repetición; el chirp se emitió en la primera muestra de cada una."""
        largo = self._largo_ventana
        return [
            self._grabacion[i : i + largo].astype(np.float64)
            for i in range(0, len(self._grabacion), largo)
        ]

    def envolver(self, callback: Callback) -> Callback:
        """Callback del host + registro: el host procesa como siempre y después se graba su salida
        y se pisa el canal de loopback."""

        def envuelto(indata: Any, outdata: Any, frames: int, tiempo: Any, status: Any) -> None:
            callback(indata, outdata, frames, tiempo, status)
            self._contar_cortes()
            self._registrar(outdata, frames)

        return envuelto

    def _contar_cortes(self) -> None:
        if self._fuente_de_cortes is None:
            return
        actual = self._fuente_de_cortes()
        nuevos = actual - self._cortes_vistos
        self._cortes_vistos = actual
        if nuevos > 0 and self._armado:
            repeticion = min(self._posicion // self._largo_ventana, len(self.cortes) - 1)
            self.cortes[repeticion] += nuevos

    def _registrar(self, outdata: Any, frames: int) -> None:
        if not self._armado:
            outdata[:, COLUMNA_LOOPBACK] = 0.0
            return
        if self.bloque_efectivo is None:
            self.bloque_efectivo = frames
        inicio = self._posicion
        n = min(frames, len(self._emision) - inicio)
        # primero se graba la cadena, después se pisa el loopback
        outdata[:, COLUMNA_LOOPBACK] = 0.0
        if n > 0:
            self._grabacion[inicio : inicio + n] = outdata[:n, COLUMNA_PROCESO]
            outdata[:n, COLUMNA_LOOPBACK] = self._emision[inicio : inicio + n]
            self._posicion = inicio + n


def _crear_host(settings: RigSettings, fabrica_stream: FabricaDeStream) -> PedalboardHost:
    return PedalboardHost(settings, fabrica_stream=fabrica_stream)


def nombre_real_del_dispositivo(config: ConfigAudio) -> str:
    """Nombre del dispositivo ASIO que abre el stream (el driver si no se puede consultar)."""
    try:
        os.environ.setdefault("SD_ENABLE_ASIO", "1")  # antes del import
        import sounddevice as sd

        return str(sd.query_devices(buscar_dispositivo_asio(sd, config.driver))["name"])
    except Exception:  # noqa: BLE001 - es solo una etiqueta del CSV
        return config.driver


def _config(opciones: OpcionesMedicion, settings: RigSettings) -> ConfigAudio:
    config = config_audio_desde_settings(settings)
    if opciones.driver:
        config = replace(config, driver=opciones.driver)
    if opciones.buffer:
        config = replace(config, buffer=opciones.buffer)
    salidas = (opciones.canal_loopback_salida, opciones.canal_proceso_salida)
    return replace(config, canales_salida=salidas)


def _grabar_pasada(
    registro: RegistroDeMedicion, repeticiones: int, dormir: Callable[[float], None]
) -> None:
    registro.detener()
    dormir(ESTABILIZACION_S)  # deja correr la cadena (y vaciar el callback) antes del chirp
    registro.preparar(repeticiones)
    limite = repeticiones * DURACION_TOTAL_S * 2 + 5
    esperado = 0.0
    while not registro.completo:
        if esperado > limite:
            raise ErrorDeHost(
                "El stream no entregó audio: el callback no avanzó en "
                f"{limite:.0f} s. ¿El driver ASIO está corriendo?"
            )
        dormir(PASO_DE_ESPERA_S)
        esperado += PASO_DE_ESPERA_S


@dataclass(frozen=True)
class _Pasadas:
    ventanas: list[np.ndarray]
    cortes: list[int]  # por repetición, de la última vez que se grabó cada una
    reintentos: int
    descartadas: int  # repeticiones que se descartaron al menos una vez


def _grabar_con_reintentos(
    registro: RegistroDeMedicion, repeticiones: int, dormir: Callable[[float], None]
) -> _Pasadas:
    """Graba todas las repeticiones; las que tuvieron cortes se descartan y se repiten, hasta
    MAX_REINTENTOS veces (cada reintento graba juntas las que siguen mal)."""
    ventanas: list[np.ndarray] = [np.zeros(0)] * repeticiones
    cortes = [0] * repeticiones
    pendientes = list(range(repeticiones))
    descartadas: set[int] = set()
    reintentos = 0
    while True:
        _grabar_pasada(registro, len(pendientes), dormir)
        for indice, ventana, cortes_ventana in zip(
            pendientes, registro.ventanas(), registro.cortes, strict=True
        ):
            ventanas[indice], cortes[indice] = ventana, cortes_ventana
        pendientes = [i for i in pendientes if cortes[i]]
        if not pendientes or reintentos == MAX_REINTENTOS:
            break
        descartadas.update(pendientes)
        reintentos += 1
    return _Pasadas(ventanas, cortes, reintentos, len(descartadas))


@dataclass(frozen=True)
class _Captura:
    pasadas: _Pasadas
    dispositivo: str
    bloque_efectivo: int | None
    latencia_plugins_ms: float
    latencia_reportada_ms: float | None
    error: str | None


def _capturar(
    opciones: OpcionesMedicion,
    preset: Preset,
    config: ConfigAudio,
    settings: RigSettings,
    registro: RegistroDeMedicion,
    fabrica_host: FabricaDeHost,
    abrir_stream: AbridorDeStream,
    dormir: Callable[[float], None],
    nombre_dispositivo: Callable[[ConfigAudio], str],
) -> _Captura:
    host = fabrica_host(settings, lambda cfg, cb: abrir_stream(cfg, registro.envolver(cb)))
    registro.conectar_cortes(lambda: host.cortes.total)
    host.iniciar(config)
    try:
        dispositivo = nombre_dispositivo(config)
        host.cargar_preset(preset)
        pasadas = _grabar_con_reintentos(registro, opciones.repeticiones, dormir)
        estado = host.estado()
        return _Captura(
            pasadas=pasadas,
            dispositivo=dispositivo,
            bloque_efectivo=registro.bloque_efectivo,
            latencia_plugins_ms=host.latencia_plugins_ms,
            latencia_reportada_ms=estado.latencia_reportada_ms,
            error=estado.ultimo_error,
        )
    finally:
        host.detener()


def _fallar(mensaje: str, codigo: int) -> int:
    print(mensaje, file=sys.stderr)
    return codigo


def correr_medicion(
    opciones: OpcionesMedicion,
    settings: RigSettings,
    *,
    fabrica_host: FabricaDeHost = _crear_host,
    abrir_stream: AbridorDeStream = abrir_stream_sounddevice,
    dormir: Callable[[float], None] = time.sleep,
    imprimir: Callable[[str], None] = print,
    nombre_dispositivo: Callable[[ConfigAudio], str] = nombre_real_del_dispositivo,
) -> int:
    """Mide, informa y escribe el CSV. 0 = ok, 2 = no se detectó el chirp, 3 = falló el callback,
    4 = quedaron repeticiones con cortes tras los reintentos (medición no válida).
    Los errores del host (driver ausente, etc.) suben como ErrorDeRig."""
    config = _config(opciones, settings)
    senal = generar_senal_prueba(config.frecuencia)
    registro = RegistroDeMedicion(senal)
    imprimir(
        f"Loopback: el chirp sale por la salida {opciones.canal_loopback_salida} y tiene que "
        f"volver por la entrada {config.canal_guitarra} (base 0); la cadena sale por la "
        f"salida {opciones.canal_proceso_salida}."
    )
    preset = cargar_preset(opciones.preset)
    captura = _capturar(
        opciones, preset, config, settings, registro, fabrica_host, abrir_stream, dormir,
        nombre_dispositivo,
    )  # fmt: skip
    if captura.error:
        return _fallar(f"No se pudo medir: {captura.error}", SALIDA_NO_SE_PUDO_MEDIR)
    pasadas = captura.pasadas
    try:
        mediciones = [estimar_retardo(senal, ventana) for ventana in pasadas.ventanas]
    except ImpulsoNoDetectado:
        return _fallar(MENSAJE_SIN_IMPULSO, SALIDA_SIN_IMPULSO)
    except RetardoFueraDeRango as error:
        return _fallar(
            f"La latencia no entra en la ventana de medición: {error}", SALIDA_SIN_IMPULSO
        )
    resultado = ResultadoHost(
        host=NOMBRE_HOST,
        preset=preset.id,
        metodo=Metodo.MEDIDO,
        latencia_plugins_ms=captura.latencia_plugins_ms,
        config=Configuracion(
            driver=config.driver,
            dispositivo=captura.dispositivo,
            buffer=config.buffer,
            frecuencia=config.frecuencia,
            buffer_efectivo=captura.bloque_efectivo,
            latencia_reportada_ms=captura.latencia_reportada_ms,
        ),
        retardos_muestras=[m.retardo_muestras for m in mediciones],
        avisos=frozenset(aviso for m in mediciones for aviso in m.avisos),
        cortes=pasadas.cortes,
        reintentos=pasadas.reintentos,
        descartadas=pasadas.descartadas,
    )
    publicar(resultado, opciones.salida_csv, imprimir)
    if any(pasadas.cortes):
        return _fallar("Error: medición con cortes, no válida.", SALIDA_CON_CORTES)
    return 0

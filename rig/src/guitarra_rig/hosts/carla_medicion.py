"""Latencia del host B (Carla): valor DERIVADO, no medido.

Spike (F4a-T05a, evidencia en el reporte): dentro de Carla no hay cómo grabar el camino
entrada -> cadena -> salida con un solo cliente ASIO.
- `Carla.exe --no-gui` solo se controla por OSC (set_parameter_value, set_active) y OSC no
  expone latencia ni audio. El plugin interno "audiofile" solo reproduce; Carla no trae un
  grabador de la salida del motor (la DLL no exporta nada de grabación).
- La única consulta de latencia es `carla_get_plugin_latency` de libcarla_standalone2.dll,
  dentro de un motor propio en este proceso; sobre los 6 VST3 del catálogo da lo mismo que
  `reported_latency_samples` de pedalboard (ZaMaximX2: 480 muestras, el resto 0).
- Cuando el host B corre, el único cliente de ASIO4ALL es Carla, y esta medición ocupa el
  dispositivo antes de que Carla exista: por eso Carla no se lanza acá.

Entonces: latencia derivada = latencia de ida y vuelta del driver SOLO, medida al mismo buffer
con el cable de loopback (el mismo chirp y la misma correlación de `medir-latencia`), más la
latencia declarada por los plugins del preset (consultada con pedalboard sobre los mismos
VST3). No incluye ningún buffer propio de Carla: en modo patchbay el grafo procesa en el mismo
callback del driver, pero eso no se pudo medir. La tabla y el CSV lo marcan como "derivado".
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from guitarra_rig.config import RigSettings
from guitarra_rig.hosts.contrato import ConfigAudio
from guitarra_rig.hosts.desde_settings import config_audio_desde_settings
from guitarra_rig.hosts.pedalboard_audio import FabricaDeStream
from guitarra_rig.hosts.pedalboard_host import PedalboardHost
from guitarra_rig.medicion.analisis import ImpulsoNoDetectado, RetardoFueraDeRango
from guitarra_rig.medicion.cli import medir_repeticiones
from guitarra_rig.medicion.informe_host import (
    Metodo,
    ResultadoHost,
    publicar,
)
from guitarra_rig.medicion.puertos import GrabadorDuplex, InfoBuffer
from guitarra_rig.medicion.salida import Configuracion
from guitarra_rig.medicion.tabla import MENSAJE_SIN_IMPULSO
from guitarra_rig.presets.cargar import cargar_preset
from guitarra_rig.presets.esquema import Preset

NOMBRE_HOST = "host-b"
SALIDA_SIN_IMPULSO = 2
SALIDA_NO_SE_PUDO_MEDIR = 3

FabricaDeHostSinAudio = Callable[[RigSettings, FabricaDeStream], Any]
CreadorDeGrabador = Callable[[ConfigAudio, "OpcionesDerivada"], GrabadorDuplex]
ConsultaDeLatencia = Callable[[RigSettings, Preset], int]


@dataclass(frozen=True)
class OpcionesDerivada:
    preset: Path
    repeticiones: int = 20
    canal_loopback_salida: int = 0  # base 0; el chirp vuelve por el canal de la guitarra
    driver: str | None = None
    buffer: int | None = None
    salida_csv: Path | None = None

    def __post_init__(self) -> None:
        if self.repeticiones < 1:
            raise ValueError("Hace falta al menos una repetición.")
        if self.canal_loopback_salida < 0:
            raise ValueError("El canal de salida no puede ser negativo (se cuenta desde 0).")


class _StreamNulo:
    """Stream que no abre ningún dispositivo: solo sirve para cargar el preset y leer plugins."""

    latency = 0.0

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


def _host_sin_audio(settings: RigSettings, fabrica_stream: FabricaDeStream) -> PedalboardHost:
    return PedalboardHost(settings, fabrica_stream=fabrica_stream)


def latencia_de_plugins_muestras(
    settings: RigSettings,
    preset: Preset,
    fabrica_host: FabricaDeHostSinAudio = _host_sin_audio,
) -> int:
    """Latencia declarada por los plugins del preset (lookahead del limitador, etc.), en muestras.

    Carga el preset en un host de pedalboard con un stream nulo: no toca el dispositivo."""
    config = config_audio_desde_settings(settings)
    host = fabrica_host(settings, lambda cfg, callback: _StreamNulo())
    host.iniciar(config)
    try:
        host.cargar_preset(preset)
        return round(host.latencia_plugins_ms * config.frecuencia / 1000)
    finally:
        host.detener()


def _crear_grabador_real(config: ConfigAudio, opciones: OpcionesDerivada) -> GrabadorDuplex:
    from guitarra_rig.medicion.grabador_sounddevice import GrabadorSounddevice

    # el grabador usa canales base 1 (sounddevice); el Rig, base 0
    return GrabadorSounddevice(
        config.driver,
        None,
        config.buffer,
        canal_entrada=config.canal_guitarra + 1,
        canal_salida=opciones.canal_loopback_salida + 1,
    )


def _config(opciones: OpcionesDerivada, settings: RigSettings) -> ConfigAudio:
    config = config_audio_desde_settings(settings)
    if opciones.driver:
        config = replace(config, driver=opciones.driver)
    if opciones.buffer:
        config = replace(config, buffer=opciones.buffer)
    return replace(config, canales_salida=(opciones.canal_loopback_salida,))


def _fallar(mensaje: str, codigo: int) -> int:
    print(mensaje, file=sys.stderr)
    return codigo


def correr_medicion_derivada(
    opciones: OpcionesDerivada,
    settings: RigSettings,
    *,
    crear_grabador: CreadorDeGrabador = _crear_grabador_real,
    latencia_plugins: ConsultaDeLatencia = latencia_de_plugins_muestras,
    imprimir: Callable[[str], None] = print,
) -> int:
    """0 = ok, 2 = no se detectó el chirp del driver, 3 = el driver no abrió o falló.
    Los problemas del preset o de los plugins suben como ErrorDeRig, antes de tocar el audio."""
    config = _config(opciones, settings)
    preset = cargar_preset(opciones.preset)
    plugins_muestras = latencia_plugins(settings, preset)
    imprimir(
        f"Midiendo el driver solo (Carla no se lanza): chirp por la salida "
        f"{opciones.canal_loopback_salida}, de vuelta por la entrada {config.canal_guitarra} "
        f"(base 0)."
    )
    try:
        grabador = crear_grabador(config, opciones)
        dispositivo = getattr(grabador, "nombre_dispositivo", config.driver)
        retardos_driver, avisos = medir_repeticiones(
            grabador, config.frecuencia, opciones.repeticiones
        )
    except ImpulsoNoDetectado:
        return _fallar(MENSAJE_SIN_IMPULSO, SALIDA_SIN_IMPULSO)
    except RetardoFueraDeRango as error:
        return _fallar(
            f"La latencia no entra en la ventana de medición: {error}", SALIDA_SIN_IMPULSO
        )
    except Exception as error:  # noqa: BLE001 - dispositivo ausente, driver caído, etc.
        return _fallar(f"No se pudo medir: {error}", SALIDA_NO_SE_PUDO_MEDIR)
    info = getattr(grabador, "info_buffer", None) or InfoBuffer()
    resultado = ResultadoHost(
        host=NOMBRE_HOST,
        preset=preset.id,
        metodo=Metodo.DERIVADO,
        latencia_plugins_ms=plugins_muestras * 1000 / config.frecuencia,
        config=Configuracion(
            driver=config.driver,
            dispositivo=dispositivo,
            buffer=config.buffer,
            frecuencia=config.frecuencia,
            buffer_efectivo=info.buffer_efectivo,
            latencia_reportada_ms=info.latencia_reportada_ms,
        ),
        retardos_muestras=[r + plugins_muestras for r in retardos_driver],
        avisos=frozenset(avisos),
    )
    publicar(resultado, opciones.salida_csv, imprimir)
    return 0

"""Stream dúplex ASIO con sounddevice. Se importa sounddevice recién al abrir (SD_ENABLE_ASIO)."""

import os
from collections.abc import Callable
from typing import Any, Protocol

from guitarra_rig.errores import DriverNoDisponible
from guitarra_rig.hosts.contrato import ConfigAudio

Callback = Callable[[Any, Any, int, Any, Any], None]


class StreamAudio(Protocol):
    """Lo que el host necesita del stream de sounddevice."""

    latency: Any  # segundos; en un stream dúplex, (entrada, salida)

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


FabricaDeStream = Callable[[ConfigAudio, Callback], StreamAudio]


def buscar_dispositivo_asio(sd: Any, driver: str) -> int:
    """Índice del dispositivo del host API ASIO cuyo nombre contiene `driver`."""
    hostapis = sd.query_hostapis()
    indices_asio = [i for i, h in enumerate(hostapis) if "ASIO" in h["name"].upper()]
    if not indices_asio:
        raise DriverNoDisponible(
            "PortAudio no ve ningún host ASIO. Instalá ASIO4ALL o FlexASIO "
            "(scripts\\install.ps1) y revisá que SD_ENABLE_ASIO=1 esté seteada antes de importar."
        )
    candidatos: list[str] = []
    for indice, dispositivo in enumerate(sd.query_devices()):
        if dispositivo["hostapi"] not in indices_asio:
            continue
        candidatos.append(dispositivo["name"])
        if driver.lower() in dispositivo["name"].lower():
            return indice
    disponibles = ", ".join(candidatos) or "ninguno"
    raise DriverNoDisponible(
        f"El driver ASIO {driver!r} no está instalado. Drivers ASIO que ve PortAudio: "
        f"{disponibles}."
    )


def abrir_stream_sounddevice(config: ConfigAudio, callback: Callback) -> StreamAudio:
    """Stream dúplex: entrada = canal de guitarra (mono), salida = canales_salida.
    Devuelve el stream sin arrancar."""
    os.environ.setdefault("SD_ENABLE_ASIO", "1")  # antes del import de sounddevice
    import sounddevice as sd

    dispositivo = buscar_dispositivo_asio(sd, config.driver)
    info = sd.query_devices(dispositivo)
    _verificar_canales(config, info)
    entrada = sd.AsioSettings(channel_selectors=[config.canal_guitarra])
    salida = sd.AsioSettings(channel_selectors=list(config.canales_salida))
    try:
        return sd.Stream(
            device=(dispositivo, dispositivo),
            samplerate=config.frecuencia,
            blocksize=config.buffer,
            channels=(1, len(config.canales_salida)),
            dtype="float32",
            latency="low",
            callback=callback,
            extra_settings=(entrada, salida),
        )
    except sd.PortAudioError as error:
        raise DriverNoDisponible(
            f"No se pudo abrir el driver ASIO {config.driver!r} a {config.frecuencia} Hz con "
            f"buffer de {config.buffer} muestras: {error}"
        ) from error


def _verificar_canales(config: ConfigAudio, info: Any) -> None:
    if config.canal_guitarra >= info["max_input_channels"]:
        raise DriverNoDisponible(
            f"El canal de guitarra {config.canal_guitarra} (base 0) no existe: "
            f"{info['name']} tiene {info['max_input_channels']} entradas."
        )
    if max(config.canales_salida) >= info["max_output_channels"]:
        raise DriverNoDisponible(
            f"Los canales de salida {config.canales_salida} (base 0) no existen: "
            f"{info['name']} tiene {info['max_output_channels']} salidas."
        )

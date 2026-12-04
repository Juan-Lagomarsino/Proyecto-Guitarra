"""Implementación real de GrabadorDuplex con sounddevice (driver ASIO, sin host ni plugins)."""

import os

import numpy as np

from guitarra_rig.medicion.puertos import InfoBuffer


class DispositivoNoEncontrado(Exception):
    pass


def _importar_sounddevice():
    os.environ.setdefault("SD_ENABLE_ASIO", "1")  # antes del import
    import sounddevice

    return sounddevice


def resolver_dispositivo(sd, driver: str, dispositivo: str | None) -> int | None:
    """Índice del dispositivo ASIO que corresponde, o None para el predeterminado.

    `driver` "predeterminado" no exige ASIO (útil para probar sin hardware).
    """
    if driver.lower() == "predeterminado" and dispositivo is None:
        return None
    clave = (dispositivo or driver).lower()
    asio = [i for i, api in enumerate(sd.query_hostapis()) if api["name"] == "ASIO"]
    for indice, info in enumerate(sd.query_devices()):
        if info["hostapi"] in asio and clave in info["name"].lower():
            return indice
    raise DispositivoNoEncontrado(
        f"no hay un dispositivo ASIO que contenga '{clave}'. ¿Está instalado el driver?"
    )


class GrabadorSounddevice:
    def __init__(
        self,
        driver: str,
        dispositivo: str | None,
        buffer: int,
        canal_entrada: int = 2,
        canal_salida: int = 1,
    ) -> None:
        self._sd = _importar_sounddevice()
        self._indice = resolver_dispositivo(self._sd, driver, dispositivo)
        self._buffer = buffer
        self._canal_entrada = canal_entrada
        self._canal_salida = canal_salida
        self.info_buffer = InfoBuffer()  # se completa con la primera reproducción

    @property
    def nombre_dispositivo(self) -> str:
        return self._sd.query_devices(self._indice, "output")["name"]

    def _leer_info_del_stream(self) -> InfoBuffer:
        """Lo que el stream abierto informa: con ASIO el driver puede imponer su buffer."""
        stream = self._sd.get_stream()
        entrada, salida = stream.latency
        return InfoBuffer(
            buffer_efectivo=stream.blocksize or None,
            latencia_reportada_ms=(entrada + salida) * 1000.0,
        )

    def reproducir_y_grabar(self, senal: np.ndarray, frecuencia: int) -> np.ndarray:
        grabado = self._sd.playrec(
            senal.astype(np.float32).reshape(-1, 1),
            samplerate=frecuencia,
            input_mapping=[self._canal_entrada],
            output_mapping=[self._canal_salida],
            device=self._indice,
            blocksize=self._buffer,
            latency="low",
            dtype="float32",
        )
        # antes de wait(): el stream todavía está abierto
        self.info_buffer = self._leer_info_del_stream()
        self._sd.wait()
        return grabado[:, 0].astype(np.float64)

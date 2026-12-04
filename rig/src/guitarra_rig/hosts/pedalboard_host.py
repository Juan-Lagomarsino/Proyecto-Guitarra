"""Host A del Rig: sounddevice (ASIO) + pedalboard.

Camino del audio: guitarra -> ASIO -> cadena VST3 del preset -> auriculares. En vivo no corre
nada más. Los cambios (preset, bypass) se preparan fuera del callback y se publican con un solo
intercambio de referencia (`self._tablero`), así el stream nunca se corta.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from guitarra_rig.config import RigSettings
from guitarra_rig.errores import (
    ErrorDeHost,
    ErrorDePreset,
    HostNoIniciado,
    PresetInvalido,
)
from guitarra_rig.hosts.contrato import ConfigAudio, EstadoHost
from guitarra_rig.hosts.pedalboard_audio import (
    FabricaDeStream,
    StreamAudio,
    abrir_stream_sounddevice,
)
from guitarra_rig.hosts.pedalboard_cadena import (
    CadenaAdaptada,
    CargadorDePlugin,
    Etapa,
    FabricaDeTablero,
    Instancia,
    PoolDePlugins,
    Tablero,
    instancias_que_suenan,
    preparar_etapas,
    reiniciar_instancia,
)
from guitarra_rig.hosts.pedalboard_nam import conmutar_ir_integrada
from guitarra_rig.hosts.pedalboard_plugins import CATALOGO_VST3, carpetas_de_busqueda
from guitarra_rig.presets.cargar import resolver_ir, resolver_modelo
from guitarra_rig.presets.esquema import Preset, TipoBloque

log = logging.getLogger(__name__)


def cargar_plugin_pedalboard(ruta: Path) -> Any:
    import pedalboard

    return pedalboard.load_plugin(str(ruta))


@dataclass
class ContadorDeCortes:
    """Lo escribe solo el callback; el resto lo lee. Contar enteros no necesita lock."""

    entrada: int = 0  # input_overflow
    salida: int = 0  # output_underflow
    tardios: int = 0  # callbacks que tardaron más que su período

    @property
    def total(self) -> int:
        return self.entrada + self.salida + self.tardios


class PedalboardHost:
    def __init__(
        self,
        settings: RigSettings | None = None,
        fabrica_stream: FabricaDeStream = abrir_stream_sounddevice,
        cargador: CargadorDePlugin = cargar_plugin_pedalboard,
        fabrica_tablero: FabricaDeTablero = CadenaAdaptada,
        reloj: Callable[[], float] = time.perf_counter,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings or RigSettings()
        self._fabrica_stream = fabrica_stream
        self._fabrica_tablero = fabrica_tablero
        self._pool = PoolDePlugins(cargador, carpetas_de_busqueda(self._settings))
        self._reloj = reloj
        self._dormir = dormir
        self._ultima_retirada: float | None = None  # cuándo salió algo del tablero
        self._lock = threading.Lock()  # solo entre llamadas de control, nunca en el callback
        self._stream: StreamAudio | None = None
        self._config: ConfigAudio | None = None
        self._tablero: Tablero | None = None  # la única referencia que lee el callback
        self._activas: list[Instancia] = []  # las instancias que procesa ese tablero
        self._cortes = ContadorDeCortes()
        self._ultimo_error: str | None = None
        self._limpiar_preset()
        self.ultimo_cambio_ms: float | None = None  # lo que tardó el último cambio, en ms

    # --- ciclo de vida ---

    def iniciar(self, config: ConfigAudio) -> None:
        with self._lock:
            if self._stream is not None:
                raise ErrorDeHost("El host ya está iniciado.")
            self._preparar_buffers(config)
            self._pool.precargar(CATALOGO_VST3)  # cargar un VST3 tarda hasta ~400 ms
            self._cortes = ContadorDeCortes()
            self._ultimo_error = None
            stream = self._fabrica_stream(config, self._callback)
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            self._stream, self._config = stream, config

    def detener(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
            if stream is None:
                return
            self._tablero = None
            self._activas = []
            stream.stop()
            stream.close()
            self._config = None
            self._cortes = ContadorDeCortes()
            self._ultimo_error = None
            self._limpiar_preset()

    # --- preset y bypass ---

    def cargar_preset(self, preset: Preset) -> None:
        preset = preset.con_limitador_seguro()  # el techo no depende del preset
        with self._lock:
            config = self._exigir_corriendo()
            inicio = self._reloj()
            self._esperar_a_que_el_callback_suelte()
            etapas = self._preparar(preset)
            inactivos = frozenset(b.tipo for b in preset.bloques if not b.activo)
            activas = instancias_que_suenan(etapas, inactivos, False)
            tablero = self._fabrica_tablero(activas, config.buffer)
            self._preset, self._etapas = preset, etapas
            self._en_bypass, self._bypass_total = inactivos, False
            self._registrar_retiradas(activas)
            self._activas = activas
            self._tablero = tablero  # intercambio atómico: el callback pasa a la cadena nueva
            self.ultimo_cambio_ms = (self._reloj() - inicio) * 1000
            log.info("Preset %s cargado en %.0f ms", preset.id, self.ultimo_cambio_ms)
            self._avisar_si_es_lento()

    def bypass_total(self, en_bypass: bool) -> None:
        with self._lock:
            self._exigir_corriendo()
            self._bypass_total = en_bypass
            self._republicar()

    def bypass_bloque(self, tipo: TipoBloque, en_bypass: bool) -> None:
        with self._lock:
            etapa = self._etapa_de(tipo)  # sin preset (o detenido) lanza PresetInvalido
            if etapa.compartida:
                conmutar_ir_integrada(etapa.instancia.plugin, not en_bypass)
            bloques = set(self._en_bypass)
            bloques.add(tipo) if en_bypass else bloques.discard(tipo)
            self._en_bypass = frozenset(bloques)
            self._republicar()

    def estado(self) -> EstadoHost:
        return EstadoHost(
            corriendo=self._stream is not None,
            preset_activo=self._preset.id if self._preset else None,
            bypass_total=self._bypass_total,
            bloques_en_bypass=self._en_bypass,
            latencia_reportada_ms=self._latencia_ms(),
            cortes=self._cortes.total,
            ultimo_error=self._ultimo_error,
        )

    @property
    def cortes(self) -> ContadorDeCortes:
        return self._cortes

    # --- internos de control ---

    def _limpiar_preset(self) -> None:
        self._preset: Preset | None = None
        self._etapas: list[Etapa] = []
        self._en_bypass: frozenset[TipoBloque] = frozenset()
        self._bypass_total = False

    def _exigir_corriendo(self) -> ConfigAudio:
        if self._stream is None or self._config is None:
            raise HostNoIniciado("El host no está corriendo: llamá a iniciar primero.")
        return self._config

    def _preparar(self, preset: Preset) -> list[Etapa]:
        try:
            modelo = resolver_modelo(preset, self._settings.models_dir)
            ir = resolver_ir(preset, self._settings.base_dir / "ir")
        except ErrorDePreset as error:
            raise PresetInvalido(str(error)) from error
        vivas = [etapa.instancia for etapa in self._etapas]
        return preparar_etapas(preset, self._pool, vivas, modelo, ir)

    def _etapa_de(self, tipo: TipoBloque) -> Etapa:
        if tipo is TipoBloque.LIMITADOR:
            raise PresetInvalido("El limitador nunca se bypasea: protege los auriculares.")
        for etapa in self._etapas:
            if etapa.tipo is tipo:
                return etapa
        raise PresetInvalido(f"El preset activo no tiene un bloque {tipo.value}.")

    def _republicar(self) -> None:
        """Publica la cadena con el bypass actual. Los plugins que vuelven a sonar se resetean
        antes (no están en el tablero que lee el callback: no hay carrera) para que delay y
        reverb no suelten la cola vieja."""
        config = self._exigir_corriendo()
        activas = instancias_que_suenan(self._etapas, self._en_bypass, self._bypass_total)
        self._esperar_a_que_el_callback_suelte()
        for instancia in activas:
            if not any(instancia is previa for previa in self._activas):
                reiniciar_instancia(instancia)
        self._registrar_retiradas(activas)
        self._activas = activas
        self._tablero = self._fabrica_tablero(activas, config.buffer)

    def _latencia_ms(self) -> float | None:
        if self._stream is None:
            return None
        latencia = self._stream.latency
        segundos = sum(latencia) if isinstance(latencia, tuple | list) else latencia
        return float(segundos) * 1000

    def _registrar_retiradas(self, nuevas: list[Instancia]) -> None:
        if any(not any(a is n for n in nuevas) for a in self._activas):
            self._ultima_retirada = self._reloj()

    def _esperar_a_que_el_callback_suelte(self) -> None:
        """Un callback que ya leyó el tablero viejo puede seguir usando sus plugins hasta un
        período después. Antes de reusar (reset, parámetros) una instancia recién retirada se
        espera 2 períodos. Corre en el hilo de control, nunca en el callback."""
        if self._ultima_retirada is None or self._config is None:
            return
        periodo = self._config.buffer / self._config.frecuencia
        falta = self._ultima_retirada + 2 * periodo - self._reloj()
        if falta > 0:
            self._dormir(falta)

    @property
    def latencia_plugins_ms(self) -> float:
        """Latencia que declaran los plugins que están sonando (lookahead del limitador, etc.)."""
        if self._config is None:
            return 0.0
        muestras = sum(int(i.plugin.reported_latency_samples) for i in self._activas)
        return muestras / self._config.frecuencia * 1000

    def _avisar_si_es_lento(self) -> None:
        if self.ultimo_cambio_ms is not None and self.ultimo_cambio_ms >= 1000:
            log.warning("El cambio de preset tardó %.0f ms (pide < 1000)", self.ultimo_cambio_ms)

    # --- callback de audio (hilo de PortAudio: sin disco, sin logs, sin locks) ---

    def _preparar_buffers(self, config: ConfigAudio) -> None:
        self._frecuencia = config.frecuencia
        self._bloque = np.zeros((1, config.buffer), dtype=np.float32)

    def _callback(self, indata: Any, outdata: Any, frames: int, tiempo: Any, status: Any) -> None:
        inicio = self._reloj()
        if status.input_overflow:
            self._cortes.entrada += 1
        if status.output_underflow:
            self._cortes.salida += 1
        try:
            self._procesar(indata, outdata, frames)
        except Exception as error:  # el callback nunca puede lanzar: pararía el stream
            outdata.fill(0)
            self._ultimo_error = f"Error en el callback de audio: {error}"
        if self._reloj() - inicio > frames / self._frecuencia:
            self._cortes.tardios += 1

    def _procesar(self, indata: Any, outdata: Any, frames: int) -> None:
        tablero = self._tablero  # una sola lectura: el intercambio es atómico
        if tablero is None:
            outdata.fill(0)
            return
        maximo = self._bloque.shape[1]
        for inicio in range(0, frames, maximo):  # si PortAudio entrega más que el buffer, en trozos
            n = min(maximo, frames - inicio)
            bloque = self._bloque if n == maximo else self._bloque[:, :n]
            bloque[:] = indata[inicio : inicio + n, 0]  # guitarra mono; la cadena adapta
            procesado = tablero.process(bloque, self._frecuencia, reset=False)
            self._escribir_salida(outdata, inicio, n, procesado)

    @staticmethod
    def _escribir_salida(outdata: Any, inicio: int, n: int, procesado: Any) -> None:
        """Copia el resultado a los canales de salida. Si un plugin devolvió menos muestras (recorte
        de latencia de pedalboard), el hueco es silencio al principio del trozo."""
        validas = min(procesado.shape[1], n)
        hueco = n - validas
        for canal in range(outdata.shape[1]):
            if hueco:
                outdata[inicio : inicio + hueco, canal] = 0.0
            outdata[inicio + hueco : inicio + n, canal] = procesado[
                canal % procesado.shape[0], procesado.shape[1] - validas :
            ]

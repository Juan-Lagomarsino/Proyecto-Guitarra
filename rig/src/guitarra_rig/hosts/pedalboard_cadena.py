"""Armado de la cadena de un preset con plugins de pedalboard. Nada de esto corre en el callback."""

from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from guitarra_rig.errores import PresetInvalido
from guitarra_rig.hosts.pedalboard_nam import (
    configurar_nam,
    fijar_ir_integrada,
    verificar_archivos_nam,
)
from guitarra_rig.hosts.pedalboard_plugins import resolver_plugin
from guitarra_rig.presets.esquema import PLUGIN_NAM, Preset, TipoBloque

CargadorDePlugin = Callable[[Path], Any]


class Tablero(Protocol):
    """Lo que el callback necesita de pedalboard.Pedalboard."""

    def process(self, entrada: Any, frecuencia: float, reset: bool = ...) -> Any: ...


FRECUENCIA_DE_SONDEO = 48_000


@dataclass
class Instancia:
    plugin: Any
    canales: int  # 1 o 2: cada VST3 gratuito acepta un solo formato (ZamGate mono, TAL estéreo)
    # valor de fábrica de cada parámetro que algún preset tocó, para restaurarlo al reusar
    originales: dict[str, Any] = field(default_factory=dict)


# (instancias que suenan, tamaño máximo de bloque en muestras) -> tablero
FabricaDeTablero = Callable[[list[Instancia], int], Tablero]


def sondear_canales(plugin: Any) -> int:
    """Cuántos canales procesa el plugin (prueba un bloque de silencio, mono primero)."""
    for canales in (1, 2):
        silencio = np.zeros((canales, 64), dtype=np.float32)
        try:
            plugin.process(silencio, FRECUENCIA_DE_SONDEO, reset=True)
            return canales
        except ValueError:
            continue
    raise PresetInvalido("El plugin no procesa audio mono ni estéreo.")


BLOQUE_DE_CALENTAMIENTO = 64
MAX_BLOQUES_DE_CALENTAMIENTO = 256


def reiniciar_instancia(instancia: "Instancia") -> None:
    """Resetea el plugin (sin cola vieja) y lo deja listo para el audio en vivo.

    Después de `reset()` pedalboard recorta las primeras muestras de salida (compensa la latencia
    del plugin: ZaMaximX2 devuelve bloques de 0, 0, 0, 32 muestras y recién después de 128).
    Se consumen con silencio acá, sobre una instancia que no está sonando, para que el callback
    reciba siempre bloques completos."""
    instancia.plugin.reset()
    silencio = np.zeros((instancia.canales, BLOQUE_DE_CALENTAMIENTO), dtype=np.float32)
    for _ in range(MAX_BLOQUES_DE_CALENTAMIENTO):
        salida = instancia.plugin.process(silencio, FRECUENCIA_DE_SONDEO, reset=False)
        if salida.shape[1] == BLOQUE_DE_CALENTAMIENTO:
            return


class CadenaAdaptada:
    """Procesa los plugins en orden adaptando mono <-> estéreo entre uno y otro.

    pedalboard.Pedalboard no adapta canales: falla si un plugin mono recibe estéreo.
    Los buffers de conversión se reservan al armar la cadena (el callback no reserva); lo único
    que reserva memoria en el camino es el array de salida que devuelve cada plugin.
    """

    def __init__(
        self, instancias: list[Instancia], max_frames: int, canales_entrada: int = 1
    ) -> None:
        self._etapas: list[tuple[Any, int, np.ndarray | None]] = []
        previos = canales_entrada
        for instancia in instancias:
            conversion = None
            if previos != instancia.canales:
                conversion = np.zeros((instancia.canales, max_frames), dtype=np.float32)
            self._etapas.append((instancia.plugin, instancia.canales, conversion))
            previos = instancia.canales

    def process(self, entrada: Any, frecuencia: float, reset: bool = False) -> Any:
        senal = entrada
        for plugin, canales, conversion in self._etapas:
            if conversion is not None:
                senal = _convertir(senal, canales, conversion)
            senal = plugin.process(senal, frecuencia, reset=reset)
        return senal


def _convertir(senal: Any, canales: int, destino: np.ndarray) -> Any:
    """Mono -> estéreo (copia) o estéreo -> mono (promedio) dentro del buffer prealocado."""
    frames = senal.shape[1]
    if frames > destino.shape[1]:
        raise ValueError(f"Bloque de {frames} muestras: el máximo es {destino.shape[1]}.")
    salida = destino[:, :frames]
    if canales == 1:
        # np.mean reserva un temporal por llamada; reduce + multiply escriben directo en `salida`
        np.add.reduce(senal, axis=0, keepdims=True, out=salida)
        np.multiply(salida, 1.0 / senal.shape[0], out=salida)
    else:
        np.copyto(salida, senal)
    return salida


@dataclass(frozen=True)
class Etapa:
    tipo: TipoBloque
    plugin_id: str
    instancia: Instancia
    compartida: bool = False  # el bloque ir de NAM usa el mismo plugin que el amp


class PoolDePlugins:
    """Hasta dos instancias por plugin: una suena en la cadena publicada y la otra es la
    reserva, donde se arma el preset siguiente. Así nunca se toca un plugin que está sonando.
    Cargar un VST3 tarda hasta ~400 ms, por eso se precargan en `iniciar`."""

    COPIAS = 2

    def __init__(self, cargador: CargadorDePlugin, carpetas: Iterable[Path]) -> None:
        self._cargador = cargador
        self._carpetas = list(carpetas)
        self._instancias: dict[str, list[Instancia]] = {}

    def reservar(self, plugin_id: str, vivas: Collection[Instancia]) -> Instancia:
        """Instancia de ese plugin que NO está entre las vivas (la carga si hace falta)."""
        copias = self._instancias.setdefault(plugin_id, [])
        for copia in copias:
            if not any(copia is viva for viva in vivas):
                return copia
        nueva = self._cargar(plugin_id)
        copias.append(nueva)
        return nueva

    def _cargar(self, plugin_id: str) -> Instancia:
        ruta = resolver_plugin(plugin_id, self._carpetas)
        plugin = self._cargador(ruta)
        _ = plugin.parameters  # la primera lectura arma la lista y tarda hasta ~350 ms
        return Instancia(plugin, sondear_canales(plugin))

    def precargar(self, plugin_ids: Iterable[str]) -> None:
        """Carga por adelantado las dos copias de lo que se pueda. Lo que falta o no carga se
        saltea: el error aparece cuando un preset lo pida."""
        for plugin_id in plugin_ids:
            copias = self._instancias.setdefault(plugin_id, [])
            try:
                while len(copias) < self.COPIAS:
                    copias.append(self._cargar(plugin_id))
            except Exception:  # noqa: BLE001 - el plugin es de terceros
                continue


def preparar_etapas(
    preset: Preset,
    pool: PoolDePlugins,
    vivas: Collection[Instancia],
    modelo: Path | None,
    ir: Path | None,
) -> list[Etapa]:
    """Etapas en el orden del preset, armadas SOLO sobre instancias que no están vivas.

    Primero carga y valida todo sin escribir nada; recién después configura las instancias de
    reserva. Si algo falla, la cadena publicada no se tocó."""
    etapas = _cargar_etapas(preset, pool, vivas)
    _validar_parametros(preset, etapas)
    if any(e.plugin_id == PLUGIN_NAM for e in etapas):
        verificar_archivos_nam(modelo, ir)
    _aplicar(preset, etapas, modelo, ir)
    return etapas


def _cargar_etapas(
    preset: Preset, pool: PoolDePlugins, vivas: Collection[Instancia]
) -> list[Etapa]:
    etapas: list[Etapa] = []
    elegidas: dict[str, Instancia] = {}
    for bloque in preset.bloques:
        compartida = bloque.plugin in elegidas
        if compartida and bloque.plugin != PLUGIN_NAM:
            raise PresetInvalido(f"El plugin {bloque.plugin!r} aparece en dos bloques.")
        if not compartida:
            elegidas[bloque.plugin] = pool.reservar(bloque.plugin, vivas)
        etapas.append(Etapa(bloque.tipo, bloque.plugin, elegidas[bloque.plugin], compartida))
    return etapas


def _validar_parametros(preset: Preset, etapas: list[Etapa]) -> None:
    for bloque, etapa in zip(preset.bloques, etapas, strict=True):
        disponibles = etapa.instancia.plugin.parameters
        for nombre in bloque.parametros:
            if nombre not in disponibles:
                raise PresetInvalido(
                    f"El plugin {bloque.plugin!r} no tiene el parámetro {nombre!r}. "
                    f"Los que tiene: {', '.join(sorted(disponibles))}. "
                    "Listalos con: python -m guitarra_rig parametros <plugin-id>."
                )


def _aplicar(preset: Preset, etapas: list[Etapa], modelo: Path | None, ir: Path | None) -> None:
    for etapa in etapas:
        if not etapa.compartida:
            _restaurar_originales(etapa.instancia)
            reiniciar_instancia(etapa.instancia)  # sin la cola de lo que sonó antes
    for bloque, etapa in zip(preset.bloques, etapas, strict=True):
        for nombre, valor in bloque.parametros.items():
            _fijar(etapa.instancia, bloque.plugin, nombre, valor)
    nam = next((e for e in etapas if e.plugin_id == PLUGIN_NAM), None)
    if nam is not None:
        configurar_nam(nam.instancia.plugin, modelo, ir)
        fijar_ir_integrada(nam.instancia.plugin, _ir_inicial(preset))


def _ir_inicial(preset: Preset) -> bool:
    """El cargador de IR de NAM arranca encendido si hay un bloque ir activo (o, sin bloque ir,
    si el preset trae ir_caja)."""
    bloque = next(
        (b for b in preset.bloques if b.tipo is TipoBloque.IR and b.plugin == PLUGIN_NAM), None
    )
    return bloque.activo if bloque is not None else preset.ir_caja is not None


def _restaurar_originales(instancia: Instancia) -> None:
    for nombre, valor in instancia.originales.items():
        setattr(instancia.plugin, nombre, valor)


def _fijar(instancia: Instancia, plugin_id: str, nombre: str, valor: Any) -> None:
    instancia.originales.setdefault(nombre, getattr(instancia.plugin, nombre))
    try:
        setattr(instancia.plugin, nombre, valor)
    except (ValueError, TypeError) as error:
        raise PresetInvalido(
            f"Valor inválido para {nombre!r} del plugin {plugin_id!r}: {error}"
        ) from error


def instancias_que_suenan(
    etapas: list[Etapa], en_bypass: Collection[TipoBloque], bypass_total: bool
) -> list[Instancia]:
    """Las instancias que procesan audio. El limitador siempre suena; las etapas compartidas no
    suman plugin (ya lo aporta el amp)."""
    return [
        e.instancia for e in etapas if not e.compartida and _suena(e.tipo, en_bypass, bypass_total)
    ]


def _suena(tipo: TipoBloque, en_bypass: Collection[TipoBloque], bypass_total: bool) -> bool:
    return tipo is TipoBloque.LIMITADOR or not (bypass_total or tipo in en_bypass)

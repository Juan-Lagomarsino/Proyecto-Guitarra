"""Dobles de prueba del host de pedalboard: plugins, tablero, stream y carpeta de VST3 falsos."""

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

from guitarra_rig.hosts.pedalboard_plugins import CATALOGO_VST3


class ParametroFalso:
    def __init__(self, nombre: str, minimo: float, maximo: float) -> None:
        self.python_name = nombre
        self.name = nombre.replace("_", " ").title()
        self.min_value = minimo
        self.max_value = maximo
        self.label = ""
        self.type = float


class PluginFalso:
    """Imita VST3Plugin: `parameters`, setattr por nombre, `process` y `raw_state`."""

    def __init__(
        self,
        ruta: Path,
        registro: list[str],
        parametros: dict[str, tuple[float, float, float]] | None = None,
        canales: int = 1,
    ) -> None:
        object.__setattr__(self, "canales", canales)
        object.__setattr__(self, "ruta", ruta)
        object.__setattr__(self, "nombre", ruta.name)
        object.__setattr__(self, "registro", registro)
        object.__setattr__(self, "ganancia", 1.0)
        object.__setattr__(self, "raw_state", b"")
        datos = parametros or {"gain": (0.0, 10.0, 1.0)}
        object.__setattr__(
            self, "parameters", {k: ParametroFalso(k, v[0], v[1]) for k, v in datos.items()}
        )
        object.__setattr__(self, "valores", {k: v[2] for k, v in datos.items()})
        object.__setattr__(self, "reported_latency_samples", 0)
        object.__setattr__(self, "auditor", None)  # (plugin, que) en cada escritura
        object.__setattr__(self, "resets", 0)

    def __getattr__(self, nombre: str) -> Any:
        valores = object.__getattribute__(self, "valores")
        if nombre in valores:
            return valores[nombre]
        raise AttributeError(nombre)

    def __setattr__(self, nombre: str, valor: Any) -> None:
        if self.auditor and (nombre in self.valores or nombre == "raw_state"):
            self.auditor(self, nombre)
        if nombre in self.valores:
            parametro = self.parameters[nombre]
            if isinstance(valor, float) and not parametro.min_value <= valor <= parametro.max_value:
                raise ValueError(f"{nombre} fuera de rango")
            self.valores[nombre] = valor
            if nombre == "gain":
                object.__setattr__(self, "ganancia", float(valor))
            return
        object.__setattr__(self, nombre, valor)

    def reset(self) -> None:
        if self.auditor:
            self.auditor(self, "reset")
        object.__setattr__(self, "resets", self.resets + 1)

    def process(self, bloque: np.ndarray, frecuencia: int, reset: bool = False) -> np.ndarray:
        if bloque.shape[0] != self.canales:
            raise ValueError(f"{self.nombre} procesa {self.canales} canal(es)")
        self.registro.append(self.nombre)
        return bloque * self.ganancia


class TableroFalso:
    def __init__(self, instancias: list[Any], max_frames: int = 0) -> None:
        self.plugins: list[PluginFalso] = [i.plugin for i in instancias]

    def process(self, bloque: np.ndarray, frecuencia: int, reset: bool = False) -> np.ndarray:
        for plugin in self.plugins:
            bloque = plugin.process(bloque, frecuencia, reset)
        return bloque

    @property
    def nombres(self) -> list[str]:
        return [p.nombre for p in self.plugins]


class EntornoFalso:
    """Reúne el cargador de plugins, la fábrica de stream y la carpeta de VST3 en un tmp."""

    def __init__(self, tmp_path: Path) -> None:
        self.carpeta_vst3 = tmp_path / "vst3"
        self.registro: list[str] = []
        self.cargados: list[PluginFalso] = []
        # Los limitadores traen los parámetros reales, porque el Rig siempre les impone el techo.
        self.parametros_por_plugin: dict[str, dict[str, tuple[float, float, float]]] = {
            "LoudMax.vst3": {
                "thresh_db": (-30.0, 0.0, 0.0),
                "output_db": (-30.0, 0.0, 0.0),
                "bypass": (0.0, 1.0, False),
                "fader_link": (0.0, 1.0, False),
                "isp_detection": (0.0, 1.0, False),
            },
            "ZaMaximX2.vst3": {"threshold_db": (-30.0, 0.0, 0.0)},
        }
        self.estados_iniciales: dict[str, bytes] = {}
        self.canales_por_plugin: dict[str, int] = {}
        self.auditor: Callable[[PluginFalso, str], None] | None = None
        self.stream: StreamFalso | None = None
        self.streams_creados = 0
        self.error_de_stream: Exception | None = None
        self.error_al_arrancar: Exception | None = None
        for archivo in CATALOGO_VST3.values():
            self.instalar(archivo)

    def instalar(self, archivo: str) -> None:
        binario = self.carpeta_vst3 / archivo / "Contents" / "x86_64-win" / archivo
        binario.parent.mkdir(parents=True, exist_ok=True)
        binario.write_bytes(b"")

    def desinstalar(self, archivo: str) -> None:
        (self.carpeta_vst3 / archivo / "Contents" / "x86_64-win" / archivo).unlink()

    def cargador(self, ruta: Path) -> PluginFalso:
        plugin = PluginFalso(
            ruta,
            self.registro,
            self.parametros_por_plugin.get(ruta.name),
            self.canales_por_plugin.get(ruta.name, 1),
        )
        plugin.raw_state = self.estados_iniciales.get(ruta.name, b"")
        plugin.auditor = lambda p, que: self.auditor(p, que) if self.auditor else None
        self.cargados.append(plugin)
        return plugin

    def fabrica_stream(self, config: Any, callback: Callable[..., None]) -> "StreamFalso":
        if self.error_de_stream:
            raise self.error_de_stream
        self.streams_creados += 1
        self.stream = StreamFalso(config, callback)
        self.stream.error_al_arrancar = self.error_al_arrancar
        return self.stream


class StreamFalso:
    def __init__(self, config: Any, callback: Callable[..., None]) -> None:
        self.config = config
        self.callback = callback
        self.iniciado = False
        self.cerrado = False
        self.latency = (0.004, 0.006)
        self.error_al_arrancar: Exception | None = None

    def start(self) -> None:
        if self.error_al_arrancar:
            raise self.error_al_arrancar
        self.iniciado = True

    def stop(self) -> None:
        self.iniciado = False

    def close(self) -> None:
        self.cerrado = True

    def tocar(
        self,
        muestras: np.ndarray,
        salida_canales: int = 2,
        input_overflow: bool = False,
        output_underflow: bool = False,
    ) -> np.ndarray:
        """Simula un callback con un bloque mono (n, 1) y devuelve outdata (n, canales)."""
        salida = np.zeros((muestras.shape[0], salida_canales), dtype=np.float32)
        estado = SimpleNamespace(input_overflow=input_overflow, output_underflow=output_underflow)
        self.callback(muestras, salida, muestras.shape[0], None, estado)
        return salida

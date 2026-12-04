import tracemalloc
from pathlib import Path

import numpy as np
import pytest
from dobles_pedalboard import PluginFalso

from guitarra_rig.errores import PresetInvalido
from guitarra_rig.hosts.pedalboard_cadena import (
    CadenaAdaptada,
    Instancia,
    reiniciar_instancia,
    sondear_canales,
)


def plugin(nombre: str, canales: int, registro: list[str], ganancia: float = 1.0) -> Instancia:
    falso = PluginFalso(Path(nombre), registro, canales=canales)
    falso.gain = ganancia
    return Instancia(falso, canales)


def test_sondear_canales_detecta_mono_y_estereo():
    registro: list[str] = []
    assert sondear_canales(PluginFalso(Path("m"), registro, canales=1)) == 1
    assert sondear_canales(PluginFalso(Path("e"), registro, canales=2)) == 2


def test_sondear_canales_sin_formato_valido():
    class Roto:
        def process(self, *args, **kwargs):
            raise ValueError("no")

    with pytest.raises(PresetInvalido):
        sondear_canales(Roto())


def test_cadena_pasa_de_mono_a_estereo_y_vuelta():
    registro: list[str] = []
    cadena = CadenaAdaptada(
        [
            plugin("gate", 1, registro),
            plugin("chorus", 2, registro, ganancia=2.0),
            plugin("delay", 1, registro),
            plugin("limitador", 2, registro),
        ],
        max_frames=64,
    )
    salida = cadena.process(np.full((1, 32), 0.25, dtype=np.float32), 48000, reset=False)
    assert registro == ["gate", "chorus", "delay", "limitador"]
    assert salida.shape == (2, 32)
    assert np.allclose(salida, 0.5)


def test_cadena_vacia_deja_pasar():
    entrada = np.ones((1, 8), dtype=np.float32)
    assert CadenaAdaptada([], 8).process(entrada, 48000) is entrada


class Identidad(PluginFalso):
    """Devuelve su misma entrada: no reserva nada, así se mide solo la cadena."""

    def process(self, bloque, frecuencia, reset=False):
        if bloque.shape[0] != self.canales:
            raise ValueError("canales")
        return bloque


def test_la_conversion_mono_estereo_no_reserva_memoria_en_el_bucle():
    registro: list[str] = []

    def ident(nombre, canales):
        return Instancia(Identidad(Path(nombre), registro, canales=canales), canales)

    instancias = [ident("g", 1), ident("c", 2), ident("d", 1), ident("l", 2)]
    cadena = CadenaAdaptada(instancias, max_frames=4096)  # un buffer de conversión = 32 KB
    entrada = np.full((1, 4096), 0.25, dtype=np.float32)
    cadena.process(entrada, 48000)  # calentamiento
    tracemalloc.start()
    base, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    for _ in range(200):
        salida = cadena.process(entrada, 48000)
    _, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert pico - base < 4096, f"el bucle reservó {pico - base} bytes"
    assert salida.shape == (2, 4096) and np.allclose(salida, 0.25)


def test_bloque_mayor_al_maximo_falla_claro():
    registro: list[str] = []
    cadena = CadenaAdaptada([plugin("c", 2, registro)], max_frames=16)
    with pytest.raises(ValueError, match="máximo"):
        cadena.process(np.zeros((1, 32), dtype=np.float32), 48000)


class PluginConRecorte(PluginFalso):
    """Como pedalboard tras reset(): descarta las primeras `latencia` muestras de salida."""

    latencia = 480

    def reset(self):
        super().reset()
        object.__setattr__(self, "pendientes", self.latencia)

    def process(self, bloque, frecuencia, reset=False):
        salida = super().process(bloque, frecuencia, reset)
        recorte = min(getattr(self, "pendientes", 0), salida.shape[1])
        object.__setattr__(self, "pendientes", getattr(self, "pendientes", 0) - recorte)
        return salida[:, recorte:]


def test_reiniciar_instancia_consume_el_recorte_de_latencia():
    falso = PluginConRecorte(Path("lim"), [], canales=2)
    instancia = Instancia(falso, 2)
    reiniciar_instancia(instancia)
    salida = falso.process(np.zeros((2, 128), dtype=np.float32), 48000)
    assert salida.shape == (2, 128)

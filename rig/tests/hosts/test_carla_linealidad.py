from collections.abc import Callable

import pytest

from guitarra_rig.hosts.carla_parametros import (
    es_interno_de_dpf,
    es_lineal,
)


class _Parametro:
    def __init__(self, tipo, minimo=0.0, maximo=1.0) -> None:
        self.type = tipo
        self.min_value = minimo
        self.max_value = maximo
        self.raw_value = 0.0


class PluginFalso:
    """Plugin con un parámetro cuyo normalizado sale de `curva(fraccion_del_rango)`."""

    def __init__(self, curva: Callable[[float], float], tipo=float) -> None:
        object.__setattr__(self, "parameters", {"p": _Parametro(tipo, -60.0, 0.0)})
        object.__setattr__(self, "_curva", curva)

    def __setattr__(self, nombre, valor):
        parametro = self.parameters[nombre]
        fraccion = (valor - parametro.min_value) / (parametro.max_value - parametro.min_value)
        parametro.raw_value = self._curva(fraccion)


def test_un_parametro_lineal_pasa():
    assert es_lineal(PluginFalso(lambda x: x), "p") is True


def test_una_curva_logaritmica_no_pasa():
    assert es_lineal(PluginFalso(lambda x: x**3), "p") is False


def test_una_curva_que_coincide_solo_en_el_37_por_ciento_no_pasa():
    def solo_bien_en_37(x: float) -> float:
        return x if abs(x - 0.37) < 1e-9 else 0.0

    assert es_lineal(PluginFalso(solo_bien_en_37), "p") is False


def test_una_curva_que_falla_solo_cerca_del_final_no_pasa():
    def falla_arriba(x: float) -> float:
        return x if x < 0.7 else x * 0.5

    assert es_lineal(PluginFalso(falla_arriba), "p") is False


def test_un_parametro_booleano_se_considera_lineal():
    assert es_lineal(PluginFalso(lambda x: x, tipo=bool), "p") is True


@pytest.mark.parametrize("clave", ["buffer_size_frames", "sample_rate_frames", "latency_frames"])
def test_los_parametros_internos_de_dpf_se_reconocen(clave):
    assert es_interno_de_dpf(clave) is True


@pytest.mark.parametrize("clave", ["threshold_db", "decay_s", "frames_per_beat"])
def test_los_parametros_de_sonido_no_son_internos(clave):
    assert es_interno_de_dpf(clave) is False

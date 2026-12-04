import pytest

from guitarra_rig.medicion.resumen import resumir


def test_resumen_mediana_peor_mejor():
    resumen = resumir([100, 120, 110, 300, 90], frecuencia=48_000)
    assert resumen.mediana_muestras == 110
    assert resumen.peor_muestras == 300
    assert resumen.mejor_muestras == 90
    assert resumen.repeticiones == 5


def test_resumen_en_ms():
    resumen = resumir([480, 960], frecuencia=48_000)
    assert resumen.mediana_ms == pytest.approx(15.0)
    assert resumen.peor_ms == pytest.approx(20.0)
    assert resumen.mejor_ms == pytest.approx(10.0)


def test_resumen_cantidad_par_usa_promedio_central():
    assert resumir([10, 20], 48_000).mediana_muestras == 15


def test_resumen_vacio_falla():
    with pytest.raises(ValueError):
        resumir([], 48_000)

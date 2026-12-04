import numpy as np
import pytest

from guitarra_rig.medicion.analisis import (
    Aviso,
    ImpulsoNoDetectado,
    RetardoFueraDeRango,
    estimar_retardo,
)
from guitarra_rig.medicion.senal import generar_senal_prueba

FS = 48_000


def _retardada(senal, muestras, ganancia=1.0):
    salida = np.zeros(len(senal))
    util = len(senal) - muestras
    salida[muestras:] = senal[:util] * ganancia
    return salida


def _longitud_chirp(senal):
    return len(np.trim_zeros(senal, "b"))


@pytest.mark.parametrize("retardo", [0, 1, 37, 256, 1000, 9000])
def test_retardo_conocido_exacto(retardo):
    senal = generar_senal_prueba(FS)
    medicion = estimar_retardo(senal, _retardada(senal, retardo))
    assert abs(medicion.retardo_muestras - retardo) <= 1


@pytest.mark.parametrize("retardo", [0, 480, 5000])
def test_retardo_con_ruido_blanco(retardo):
    senal = generar_senal_prueba(FS)
    rng = np.random.default_rng(7)
    grabado = _retardada(senal, retardo) + rng.normal(0, 0.05, len(senal))
    medicion = estimar_retardo(senal, grabado)
    assert abs(medicion.retardo_muestras - retardo) <= 1


def test_polaridad_invertida_tambien_se_detecta():
    senal = generar_senal_prueba(FS)
    medicion = estimar_retardo(senal, _retardada(senal, 300, ganancia=-1.0))
    assert medicion.retardo_muestras == 300


def test_silencio_digital_es_impulso_no_detectado():
    senal = generar_senal_prueba(FS)
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, np.zeros(len(senal)))


def test_solo_ruido_es_impulso_no_detectado():
    senal = generar_senal_prueba(FS)
    ruido = np.random.default_rng(3).normal(0, 0.05, len(senal))
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, ruido)


def test_recorte_avisa():
    senal = generar_senal_prueba(FS)
    grabado = np.clip(_retardada(senal, 100, ganancia=5.0), -1.0, 1.0)
    medicion = estimar_retardo(senal, grabado)
    assert Aviso.RECORTE in medicion.avisos
    assert abs(medicion.retardo_muestras - 100) <= 1


def test_nivel_bajo_avisa_pero_mide():
    senal = generar_senal_prueba(FS)
    medicion = estimar_retardo(senal, _retardada(senal, 100, ganancia=0.02))
    assert Aviso.NIVEL_BAJO in medicion.avisos
    assert abs(medicion.retardo_muestras - 100) <= 1


def test_senal_normal_sin_avisos():
    senal = generar_senal_prueba(FS)
    assert estimar_retardo(senal, _retardada(senal, 100)).avisos == ()


def test_senal_de_prueba_no_recorta_y_deja_silencio_al_final():
    senal = generar_senal_prueba(FS)
    assert np.max(np.abs(senal)) <= 0.5
    assert np.all(senal[-FS // 4 :] == 0)


def test_click_aislado_no_es_el_chirp():
    senal = generar_senal_prueba(FS)
    grabado = np.zeros(len(senal))
    grabado[5000] = 0.9
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, grabado)


def test_zumbido_de_50hz_con_armonicos_no_es_el_chirp():
    senal = generar_senal_prueba(FS)
    t = np.arange(len(senal)) / FS
    zumbido = sum(0.3 * np.sin(2 * np.pi * 50 * k * t) for k in range(1, 21))
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, np.clip(zumbido, -1, 1))


def test_zumbido_con_pico_al_final_es_impulso_no_detectado_y_no_fuera_de_rango():
    senal = generar_senal_prueba(FS)
    t = np.arange(len(senal)) / FS
    zumbido = sum(0.3 * np.sin(2 * np.pi * 20 * k * t + 0.5 * k) for k in range(1, 20))
    # con estos parámetros el pico (pico/mediana ~160) cae pasado el último retardo válido
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, np.clip(zumbido, -1, 1))


@pytest.mark.parametrize("semilla", range(10))
def test_ruido_blanco_con_varias_semillas_no_se_detecta(semilla):
    senal = generar_senal_prueba(FS)
    ruido = np.random.default_rng(semilla).normal(0, 0.1, len(senal))
    with pytest.raises(ImpulsoNoDetectado):
        estimar_retardo(senal, ruido)


def test_chirp_con_ruido_moderado_se_detecta():
    senal = generar_senal_prueba(FS)
    ruido = np.random.default_rng(5).normal(0, 0.2, len(senal))
    medicion = estimar_retardo(senal, _retardada(senal, 700) + ruido)
    assert abs(medicion.retardo_muestras - 700) <= 1


def test_chirp_filtrado_por_fir_se_detecta():
    senal = generar_senal_prueba(FS)
    fir = np.hanning(9) / np.hanning(9).sum()  # simétrico: retardo de grupo 4
    grabado = np.convolve(_retardada(senal, 700), fir)[: len(senal)]
    medicion = estimar_retardo(senal, grabado)
    assert abs(medicion.retardo_muestras - 704) <= 1


def test_chirp_truncado_por_retardo_excesivo_da_error_claro():
    senal = generar_senal_prueba(FS)
    retardo = len(senal) - _longitud_chirp(senal) // 2
    with pytest.raises(RetardoFueraDeRango):
        estimar_retardo(senal, _retardada(senal, retardo))

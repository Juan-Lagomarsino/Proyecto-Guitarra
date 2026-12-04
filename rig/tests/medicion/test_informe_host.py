import csv
from datetime import UTC, datetime

from guitarra_rig.medicion.analisis import Aviso
from guitarra_rig.medicion.informe_host import (
    COLUMNAS_EXTRA,
    Metodo,
    ResultadoHost,
    publicar,
)
from guitarra_rig.medicion.salida import COLUMNAS_CSV, Configuracion

FECHA = datetime(2026, 12, 4, 15, 30, 0, tzinfo=UTC)
CONFIG = Configuracion(
    driver="ASIO4ALL v2", dispositivo="UM2", buffer=128, frecuencia=48_000, buffer_efectivo=128
)


def _resultado(metodo=Metodo.MEDIDO, avisos=frozenset(), cortes=None, reintentos=0, descartadas=0):
    return ResultadoHost(
        host="host-a",
        preset="directo",
        metodo=metodo,
        latencia_plugins_ms=10.0,
        config=CONFIG,
        retardos_muestras=[900, 905, 910],
        avisos=avisos,
        cortes=cortes,
        reintentos=reintentos,
        descartadas=descartadas,
    )


def _filas(destino):
    with destino.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_el_csv_agrega_host_preset_metodo_y_latencia_de_plugins(tmp_path):
    destino = tmp_path / "m.csv"
    publicar(_resultado(), destino, imprimir=lambda _: None, fecha=FECHA)
    filas = _filas(destino)
    assert COLUMNAS_EXTRA == ("host", "preset", "metodo", "latencia_plugins_ms", "cortes")
    assert list(filas[0]) == [*COLUMNAS_CSV, *COLUMNAS_EXTRA]
    assert [int(f["retardo_muestras"]) for f in filas] == [900, 905, 910]
    assert filas[0]["host"] == "host-a" and filas[0]["preset"] == "directo"
    assert filas[0]["metodo"] == "medido" and filas[0]["latencia_plugins_ms"] == "10.000"
    assert filas[0]["driver"] == "ASIO4ALL v2"


def test_el_csv_derivado_lo_marca(tmp_path):
    destino = tmp_path / "m.csv"
    publicar(_resultado(Metodo.DERIVADO), destino, imprimir=lambda _: None, fecha=FECHA)
    assert {f["metodo"] for f in _filas(destino)} == {"derivado_cota_inferior"}
    assert {f["cortes"] for f in _filas(destino)} == {""}  # no aplica: no hay stream


def test_la_tabla_dice_medido_o_derivado(tmp_path):
    medido, derivado = [], []
    publicar(_resultado(), tmp_path / "a.csv", imprimir=medido.append, fecha=FECHA)
    publicar(_resultado(Metodo.DERIVADO), tmp_path / "b.csv", imprimir=derivado.append, fecha=FECHA)
    texto_medido, texto_derivado = "\n".join(medido), "\n".join(derivado)
    assert "medido" in texto_medido and "DERIVADO" not in texto_medido
    assert "DERIVADO" in texto_derivado and "no medido" in texto_derivado
    assert "cota inferior" in texto_derivado
    assert "no incluye buffers ni retardos propios de Carla" in texto_derivado
    assert "no comparar contra un valor medido como si fuera igual" in texto_derivado
    assert "Mediana" in texto_medido and "host-a" in texto_medido and "directo" in texto_medido
    assert "10.0 ms" in texto_medido  # latencia declarada por los plugins


def test_la_tabla_avisa_recorte(tmp_path):
    salida = []
    publicar(
        _resultado(avisos=frozenset({Aviso.RECORTE})),
        tmp_path / "m.csv",
        imprimir=salida.append,
        fecha=FECHA,
    )
    assert any("recorta" in linea for linea in salida)


def test_la_ruta_por_defecto_lleva_el_host(tmp_path, monkeypatch):
    monkeypatch.setenv("GUITAR_RIG_MEDICIONES", str(tmp_path))
    destino = publicar(_resultado(), None, imprimir=lambda _: None, fecha=FECHA)
    assert destino.parent == tmp_path
    assert destino.name.startswith("latencia-host-a-ASIO4ALL v2-128-")
    assert destino.exists()


def test_el_csv_lleva_los_cortes_por_repeticion(tmp_path):
    destino = tmp_path / "m.csv"
    publicar(_resultado(cortes=[0, 0, 2]), destino, imprimir=lambda _: None, fecha=FECHA)
    assert [f["cortes"] for f in _filas(destino)] == ["0", "0", "2"]


def test_la_tabla_muestra_reintentos_y_cortes_que_quedan(tmp_path):
    salida = []
    publicar(
        _resultado(cortes=[0, 0, 2], reintentos=2, descartadas=1),
        tmp_path / "m.csv",
        imprimir=salida.append,
        fecha=FECHA,
    )
    texto = "\n".join(salida)
    assert "2 reintentos" in texto and "1 repetición" in texto
    assert "MEDICIÓN CON CORTES, NO VÁLIDA" in texto

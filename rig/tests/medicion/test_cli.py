import csv

import pytest
from guitarra_rig.medicion.cli import main
from guitarra_rig.medicion.puertos import InfoBuffer


def _args(salida, *extra):
    return [
        "--driver",
        "FlexASIO",
        "--buffer",
        "128",
        "--salida-csv",
        str(salida),
        *extra,
    ]


def test_cli_de_punta_a_punta(falso, tmp_path, capsys):
    destino = tmp_path / "m.csv"
    grabador = falso(retardo=[600, 610, 620], ruido=0.01)
    codigo = main(_args(destino, "--repeticiones", "6"), grabador=grabador)
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "Mediana" in salida and "Peor" in salida
    assert grabador.llamadas == 6
    with destino.open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    assert [int(f["retardo_muestras"]) for f in filas] == [600, 610, 620] * 2
    assert filas[0]["driver"] == "FlexASIO" and filas[0]["buffer"] == "128"


def test_cli_sin_impulso_falla_claro_y_no_escribe_csv(falso, tmp_path, capsys):
    destino = tmp_path / "m.csv"
    codigo = main(_args(destino), grabador=falso(ganancia=0.0))
    err = capsys.readouterr().err
    assert codigo != 0
    assert "loopback" in err
    assert not destino.exists()


def test_cli_buffer_invalido_se_rechaza(falso):
    with pytest.raises(SystemExit):
        main(["--buffer", "100"], grabador=falso())


def test_cli_avisa_recorte(falso, tmp_path, capsys):
    codigo = main(
        _args(tmp_path / "m.csv", "--repeticiones", "2"), grabador=falso(ganancia=5.0)
    )
    assert codigo == 0
    assert "recorte" in capsys.readouterr().out.lower()


def test_cli_csv_con_recorte_se_escribe(falso, tmp_path):
    destino = tmp_path / "m.csv"
    main(_args(destino, "--repeticiones", "2"), grabador=falso(ganancia=5.0))
    with destino.open(encoding="utf-8", newline="") as f:
        assert len(list(csv.DictReader(f))) == 2


class _GrabadorRoto:
    def reproducir_y_grabar(self, senal, frecuencia):
        raise RuntimeError("Error opening Stream")


class _GrabadorSinNombre:
    @property
    def nombre_dispositivo(self):
        raise RuntimeError("dispositivo desconectado")

    def reproducir_y_grabar(self, senal, frecuencia):
        return senal


def test_cli_error_de_dispositivo_sale_con_3(tmp_path, capsys):
    destino = tmp_path / "m.csv"
    assert main(_args(destino), grabador=_GrabadorRoto()) == 3
    assert "Error opening Stream" in capsys.readouterr().err
    assert not destino.exists()


def test_cli_resuelve_el_nombre_antes_de_medir(tmp_path, capsys):
    assert main(_args(tmp_path / "m.csv"), grabador=_GrabadorSinNombre()) == 3
    assert "desconectado" in capsys.readouterr().err


def test_cli_retardo_excesivo_sale_con_error_claro(falso, tmp_path, capsys):
    codigo = main(_args(tmp_path / "m.csv"), grabador=falso(retardo=23_900))
    assert codigo == 3
    assert "retardo" in capsys.readouterr().err.lower()


def test_cli_registra_buffer_efectivo_en_tabla_y_csv(falso, tmp_path, capsys):
    destino = tmp_path / "m.csv"
    info = InfoBuffer(buffer_efectivo=512, latencia_reportada_ms=21.3)
    codigo = main(
        _args(destino, "--repeticiones", "2"), grabador=falso(info_buffer=info)
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "512" in salida and "21.3" in salida
    assert "distinto" in salida.lower()  # pidió 128, el driver abrió 512
    with destino.open(encoding="utf-8", newline="") as f:
        fila = next(csv.DictReader(f))
    assert fila["buffer_efectivo"] == "512"
    assert fila["latencia_reportada_ms"] == "21.300"


def test_cli_ayuda_documenta_que_el_driver_fija_el_buffer(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "driver" in capsys.readouterr().out.lower()

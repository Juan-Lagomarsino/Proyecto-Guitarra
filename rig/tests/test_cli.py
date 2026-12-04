import hashlib

import pytest

from guitarra_rig.__main__ import construir_parser
from guitarra_rig.instalacion import __main__ as instalacion_cli
from guitarra_rig.instalacion.catalogo import Catalogo
from guitarra_rig.instalacion.estado import Entorno


def test_diagnostico_es_una_opcion_del_cli():
    args = construir_parser().parse_args(["--diagnostico"])
    assert args.diagnostico is True


def test_sin_argumentos_muestra_la_ayuda_y_falla(capsys):
    with pytest.raises(SystemExit) as salida:
        construir_parser().parse_args([])
    assert salida.value.code != 0


def catalogo_con_un_instalador(contenido: bytes):
    return Catalogo.model_validate(
        {
            "piezas": [
                {
                    "id": "driver",
                    "nombre": "Driver de prueba",
                    "version": "1",
                    "url": "https://s/d.exe",
                    "sha256": hashlib.sha256(contenido).hexdigest(),
                    "licencia": "MIT",
                    "tipo": "instalador",
                    "archivo": "d.exe",
                    "comprobacion": {"tipo": "registro_asio", "valor": "Driver"},
                    "aviso": "Se abre el instalador del driver.",
                }
            ]
        }
    )


def test_aplicar_informa_el_instalador_pendiente_en_formato_para_powershell(tmp_path, capsys):
    entorno = Entorno(
        tmp_path / "d", {"vst3": tmp_path / "v", "carla": tmp_path / "c"}, lambda _: False
    )

    def descargar(url, destino, sha256):
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(b"exe")

    codigo = instalacion_cli.ejecutar(
        ["aplicar"], catalogo_con_un_instalador(b"exe"), entorno, descargar
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    ruta = tmp_path / "d" / "driver" / "d.exe"
    assert f"PENDIENTE_INSTALADOR|driver|{ruta}|Se abre el instalador del driver." in salida


def test_estado_no_baja_nada(tmp_path, capsys):
    entorno = Entorno(
        tmp_path / "d", {"vst3": tmp_path / "v", "carla": tmp_path / "c"}, lambda _: False
    )

    def descargar(*_):
        raise AssertionError("estado no debe bajar nada")

    codigo = instalacion_cli.ejecutar(
        ["estado"], catalogo_con_un_instalador(b"exe"), entorno, descargar
    )
    assert codigo == 0
    assert "falta_descargar" in capsys.readouterr().out


def test_aplicar_con_descarga_fallida_sale_con_error_y_muestra_el_motivo(tmp_path, capsys):
    from guitarra_rig.instalacion.descarga import DescargaFallida

    entorno = Entorno(
        tmp_path / "d", {"vst3": tmp_path / "v", "carla": tmp_path / "c"}, lambda _: False
    )

    def descargar(*_):
        raise DescargaFallida("sin red")

    codigo = instalacion_cli.ejecutar(
        ["aplicar"], catalogo_con_un_instalador(b"exe"), entorno, descargar
    )
    salida = capsys.readouterr().out
    assert codigo != 0
    assert "[falló] Driver de prueba 1: " in salida and "sin red" in salida
    assert "1 pieza(s) fallaron" in salida


def test_aplicar_sin_fallos_resume_y_sale_con_cero(tmp_path, capsys):
    entorno = Entorno(
        tmp_path / "d", {"vst3": tmp_path / "v", "carla": tmp_path / "c"}, lambda _: True
    )
    codigo = instalacion_cli.ejecutar(
        ["aplicar"], catalogo_con_un_instalador(b"exe"), entorno, lambda *_: None
    )
    assert codigo == 0
    assert "[ya está] Driver de prueba 1" in capsys.readouterr().out


def test_comprobar_sale_con_cero_solo_si_la_pieza_esta_instalada(tmp_path):
    catalogo = catalogo_con_un_instalador(b"exe")
    instalada = Entorno(tmp_path / "d", {"vst3": tmp_path, "carla": tmp_path}, lambda _: True)
    ausente = Entorno(tmp_path / "d", {"vst3": tmp_path, "carla": tmp_path}, lambda _: False)
    assert instalacion_cli.ejecutar(["comprobar", "driver"], catalogo, instalada, None) == 0
    assert instalacion_cli.ejecutar(["comprobar", "driver"], catalogo, ausente, None) == 1


def test_comprobar_una_pieza_desconocida_es_error(tmp_path):
    entorno = Entorno(tmp_path / "d", {"vst3": tmp_path, "carla": tmp_path}, lambda _: True)
    codigo = instalacion_cli.ejecutar(
        ["comprobar", "nada"], catalogo_con_un_instalador(b"exe"), entorno, None
    )
    assert codigo == 1


def test_medir_latencia_delega_en_el_cli_de_medicion(monkeypatch):
    from guitarra_rig import __main__ as rig_cli
    from guitarra_rig.medicion import cli as medicion_cli

    recibidos = []
    monkeypatch.setattr(medicion_cli, "main", lambda argv: recibidos.append(argv) or 0)
    assert rig_cli.main(["medir-latencia", "--buffer", "64"]) == 0
    assert recibidos == [["--buffer", "64"]]

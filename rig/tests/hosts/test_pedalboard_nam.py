from pathlib import Path

import pytest

from guitarra_rig.errores import PresetInvalido
from guitarra_rig.hosts.pedalboard_nam import (
    ENCABEZADO,
    EstadoNamNoReconocido,
    IrNoEncontrada,
    ModeloNamNoEncontrado,
    configurar_nam,
    conmutar_ir_integrada,
    leer_rutas_estado_nam,
    reescribir_estado_nam,
)


def cadena(texto: bytes) -> bytes:
    return len(texto).to_bytes(4, "little") + texto


def estado(modelo: str = "", ir: str = "", prefijo: bytes = b"", con_largo: bool = True) -> bytes:
    cuerpo = cadena(ENCABEZADO) + cadena(b"0.7.13") + cadena(modelo.encode()) + cadena(ir.encode())
    cuerpo += bytes(range(16))  # parámetros
    largo = len(cuerpo).to_bytes(4, "little") if con_largo else b""
    return prefijo + largo + cuerpo


class NamFalso:
    def __init__(self, raw: bytes) -> None:
        self.raw_state = raw
        self.parameters: dict = {}


def test_lee_las_rutas():
    assert leer_rutas_estado_nam(estado("C:\\m.nam", "C:\\ir.wav")) == ("C:\\m.nam", "C:\\ir.wav")


def test_reescribe_las_rutas_y_conserva_el_resto():
    original = estado("", "")
    nuevo = reescribir_estado_nam(original, "C:\\modelos\\a.nam", "C:\\ir\\b.wav")
    assert leer_rutas_estado_nam(nuevo) == ("C:\\modelos\\a.nam", "C:\\ir\\b.wav")
    assert nuevo.endswith(bytes(range(16)))


def test_actualiza_el_largo_del_chunk():
    nuevo = reescribir_estado_nam(estado(), "C:\\a.nam", None)
    declarado = int.from_bytes(nuevo[:4], "little")
    assert declarado == len(nuevo) - 4


def test_none_conserva_la_ruta_anterior():
    nuevo = reescribir_estado_nam(estado("C:\\viejo.nam", "C:\\viejo.wav"), None, "C:\\nuevo.wav")
    assert leer_rutas_estado_nam(nuevo) == ("C:\\viejo.nam", "C:\\nuevo.wav")


def test_rutas_con_acentos():
    nuevo = reescribir_estado_nam(estado(), "C:\\Música\\a.nam", None)
    assert leer_rutas_estado_nam(nuevo)[0] == "C:\\Música\\a.nam"


def test_estado_irreconocible_falla_claro():
    with pytest.raises(EstadoNamNoReconocido, match="encabezado"):
        reescribir_estado_nam(b"<?xml lo que sea", "a", "b")


def test_estado_truncado():
    with pytest.raises(EstadoNamNoReconocido):
        leer_rutas_estado_nam(estado()[:40])


def test_configurar_nam_verifica_archivos(tmp_path: Path):
    plugin = NamFalso(estado())
    with pytest.raises(ModeloNamNoEncontrado, match="falta.nam"):
        configurar_nam(plugin, tmp_path / "falta.nam", None)
    modelo = tmp_path / "a.nam"
    modelo.write_text("{}")
    with pytest.raises(IrNoEncontrada):
        configurar_nam(plugin, modelo, tmp_path / "falta.wav")


def test_configurar_nam_escribe_y_relee(tmp_path: Path):
    modelo = tmp_path / "a.nam"
    modelo.write_text("{}")
    plugin = NamFalso(estado())
    configurar_nam(plugin, modelo, None)
    assert leer_rutas_estado_nam(plugin.raw_state)[0] == str(modelo)


def test_configurar_nam_detecta_que_el_plugin_no_tomo_el_estado(tmp_path: Path):
    class Terco(NamFalso):
        def __setattr__(self, nombre, valor):
            if nombre != "raw_state":
                object.__setattr__(self, nombre, valor)

    modelo = tmp_path / "a.nam"
    modelo.write_text("{}")
    terco = Terco(estado())
    terco.__dict__["raw_state"] = estado()
    with pytest.raises(EstadoNamNoReconocido, match="no tomó"):
        configurar_nam(terco, modelo, None)


def test_interruptor_de_ir():
    plugin = NamFalso(estado())
    plugin.parameters = {"ir_toggle": object()}
    conmutar_ir_integrada(plugin, False)
    assert plugin.ir_toggle is False
    with pytest.raises(PresetInvalido, match="interruptor de IR"):
        conmutar_ir_integrada(NamFalso(estado()), True)

import json

from guitarra_rig.hosts.carla_ajustes import (
    PUERTO_OSC_UDP,
    AjustesDeCarla,
    ajustes_de_carla,
)
from guitarra_rig.hosts.contrato import ConfigAudio

CONFIG = ConfigAudio("ASIO4ALL v2", 48000, 128, 1, 0, (0, 1))


class RegistroFalso:
    def __init__(self, inicial: dict[str, str | int] | None = None) -> None:
        self.valores: dict[str, str | int] = dict(inicial or {})

    def leer(self, clave: str) -> str | int | None:
        return self.valores.get(clave)

    def escribir(self, clave: str, valor: str | int) -> None:
        self.valores[clave] = valor

    def borrar(self, clave: str) -> None:
        self.valores.pop(clave, None)


def test_el_driver_asio_el_dispositivo_el_buffer_y_la_frecuencia_vienen_de_la_config():
    ajustes = ajustes_de_carla(CONFIG)
    assert ajustes["Engine/AudioDriver"] == "ASIO"
    assert ajustes["Engine/Driver-ASIO/Device"] == "ASIO4ALL v2"
    assert ajustes["Engine/Driver-ASIO/BufferSize"] == 128
    assert ajustes["Engine/Driver-ASIO/SampleRate"] == 48000


def test_usa_modo_patchbay_para_poder_elegir_canal_de_entrada():
    assert ajustes_de_carla(CONFIG)["Engine/ProcessMode"] == 3


def test_activa_osc_por_udp_en_el_puerto_fijo():
    ajustes = ajustes_de_carla(CONFIG)
    assert ajustes["OSC/Enabled"] == "true"
    assert ajustes["OSC/UDPEnabled"] == "true"
    assert ajustes["OSC/UDPRandom"] == "false"
    assert ajustes["OSC/UDPNumber"] == PUERTO_OSC_UDP


def test_otro_buffer_se_refleja():
    config = ConfigAudio("FlexASIO", 44100, 64, 1, 0, (0, 1))
    ajustes = ajustes_de_carla(config)
    assert ajustes["Engine/Driver-ASIO/BufferSize"] == 64
    assert ajustes["Engine/Driver-ASIO/Device"] == "FlexASIO"


def test_aplicar_escribe_todos_los_ajustes(tmp_path):
    registro = RegistroFalso()
    AjustesDeCarla(registro, tmp_path / "previos.json").aplicar(CONFIG)
    assert registro.valores == ajustes_de_carla(CONFIG)


def test_aplicar_respalda_los_valores_previos_incluidos_los_inexistentes(tmp_path):
    registro = RegistroFalso({"Engine/AudioDriver": "JACK", "Engine/Driver-ASIO/BufferSize": 512})
    respaldo = tmp_path / "carla" / "previos.json"
    AjustesDeCarla(registro, respaldo).aplicar(CONFIG)
    guardado = json.loads(respaldo.read_text(encoding="utf-8"))
    assert guardado["Engine/AudioDriver"] == "JACK"
    assert guardado["Engine/Driver-ASIO/BufferSize"] == 512
    assert guardado["OSC/UDPNumber"] is None
    assert set(guardado) == set(ajustes_de_carla(CONFIG))


def test_aplicar_dos_veces_no_pisa_el_respaldo_original(tmp_path):
    registro = RegistroFalso({"Engine/AudioDriver": "JACK"})
    ajustes = AjustesDeCarla(registro, tmp_path / "previos.json")
    ajustes.aplicar(CONFIG)
    ajustes.aplicar(CONFIG)
    guardado = json.loads((tmp_path / "previos.json").read_text(encoding="utf-8"))
    assert guardado["Engine/AudioDriver"] == "JACK"


def test_restaurar_devuelve_los_previos_borra_los_que_no_existian_y_quita_el_respaldo(tmp_path):
    registro = RegistroFalso({"Engine/AudioDriver": "JACK", "Engine/Driver-ASIO/BufferSize": 512})
    respaldo = tmp_path / "previos.json"
    ajustes = AjustesDeCarla(registro, respaldo)
    ajustes.aplicar(CONFIG)
    ajustes.restaurar()
    assert registro.valores == {"Engine/AudioDriver": "JACK", "Engine/Driver-ASIO/BufferSize": 512}
    assert not respaldo.exists()


def test_restaurar_sin_respaldo_no_hace_nada(tmp_path):
    registro = RegistroFalso({"Engine/AudioDriver": "ASIO"})
    AjustesDeCarla(registro, tmp_path / "previos.json").restaurar()
    assert registro.valores == {"Engine/AudioDriver": "ASIO"}


def test_un_respaldo_de_una_corrida_caida_se_restaura_desde_otra_instancia(tmp_path):
    registro = RegistroFalso({"Engine/AudioDriver": "JACK"})
    respaldo = tmp_path / "previos.json"
    AjustesDeCarla(registro, respaldo).aplicar(CONFIG)
    AjustesDeCarla(registro, respaldo).restaurar()  # como si Python se hubiera caído antes
    assert registro.valores == {"Engine/AudioDriver": "JACK"}

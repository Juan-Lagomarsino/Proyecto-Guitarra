import socket

import pytest

from guitarra_rig.hosts.carla_osc import (
    ClienteOsc,
    codificar,
    decodificar,
)


class ServidorOscFalso:
    """Escucha en un puerto local y guarda los mensajes OSC que recibe."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(1.0)
        self.puerto = self.sock.getsockname()[1]
        self.origen: tuple[str, int] | None = None

    def recibir(self) -> tuple[str, list]:
        datos, self.origen = self.sock.recvfrom(65535)
        return decodificar(datos)

    def responder(self, direccion: str, *args: object) -> None:
        assert self.origen is not None
        self.sock.sendto(codificar(direccion, *args), self.origen)

    def cerrar(self) -> None:
        self.sock.close()


@pytest.fixture
def servidor():
    s = ServidorOscFalso()
    yield s
    s.cerrar()


@pytest.fixture
def cliente(servidor):
    c = ClienteOsc(servidor.puerto)
    yield c
    c.cerrar()


def test_codec_ida_y_vuelta_de_enteros_flotantes_y_cadenas():
    datos = codificar("/Carla/0/set_parameter_value", 3, 0.5, "hola")
    direccion, args = decodificar(datos)
    assert direccion == "/Carla/0/set_parameter_value"
    assert args[0] == 3
    assert args[1] == pytest.approx(0.5)
    assert args[2] == "hola"


def test_codec_alinea_a_cuatro_bytes():
    assert len(codificar("/a", 1)) % 4 == 0
    assert len(codificar("/abc", "xy")) % 4 == 0


def test_codec_rechaza_tipos_no_soportados():
    with pytest.raises(TypeError):
        codificar("/a", [1, 2])


def test_codec_rechaza_booleanos_para_no_confundirlos_con_enteros():
    with pytest.raises(TypeError):
        codificar("/a", True)


def test_registrar_manda_register_con_la_url_de_respuesta(cliente, servidor):
    cliente.registrar()
    direccion, args = servidor.recibir()
    assert direccion == "/register"
    assert args[0] == f"osc.udp://127.0.0.1:{cliente.puerto_local}/ctrl"


def test_set_active_usa_la_ruta_del_plugin_y_un_entero(cliente, servidor):
    cliente.set_active(2, False)
    assert servidor.recibir() == ("/Carla/2/set_active", [0])
    cliente.set_active(2, True)
    assert servidor.recibir() == ("/Carla/2/set_active", [1])


def test_set_parametro_manda_indice_y_valor_flotante(cliente, servidor):
    cliente.set_parametro(1, 4, 0.25)
    direccion, args = servidor.recibir()
    assert direccion == "/Carla/1/set_parameter_value"
    assert args[0] == 4
    assert args[1] == pytest.approx(0.25)


def test_desregistrar_manda_unregister(cliente, servidor):
    cliente.desregistrar()
    direccion, _ = servidor.recibir()
    assert direccion == "/unregister"


def test_vaciar_toma_el_ultimo_runtime_y_cuenta_cortes(cliente, servidor):
    cliente.registrar()
    servidor.recibir()
    servidor.responder("/ctrl/peaks", 0, 0.0, 0.0, 0.0, 0.0)
    servidor.responder("/ctrl/runtime", 0.1, 2, 0, 0, 1, 1, 0, 120.0)
    servidor.responder("/ctrl/runtime", 0.2, 5, 0, 0, 1, 1, 0, 120.0)
    esperar_mensajes(cliente, 3)
    assert cliente.runtime is not None
    assert cliente.runtime.cortes == 5
    assert cliente.runtime.carga == pytest.approx(0.2, abs=1e-3)


def test_sin_mensajes_el_runtime_es_none(cliente):
    cliente.vaciar()
    assert cliente.runtime is None


def test_vaciar_ignora_basura_que_no_es_osc(cliente):
    emisor = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    emisor.sendto(b"\xff\xff", ("127.0.0.1", cliente.puerto_local))
    emisor.close()
    cliente.vaciar()  # no debe lanzar
    assert cliente.runtime is None


def esperar_mensajes(cliente: ClienteOsc, minimo: int) -> None:
    import time

    recibidos = 0
    limite = time.monotonic() + 2
    while recibidos < minimo and time.monotonic() < limite:
        recibidos += cliente.vaciar()
        time.sleep(0.01)

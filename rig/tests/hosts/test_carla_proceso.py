import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from guitarra_rig.errores import ErrorDeHost
from guitarra_rig.hosts.carla_proceso import (
    ProcesoEnJob,
    lanzar_en_job,
    liberar_puerto,
    puerto_libre,
)

EXE = Path("C:/Rig/carla/Carla.exe")


def test_puerto_libre_detecta_un_puerto_udp_ocupado():
    ocupado = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ocupado.bind(("127.0.0.1", 0))
    try:
        assert puerto_libre(ocupado.getsockname()[1]) is False
    finally:
        ocupado.close()


def test_puerto_libre_en_un_puerto_sin_usar():
    sonda = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sonda.bind(("127.0.0.1", 0))
    puerto = sonda.getsockname()[1]
    sonda.close()
    assert puerto_libre(puerto) is True


class Mundo:
    """Simula el puerto y la lista de procesos Carla para `liberar_puerto`."""

    def __init__(self, ocupado: bool, carlas: list[tuple[int, str | None]]) -> None:
        self.ocupado = ocupado
        self.carlas = carlas
        self.matados: list[int] = []
        self.libera_al_matar = True
        self.ahora = 0.0

    def libre(self, puerto: int) -> bool:
        return not self.ocupado

    def listar(self) -> list[tuple[int, str | None]]:
        return self.carlas

    def matar(self, pid: int) -> None:
        self.matados.append(pid)
        if self.libera_al_matar:
            self.ocupado = False

    def dormir(self, segundos: float) -> None:
        self.ahora += segundos

    def liberar(self) -> None:
        liberar_puerto(
            22752,
            EXE,
            libre=self.libre,
            listar=self.listar,
            matar=self.matar,
            dormir=self.dormir,
            reloj=lambda: self.ahora,
        )


def test_con_el_puerto_libre_no_toca_nada():
    mundo = Mundo(ocupado=False, carlas=[(1, str(EXE))])
    mundo.liberar()
    assert mundo.matados == []


def test_puerto_ocupado_por_un_carla_del_rig_lo_mata():
    mundo = Mundo(ocupado=True, carlas=[(7, str(EXE)), (8, "C:/Otro/Carla.exe")])
    mundo.liberar()
    assert mundo.matados == [7]


def test_la_comparacion_de_rutas_ignora_mayusculas_y_barras():
    mundo = Mundo(ocupado=True, carlas=[(7, "c:\\rig\\CARLA\\carla.exe")])
    mundo.liberar()
    assert mundo.matados == [7]


def test_puerto_ocupado_por_otro_programa_da_error_claro():
    mundo = Mundo(ocupado=True, carlas=[(8, "C:/Otro/Carla.exe"), (9, None)])
    with pytest.raises(ErrorDeHost, match="22752"):
        mundo.liberar()
    assert mundo.matados == []


def test_si_matar_no_libera_el_puerto_falla():
    mundo = Mundo(ocupado=True, carlas=[(7, str(EXE))])
    mundo.libera_al_matar = False
    with pytest.raises(ErrorDeHost, match="no se liberó"):
        mundo.liberar()


@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects solo existen en Windows")
def test_el_proceso_muere_cuando_se_cierra_el_job():
    proceso = lanzar_en_job([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert isinstance(proceso, ProcesoEnJob)
        assert proceso.poll() is None
        proceso.cerrar_job()
        limite = time.monotonic() + 5
        while proceso.poll() is None and time.monotonic() < limite:
            time.sleep(0.05)
        assert proceso.poll() is not None
    finally:
        proceso.kill()


@pytest.mark.skipif(sys.platform != "win32", reason="Job Objects solo existen en Windows")
def test_terminate_y_wait_funcionan_sobre_el_proceso_en_job():
    proceso = lanzar_en_job([sys.executable, "-c", "import time; time.sleep(60)"])
    proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proceso.kill()
        pytest.fail("terminate no cerró el proceso")
    assert proceso.poll() is not None

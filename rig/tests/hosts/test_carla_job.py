import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from test_carla_host import CONFIG, Entorno, ProcesoFalso, _preset

from guitarra_rig.errores import ErrorDeHost
from guitarra_rig.hosts.carla_proceso import ProcesoEnJob, _crear_job_kill_on_close, lanzar_en_job

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="Job Objects: solo Windows")


def _kernel32_falso(set_info_ok: bool = True, assign_ok: bool = True) -> MagicMock:
    k32 = MagicMock()
    k32.CreateJobObjectW.return_value = 1234
    k32.SetInformationJobObject.return_value = int(set_info_ok)
    k32.AssignProcessToJobObject.return_value = int(assign_ok)
    return k32


@solo_windows
def test_si_falla_set_information_se_cierra_el_handle_del_job():
    k32 = _kernel32_falso(set_info_ok=False)
    with pytest.raises(OSError, match="SetInformationJobObject"):
        _crear_job_kill_on_close(k32)
    k32.CloseHandle.assert_called_once_with(1234)


@solo_windows
def test_si_falla_assign_se_cierra_el_job_y_se_mata_el_proceso():
    k32 = _kernel32_falso(assign_ok=False)
    popen = MagicMock()
    popen._handle = 99
    with pytest.raises(OSError, match="AssignProcessToJobObject"):
        lanzar_en_job(
            ["C:/x/Carla.exe"], crear_job=lambda: (k32, 1234), lanzar=lambda *a, **k: popen
        )
    k32.CloseHandle.assert_called_once_with(1234)
    popen.kill.assert_called_once()


@solo_windows
def test_si_falla_crear_el_job_se_mata_el_proceso():
    popen = MagicMock()

    def crear():
        raise OSError(5, "CreateJobObjectW falló")

    with pytest.raises(OSError, match="CreateJobObjectW"):
        lanzar_en_job(["C:/x/Carla.exe"], crear_job=crear, lanzar=lambda *a, **k: popen)
    popen.kill.assert_called_once()


@solo_windows
def test_poll_cierra_el_job_cuando_el_proceso_ya_murio():
    proceso = lanzar_en_job([sys.executable, "-c", "pass"])
    assert isinstance(proceso, ProcesoEnJob)
    proceso.wait(timeout=10)
    proceso._job = None  # wait ya lo cerró; se vuelve a armar a mano para probar poll
    k32 = MagicMock()
    proceso._kernel32, proceso._job = k32, 77
    assert proceso.poll() is not None
    k32.CloseHandle.assert_called_once_with(77)


class ProcesoConJob(ProcesoFalso):
    def __init__(self, args, muerto: bool = False, **kw):
        super().__init__(args, **kw)
        self.cierres_de_job = 0
        if muerto:
            self.codigo = 1

    def cerrar_job(self) -> None:
        self.cierres_de_job += 1


def test_el_host_cierra_el_job_aunque_el_proceso_ya_haya_muerto(tmp_path):
    entorno = Entorno(tmp_path)
    entorno.host.iniciar(CONFIG)
    creados = []
    original = entorno._lanzar

    def lanzar(args):
        original(args)
        proceso = ProcesoConJob(args)
        creados.append(proceso)
        return proceso

    entorno.host._lanzar = lanzar
    entorno.host.cargar_preset(_preset())
    creados[0].codigo = 1  # murió solo
    entorno.host.detener()
    assert creados[0].cierres_de_job == 1


def test_el_host_cierra_el_job_tras_cerrar_el_proceso(tmp_path):
    entorno = Entorno(tmp_path)
    entorno.host.iniciar(CONFIG)
    creados = []
    original = entorno._lanzar

    def lanzar(args):
        original(args)
        proceso = ProcesoConJob(args)
        creados.append(proceso)
        return proceso

    entorno.host._lanzar = lanzar
    entorno.host.cargar_preset(_preset())
    entorno.host.detener()
    assert creados[0].terminado
    assert creados[0].cierres_de_job == 1


class ProcesoInmortal(ProcesoConJob):
    def kill(self) -> None:
        self.matado = True  # ni así muere

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("Carla.exe", timeout or 0)


def test_si_el_proceso_no_muere_ni_matado_el_timeout_sube_como_error_de_host(tmp_path):
    entorno = Entorno(tmp_path)
    entorno.host.iniciar(CONFIG)
    creados = []
    original = entorno._lanzar

    def lanzar(args):
        original(args)
        proceso = ProcesoInmortal(args)
        proceso.poll = lambda: None
        creados.append(proceso)
        return proceso

    entorno.host._lanzar = lanzar
    entorno.host.cargar_preset(_preset())
    with pytest.raises(ErrorDeHost, match="no se cerró"):
        entorno.host.detener()
    assert creados[0].cierres_de_job == 1
    assert entorno.host.estado().corriendo is False  # igual terminó la limpieza

"""Procesos de Carla: lanzamiento dentro de un Job Object de Windows y limpieza de huérfanos.

El Job Object con KILL_ON_JOB_CLOSE hace que Windows mate a Carla si muere Python (así no queda
un Carla colgado con el ASIO tomado). Si de todos modos quedó uno de una corrida anterior,
`liberar_puerto` lo detecta por el puerto OSC ocupado y lo mata solo si es el Carla.exe del Rig.
"""

import ctypes
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from guitarra_rig.errores import ErrorDeHost

HOST_LOCAL = "127.0.0.1"
ESPERA_LIBERAR_S = 3.0
PAUSA_S = 0.1
CARLAS_VIVOS = list[tuple[int, str | None]]  # (pid, ruta del ejecutable)


def puerto_libre(puerto: int) -> bool:
    sonda = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sonda.bind((HOST_LOCAL, puerto))
    except OSError:
        return False
    finally:
        sonda.close()
    return True


def carlas_vivos() -> CARLAS_VIVOS:
    """Procesos Carla.exe con su ruta (PowerShell/CIM: no hace falta permisos de administrador)."""
    orden = (
        "Get-CimInstance Win32_Process -Filter \"Name='Carla.exe'\" "
        "| Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"
    )
    salida = subprocess.run(
        ["powershell", "-NoProfile", "-Command", orden], capture_output=True, text=True, check=False
    ).stdout.strip()
    if not salida:
        return []
    datos = json.loads(salida)
    datos = datos if isinstance(datos, list) else [datos]
    return [(int(d["ProcessId"]), d.get("ExecutablePath")) for d in datos]


def matar_proceso(pid: int) -> None:
    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)


def _misma_ruta(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def liberar_puerto(
    puerto: int,
    exe: Path,
    *,
    libre: Callable[[int], bool] = puerto_libre,
    listar: Callable[[], CARLAS_VIVOS] = carlas_vivos,
    matar: Callable[[int], None] = matar_proceso,
    dormir: Callable[[float], None] = time.sleep,
    reloj: Callable[[], float] = time.monotonic,
) -> None:
    """Deja libre el puerto OSC: mata un Carla.exe del Rig que lo tenga; si no, falla claro."""
    if libre(puerto):
        return
    del_rig = [pid for pid, ruta in listar() if ruta and _misma_ruta(ruta, exe)]
    if not del_rig:
        raise ErrorDeHost(
            f"El puerto UDP {puerto} (OSC de Carla) está ocupado por otro programa. "
            "Cerralo o liberá ese puerto."
        )
    for pid in del_rig:
        matar(pid)
    limite = reloj() + ESPERA_LIBERAR_S
    while reloj() < limite:
        if libre(puerto):
            return
        dormir(PAUSA_S)
    raise ErrorDeHost(f"Se cerró el Carla anterior pero el puerto UDP {puerto} no se liberó.")


_LIMITE_KILL_ON_JOB_CLOSE = 0x2000
_JOB_EXTENDED_LIMIT_INFORMATION = 9


def _crear_job_kill_on_close(kernel32: Any = None) -> tuple[Any, Any]:
    from ctypes import wintypes

    class _Basico(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _Extendido(ctypes.Structure):
        _fields_ = [
            ("Basico", _Basico),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = kernel32 or ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]  # fmt: skip
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW falló")
    info = _Extendido()
    info.Basico.LimitFlags = _LIMITE_KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(
        job, _JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
    ):
        error = ctypes.get_last_error()
        kernel32.CloseHandle(job)
        raise OSError(error, "SetInformationJobObject falló")
    return kernel32, job


class ProcesoEnJob:
    """Popen asignado a un Job Object que lo mata al cerrarse (o al morir Python)."""

    def __init__(self, popen: subprocess.Popen[bytes], kernel32: Any, job: Any) -> None:
        self._popen = popen
        self._kernel32 = kernel32
        self._job = job

    def poll(self) -> int | None:
        codigo = self._popen.poll()
        if codigo is not None:
            self.cerrar_job()  # el proceso ya murió: el job no sirve más
        return codigo

    def terminate(self) -> None:
        self._popen.terminate()

    def kill(self) -> None:
        self._popen.kill()
        self.cerrar_job()

    def wait(self, timeout: float | None = None) -> int:
        codigo = self._popen.wait(timeout=timeout)
        self.cerrar_job()
        return codigo

    def cerrar_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            self._kernel32.CloseHandle(job)


def lanzar_en_job(
    args: list[str],
    *,
    crear_job: Callable[[], tuple[Any, Any]] = _crear_job_kill_on_close,
    lanzar: Callable[..., Any] = subprocess.Popen,
) -> Any:
    """Lanza `args` en el directorio del ejecutable; en Windows, dentro de un Job Object."""
    popen = lanzar(args, cwd=Path(args[0]).parent)
    if sys.platform != "win32":
        return popen
    try:
        kernel32, job = crear_job()
    except OSError:
        popen.kill()
        raise
    if not kernel32.AssignProcessToJobObject(job, int(popen._handle)):
        error = ctypes.get_last_error()
        kernel32.CloseHandle(job)
        popen.kill()
        raise OSError(error, "AssignProcessToJobObject falló")
    return ProcesoEnJob(popen, kernel32, job)

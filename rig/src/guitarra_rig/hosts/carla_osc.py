"""OSC mínimo para controlar el motor de Carla por UDP (sin dependencias).

Protocolo verificado contra Carla 2.5.10 (reporte de F4a-T04):
- `/register <url>` suscribe al cliente; Carla responde `/ctrl/runtime` y `/ctrl/peaks`.
- `/Carla/<id_plugin>/set_active <int>` y `/Carla/<id_plugin>/set_parameter_value <int> <float>`.
- `/ctrl/runtime` trae: carga, cortes (xruns), reproduciendo, cuadro, compás, pulso, tick, bpm.
"""

import socket
import struct
from dataclasses import dataclass

from guitarra_rig.errores import ErrorDeHost

NOMBRE_CLIENTE = "Carla"
HOST_LOCAL = "127.0.0.1"
_MAX_DATAGRAMA = 65535


def _con_relleno(datos: bytes) -> bytes:
    return datos + b"\0" * (4 - len(datos) % 4)


def _cadena(texto: str) -> bytes:
    return _con_relleno(texto.encode("utf-8"))


def codificar(direccion: str, *args: int | float | str) -> bytes:
    """Arma un mensaje OSC con argumentos int32 (i), float32 (f) o cadena (s)."""
    tipos = ","
    cuerpo = b""
    for arg in args:
        if isinstance(arg, bool):
            raise TypeError("OSC: mandá los booleanos como enteros 0 o 1.")
        if isinstance(arg, int):
            tipos += "i"
            cuerpo += struct.pack(">i", arg)
        elif isinstance(arg, float):
            tipos += "f"
            cuerpo += struct.pack(">f", arg)
        elif isinstance(arg, str):
            tipos += "s"
            cuerpo += _cadena(arg)
        else:
            raise TypeError(f"OSC: tipo de argumento no soportado: {type(arg).__name__}.")
    return _cadena(direccion) + _cadena(tipos) + cuerpo


def _leer_cadena(datos: bytes, inicio: int) -> tuple[str, int]:
    fin = datos.index(b"\0", inicio)
    return datos[inicio:fin].decode("utf-8"), (fin // 4 + 1) * 4


_FORMATOS = {"i": (">i", 4), "f": (">f", 4), "d": (">d", 8), "h": (">q", 8)}


def decodificar(datos: bytes) -> tuple[str, list[int | float | str]]:
    """Inverso de `codificar` (acepta además double y int64). Lanza ValueError si no es OSC."""
    try:
        direccion, pos = _leer_cadena(datos, 0)
        tipos, pos = _leer_cadena(datos, pos)
        args: list[int | float | str] = []
        for tipo in tipos[1:]:
            if tipo == "s":
                texto, pos = _leer_cadena(datos, pos)
                args.append(texto)
            else:
                formato, largo = _FORMATOS[tipo]
                args.append(struct.unpack_from(formato, datos, pos)[0])
                pos += largo
    except (ValueError, KeyError, struct.error, UnicodeDecodeError) as exc:
        raise ValueError("El datagrama no es un mensaje OSC válido.") from exc
    return direccion, args


@dataclass(frozen=True)
class RuntimeCarla:
    carga: float
    cortes: int


class ClienteOsc:
    """Habla con un Carla local: manda órdenes y junta lo que Carla informa."""

    def __init__(self, puerto_carla: int, host: str = HOST_LOCAL) -> None:
        self._destino = (host, puerto_carla)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((HOST_LOCAL, 0))
        self._sock.setblocking(False)
        self.runtime: RuntimeCarla | None = None

    @property
    def puerto_local(self) -> int:
        return self._sock.getsockname()[1]

    def registrar(self) -> None:
        self._enviar("/register", f"osc.udp://{HOST_LOCAL}:{self.puerto_local}/ctrl")

    def desregistrar(self) -> None:
        self._enviar("/unregister", f"osc.udp://{HOST_LOCAL}:{self.puerto_local}/ctrl")

    def set_active(self, plugin: int, activo: bool) -> None:
        self._enviar(f"/{NOMBRE_CLIENTE}/{plugin}/set_active", int(activo))

    def set_parametro(self, plugin: int, indice: int, valor: float) -> None:
        self._enviar(f"/{NOMBRE_CLIENTE}/{plugin}/set_parameter_value", indice, float(valor))

    def vaciar(self) -> int:
        """Lee todo lo pendiente, actualiza `runtime` y devuelve cuántos mensajes llegaron."""
        recibidos = 0
        while True:
            try:
                datos, _ = self._sock.recvfrom(_MAX_DATAGRAMA)
            except (BlockingIOError, ConnectionResetError):
                # En Windows un ICMP "puerto cerrado" aparece como ConnectionResetError.
                return recibidos
            recibidos += 1
            self._procesar(datos)

    def cerrar(self) -> None:
        self._sock.close()

    def _procesar(self, datos: bytes) -> None:
        try:
            direccion, args = decodificar(datos)
        except ValueError:
            return
        if direccion == "/ctrl/runtime" and len(args) >= 2:
            self.runtime = RuntimeCarla(carga=float(args[0]), cortes=int(args[1]))

    def _enviar(self, direccion: str, *args: int | float | str) -> None:
        try:
            self._sock.sendto(codificar(direccion, *args), self._destino)
        except ConnectionResetError:
            pass  # Windows avisa así que el puerto estaba cerrado: Carla todavía no escucha
        except OSError as exc:
            raise ErrorDeHost(f"No se pudo mandar {direccion} a Carla por OSC: {exc}") from exc

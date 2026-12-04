"""Ajustes de Carla sin interfaz gráfica: Carla los lee con QSettings (registro de Windows).

`Carla.exe --no-gui` toma driver, dispositivo, buffer y OSC de HKCU\\Software\\falkTX\\Carla2.
Qt guarda cada grupo ("Engine/Driver-ASIO") como una subclave y cada número como DWORD.
Como son los ajustes propios de Carla, antes de pisarlos se respaldan los valores previos y se
restauran al detener el host.
"""

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from guitarra_rig.hosts.contrato import ConfigAudio

PUERTO_OSC_UDP = 22752
MODO_PATCHBAY = 3
CLAVE_DE_CARLA = r"Software\falkTX\Carla2"

Valor = str | int


class RegistroDeAjustes(Protocol):
    def leer(self, clave: str) -> Valor | None: ...
    def escribir(self, clave: str, valor: Valor) -> None: ...
    def borrar(self, clave: str) -> None: ...


def ajustes_de_carla(config: ConfigAudio) -> dict[str, Valor]:
    return {
        "Engine/AudioDriver": "ASIO",
        "Engine/Driver-ASIO/Device": config.driver,
        "Engine/Driver-ASIO/BufferSize": config.buffer,
        "Engine/Driver-ASIO/SampleRate": config.frecuencia,
        "Engine/ProcessMode": MODO_PATCHBAY,
        "OSC/Enabled": "true",
        "OSC/UDPEnabled": "true",
        "OSC/UDPRandom": "false",
        "OSC/UDPNumber": PUERTO_OSC_UDP,
        "OSC/TCPEnabled": "false",
    }


class AjustesDeCarla:
    """Escribe los ajustes del Rig en Carla y los deshace. El respaldo vive en un JSON: si Python
    se cae antes de restaurar, el respaldo original sigue ahí y la próxima corrida no lo pisa."""

    def __init__(
        self,
        registro: RegistroDeAjustes,
        ruta_respaldo: Path,
        avisar: Callable[[str], None] = lambda mensaje: print(mensaje, file=sys.stderr),
    ) -> None:
        self._registro = registro
        self._ruta_respaldo = ruta_respaldo
        self._avisar = avisar

    def aplicar(self, config: ConfigAudio) -> None:
        ajustes = ajustes_de_carla(config)
        if not self._ruta_respaldo.exists():
            self._guardar_respaldo(list(ajustes))
        for clave, valor in ajustes.items():
            self._registro.escribir(clave, valor)

    def restaurar(self) -> None:
        if not self._ruta_respaldo.exists():
            return
        previos = self._leer_respaldo()
        if previos is None:
            return
        for clave, valor in previos.items():
            if valor is None:
                self._registro.borrar(clave)
            else:
                self._registro.escribir(clave, valor)
        self._ruta_respaldo.unlink()

    def _guardar_respaldo(self, claves: list[str]) -> None:
        """Escritura atómica: temporal en la misma carpeta y `os.replace`."""
        previos = {clave: self._registro.leer(clave) for clave in claves}
        self._ruta_respaldo.parent.mkdir(parents=True, exist_ok=True)
        temporal = self._ruta_respaldo.with_name(self._ruta_respaldo.name + ".tmp")
        temporal.write_text(json.dumps(previos, indent=2), encoding="utf-8")
        os.replace(temporal, self._ruta_respaldo)

    def _leer_respaldo(self) -> dict[str, Valor | None] | None:
        try:
            previos = json.loads(self._ruta_respaldo.read_text(encoding="utf-8"))
            if not isinstance(previos, dict):
                raise ValueError("no es un objeto JSON")
        except ValueError as exc:  # JSONDecodeError y UnicodeDecodeError son ValueError
            corrupto = self._ruta_respaldo.with_name(self._ruta_respaldo.name + ".corrupto")
            os.replace(self._ruta_respaldo, corrupto)
            self._avisar(
                f"El respaldo de los ajustes de Carla estaba dañado ({exc}); se movió a "
                f"{corrupto}. Los ajustes de Carla no se restauraron."
            )
            return None
        return previos


class RegistroDeWindows:
    """Registro de Windows con la misma convención que QSettings de Qt."""

    @staticmethod
    def _ruta(clave: str) -> tuple[str, str]:
        grupo, _, nombre = clave.rpartition("/")
        return "\\".join([CLAVE_DE_CARLA, *grupo.split("/")]), nombre

    def leer(self, clave: str) -> Valor | None:
        import winreg  # solo existe en Windows

        ruta, nombre = self._ruta(clave)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta) as subclave:
                return winreg.QueryValueEx(subclave, nombre)[0]
        except FileNotFoundError:
            return None

    def escribir(self, clave: str, valor: Valor) -> None:
        import winreg

        ruta, nombre = self._ruta(clave)
        tipo = winreg.REG_DWORD if isinstance(valor, int) else winreg.REG_SZ
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ruta) as subclave:
            winreg.SetValueEx(subclave, nombre, 0, tipo, valor)

    def borrar(self, clave: str) -> None:
        import winreg

        ruta, nombre = self._ruta(clave)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ruta, 0, winreg.KEY_SET_VALUE) as sub:
                winreg.DeleteValue(sub, nombre)
        except FileNotFoundError:
            pass

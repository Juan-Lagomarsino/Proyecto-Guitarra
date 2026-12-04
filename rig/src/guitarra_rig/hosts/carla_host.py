"""Host B del Rig: Carla 2.5.10 sin interfaz gráfica (`Carla.exe --no-gui`), controlado por OSC.

Cómo funciona (verificado en la PC de Juan Pedro, ver el reporte de F4a-T04):
- `iniciar` respalda y escribe los ajustes de Carla (driver ASIO, buffer, OSC) y valida que Carla
  esté. No lanza el proceso: una cadena sin limitador sería peligrosa para los auriculares.
- `cargar_preset` genera el .carxp, cierra el Carla anterior (ASIO4ALL admite un solo cliente),
  lanza uno nuevo dentro de un Job Object con el proyecto y fija parámetros y bloques inactivos
  por OSC. OSC de Carla no puede cargar plugins, así que cambiar de preset relanza el proceso
  (~0,6 s, con un corte de audio).
- El bypass es `set_active` del plugin (Carla deja pasar el audio del plugin inactivo).
- `detener` cierra Carla, restaura los ajustes previos de Carla y borra los proyectos temporales.
"""

import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import count
from pathlib import Path
from typing import Any, Protocol

from guitarra_rig.config import RigSettings
from guitarra_rig.diagnostico import carpetas_vst3
from guitarra_rig.errores import ErrorDeHost, HostNoIniciado, PresetInvalido
from guitarra_rig.hosts.carla_ajustes import (
    PUERTO_OSC_UDP,
    AjustesDeCarla,
    RegistroDeAjustes,
    RegistroDeWindows,
)
from guitarra_rig.hosts.carla_nam import estado_nam_sin_verificar
from guitarra_rig.hosts.carla_osc import ClienteOsc
from guitarra_rig.hosts.carla_parametros import Catalogo
from guitarra_rig.hosts.carla_proceso import lanzar_en_job, liberar_puerto
from guitarra_rig.hosts.carla_proyecto import (
    BloqueEnCadena,
    CarpetasDeArchivos,
    EstadoNam,
    generar_proyecto,
    resolver_cadena,
)
from guitarra_rig.hosts.contrato import ConfigAudio, EstadoHost
from guitarra_rig.presets.esquema import Preset, TipoBloque

ESPERA_ARRANQUE_S = 15.0
ESPERA_CIERRE_S = 3.0
PAUSA_SONDEO_S = 0.05


class Proceso(Protocol):
    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...


def buscar_ejecutable(settings: RigSettings) -> Path:
    """`Carla.exe` (no Carla-Control) dentro de la carpeta de Carla del Rig."""
    carpeta = settings.base_dir / "carla"
    encontrados = sorted(carpeta.rglob("Carla.exe"))
    if not encontrados:
        raise ErrorDeHost(
            f"No se encontró Carla.exe en {carpeta}. Corré scripts\\install.ps1 para descargarlo."
        )
    return encontrados[0]


def _cerrar_job(proceso: Proceso) -> None:
    """Si el proceso vive en un Job Object, lo cierra (el proceso ya terminó o se está matando)."""
    cerrar = getattr(proceso, "cerrar_job", None)
    if cerrar is not None:
        cerrar()


@dataclass(frozen=True)
class _Activo:
    preset: Preset
    cadena: tuple[BloqueEnCadena, ...]
    proyecto: Path


class CarlaHost:
    def __init__(
        self,
        settings: RigSettings,
        *,
        lanzar: Callable[[list[str]], Proceso] = lanzar_en_job,
        crear_cliente: Callable[[], Any] | None = None,
        registro: RegistroDeAjustes | None = None,
        carpeta_proyectos: Path | None = None,
        estado_nam: EstadoNam = estado_nam_sin_verificar,
        catalogo: Catalogo | None = None,
        preparar_puerto: Callable[[Path], None] | None = None,
        reloj: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._settings = settings
        self._lanzar = lanzar
        self._crear_cliente = crear_cliente or (lambda: ClienteOsc(PUERTO_OSC_UDP))
        self._ajustes = AjustesDeCarla(
            registro or RegistroDeWindows(),
            settings.base_dir / "carla" / "ajustes-previos.json",
        )
        self._carpeta_proyectos = carpeta_proyectos
        self._carpeta_propia = False
        self._estado_nam = estado_nam
        self._catalogo = catalogo
        self._preparar_puerto = preparar_puerto or (lambda exe: liberar_puerto(PUERTO_OSC_UDP, exe))
        self._reloj = reloj
        self._dormir = dormir
        self._numero_de_proyecto = count(1)
        self._config: ConfigAudio | None = None
        self._proceso: Proceso | None = None
        self._cliente: Any = None
        self._activo: _Activo | None = None
        self._estado = EstadoHost()
        self._ultimo_error: str | None = None

    # --- contrato RigHost -------------------------------------------------------------------

    def iniciar(self, config: ConfigAudio) -> None:
        if self._estado.corriendo:
            raise ErrorDeHost("El host ya está iniciado.")
        buscar_ejecutable(self._settings)
        self._ajustes.aplicar(config)
        self._config = config
        self._ultimo_error = None
        self._estado = EstadoHost(corriendo=True)

    def detener(self) -> None:
        try:
            self._cerrar_proceso()
        finally:
            self._ajustes.restaurar()
            self._borrar_carpeta_propia()
            self._activo = None
            self._config = None
            self._ultimo_error = None
            self._estado = EstadoHost()

    def cargar_preset(self, preset: Preset) -> None:
        preset = preset.con_limitador_seguro()  # el techo no depende del preset
        config = self._config_o_error()
        cadena = resolver_cadena(
            preset,
            carpetas_vst3(self._settings),
            self._estado_nam,
            CarpetasDeArchivos(self._settings.models_dir, self._settings.base_dir / "ir"),
            self._catalogo,
        )
        proyecto = self._escribir_proyecto(preset, generar_proyecto(cadena, config))
        anterior = self._activo
        nuevo = _Activo(preset, tuple(cadena), proyecto)
        self._cerrar_proceso()
        try:
            self._arrancar(nuevo)
        except ErrorDeHost:
            self._restaurar(anterior)
            self._limpiar_proyectos(conservar=anterior.proyecto if anterior else None)
            raise
        self._activo = nuevo
        self._ultimo_error = None
        self._limpiar_proyectos(conservar=proyecto)
        self._estado = replace(
            self._estado,
            preset_activo=preset.id,
            bloques_en_bypass=frozenset(b.tipo for b in cadena if not b.activo),
            bypass_total=False,
        )

    def bypass_total(self, en_bypass: bool) -> None:
        self._estado = replace(self._estado, bypass_total=en_bypass)
        if self._activo is None:
            return
        for indice, bloque in enumerate(self._activo.cadena):
            if bloque.tipo is not TipoBloque.LIMITADOR:
                self._aplicar_activo(indice, bloque.tipo)

    def bypass_bloque(self, tipo: TipoBloque, en_bypass: bool) -> None:
        if tipo is TipoBloque.LIMITADOR:
            raise PresetInvalido("El limitador nunca se bypasea: protege los auriculares.")
        indice = self._indice_de(tipo)
        bloques = set(self._estado.bloques_en_bypass)
        bloques.add(tipo) if en_bypass else bloques.discard(tipo)
        self._estado = replace(self._estado, bloques_en_bypass=frozenset(bloques))
        self._aplicar_activo(indice, tipo)

    def estado(self) -> EstadoHost:
        cortes = 0
        if self._cliente is not None:
            self._cliente.vaciar()
            if self._proceso is not None and self._proceso.poll() is not None:
                self._ultimo_error = "Carla se cerró inesperadamente."
            if self._cliente.runtime is not None:
                cortes = self._cliente.runtime.cortes
        return replace(self._estado, cortes=cortes, ultimo_error=self._ultimo_error)

    # --- interno ----------------------------------------------------------------------------

    def _config_o_error(self) -> ConfigAudio:
        if not self._estado.corriendo or self._config is None:
            raise HostNoIniciado("El host no está corriendo: llamá a iniciar antes de cargar.")
        return self._config

    def _indice_de(self, tipo: TipoBloque) -> int:
        if self._activo is None:
            raise PresetInvalido("No hay preset cargado: cargá uno antes de usar el bypass.")
        for indice, bloque in enumerate(self._activo.cadena):
            if bloque.tipo is tipo:
                return indice
        if any(b.tipo is tipo for b in self._activo.preset.bloques):
            raise PresetInvalido(f"El bloque {tipo.value} va dentro de NAM y no se bypasea solo.")
        raise PresetInvalido(f"El preset activo no tiene un bloque {tipo.value}.")

    def _aplicar_activo(self, indice: int, tipo: TipoBloque) -> None:
        en_bypass = self._estado.bypass_total or tipo in self._estado.bloques_en_bypass
        if self._cliente is not None:
            self._cliente.set_active(indice, not en_bypass)

    def _escribir_proyecto(self, preset: Preset, texto: str) -> Path:
        if self._carpeta_proyectos is None:
            self._carpeta_proyectos = Path(tempfile.mkdtemp(prefix="guitarra-rig-carla-"))
            self._carpeta_propia = True
        self._carpeta_proyectos.mkdir(parents=True, exist_ok=True)
        ruta = self._carpeta_proyectos / f"{preset.id}-{next(self._numero_de_proyecto)}.carxp"
        ruta.write_text(texto, encoding="utf-8")
        return ruta

    def _limpiar_proyectos(self, conservar: Path | None) -> None:
        if self._carpeta_proyectos is None:
            return
        for viejo in self._carpeta_proyectos.glob("*.carxp"):
            if viejo != conservar:
                viejo.unlink(missing_ok=True)

    def _borrar_carpeta_propia(self) -> None:
        if self._carpeta_propia and self._carpeta_proyectos is not None:
            shutil.rmtree(self._carpeta_proyectos, ignore_errors=True)
            self._carpeta_proyectos = None
            self._carpeta_propia = False

    def _arrancar(self, activo: _Activo) -> None:
        """Lanza Carla con el proyecto. Si falla, deja todo cerrado y sube un ErrorDeHost."""
        try:
            exe = buscar_ejecutable(self._settings)
            self._preparar_puerto(exe)
            self._proceso = self._lanzar([str(exe), "--no-gui", str(activo.proyecto)])
            self._cliente = self._crear_cliente()
            self._esperar_respuesta()
            self._fijar_estado_inicial(activo.cadena)
        except (ErrorDeHost, OSError) as exc:
            self._cerrar_proceso()
            if isinstance(exc, ErrorDeHost):
                self._ultimo_error = str(exc)
                raise
            self._ultimo_error = f"No se pudo lanzar o controlar Carla: {exc}"
            raise ErrorDeHost(self._ultimo_error) from exc

    def _esperar_respuesta(self) -> None:
        limite = self._reloj() + ESPERA_ARRANQUE_S
        while self._reloj() < limite:
            self._verificar_vivo("Carla se cerró al arrancar. ¿El driver ASIO está libre?")
            self._cliente.registrar()
            self._dormir(PAUSA_SONDEO_S)
            if self._cliente.vaciar() > 0:
                # La respuesta tiene que venir del proceso lanzado y no de uno ajeno en el puerto.
                self._verificar_vivo("Carla se cerró justo después de arrancar.")
                return
        raise ErrorDeHost(
            f"Carla no respondió por OSC en {ESPERA_ARRANQUE_S:.0f} s. "
            f"¿El driver ASIO abre? ¿Otro programa usa el puerto UDP {PUERTO_OSC_UDP}?"
        )

    def _verificar_vivo(self, mensaje: str) -> None:
        if self._proceso is not None and self._proceso.poll() is not None:
            raise ErrorDeHost(mensaje)

    def _fijar_estado_inicial(self, cadena: tuple[BloqueEnCadena, ...]) -> None:
        for indice, bloque in enumerate(cadena):
            for parametro, valor in bloque.parametros:
                self._cliente.set_parametro(indice, parametro, valor)
            if not bloque.activo:
                self._cliente.set_active(indice, False)

    def _restaurar(self, anterior: _Activo | None) -> None:
        """Relanza el preset anterior para no dejar al usuario sin sonido."""
        if anterior is None:
            return
        error_del_intento = self._ultimo_error
        try:
            self._arrancar(anterior)
        except ErrorDeHost as exc:
            self._activo = None
            self._estado = EstadoHost(corriendo=False)
            self._ultimo_error = (
                f"{error_del_intento} Además no se pudo restaurar el preset anterior: {exc}"
            )
            return
        self._ultimo_error = None
        for indice, bloque in enumerate(anterior.cadena):
            if bloque.tipo is not TipoBloque.LIMITADOR:
                self._aplicar_activo(indice, bloque.tipo)

    def _cerrar_proceso(self) -> None:
        if self._cliente is not None:
            try:
                self._cliente.desregistrar()
            except ErrorDeHost:
                pass
            self._cliente.cerrar()
            self._cliente = None
        proceso, self._proceso = self._proceso, None
        if proceso is None:
            return
        if proceso.poll() is not None:
            _cerrar_job(proceso)
            return
        proceso.terminate()
        try:
            self._esperar_cierre(proceso)
        finally:
            _cerrar_job(proceso)

    @staticmethod
    def _esperar_cierre(proceso: Proceso) -> None:
        try:
            proceso.wait(timeout=ESPERA_CIERRE_S)
        except subprocess.TimeoutExpired:
            proceso.kill()
            try:
                proceso.wait(timeout=ESPERA_CIERRE_S)
            except subprocess.TimeoutExpired as exc:
                raise ErrorDeHost(
                    "Carla no se cerró ni después de matarlo: revisá el Administrador de tareas."
                ) from exc

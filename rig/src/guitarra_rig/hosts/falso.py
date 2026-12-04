"""Host en memoria que cumple RigHost (con su semántica): para tests de la API del Rig y la 4b."""

from collections.abc import Collection
from dataclasses import replace

from guitarra_rig.errores import (
    DriverNoDisponible,
    ErrorDeHost,
    HostNoIniciado,
    PluginNoEncontrado,
    PresetInvalido,
)
from guitarra_rig.hosts.contrato import ConfigAudio, EstadoHost
from guitarra_rig.presets.esquema import Preset, TipoBloque


class HostFalso:
    """`drivers_disponibles` y `plugins_disponibles` (None = todos) simulan fallos de entorno."""

    def __init__(
        self,
        drivers_disponibles: Collection[str] | None = None,
        plugins_disponibles: Collection[str] | None = None,
    ) -> None:
        self._drivers = drivers_disponibles
        self._plugins = plugins_disponibles
        self._estado = EstadoHost()
        self.config: ConfigAudio | None = None
        self.preset: Preset | None = None

    @property
    def limitador_activo(self) -> bool:
        """El limitador siempre procesa, incluso con bypass total."""
        return self._estado.corriendo

    def iniciar(self, config: ConfigAudio) -> None:
        if self._estado.corriendo:
            raise ErrorDeHost("El host ya está iniciado.")
        if self._drivers is not None and config.driver not in self._drivers:
            raise DriverNoDisponible(f"El driver ASIO {config.driver!r} no está disponible.")
        self.config = config
        self._estado = replace(self._estado, corriendo=True)

    def detener(self) -> None:
        self.preset = None
        self._estado = EstadoHost()

    def cargar_preset(self, preset: Preset) -> None:
        if not self._estado.corriendo:
            raise HostNoIniciado("El host no está corriendo: llamá a iniciar antes de cargar.")
        self._verificar_plugins(preset)
        self.preset = preset
        inactivos = frozenset(b.tipo for b in preset.bloques if not b.activo)
        self._estado = replace(
            self._estado,
            preset_activo=preset.id,
            bloques_en_bypass=inactivos,
            bypass_total=False,
        )

    def bypass_total(self, en_bypass: bool) -> None:
        self._estado = replace(self._estado, bypass_total=en_bypass)

    def bypass_bloque(self, tipo: TipoBloque, en_bypass: bool) -> None:
        if tipo is TipoBloque.LIMITADOR:
            raise PresetInvalido("El limitador nunca se bypasea: protege los auriculares.")
        if self.preset is None or all(b.tipo is not tipo for b in self.preset.bloques):
            raise PresetInvalido(f"El preset activo no tiene un bloque {tipo.value}.")
        bloques = set(self._estado.bloques_en_bypass)
        if en_bypass:
            bloques.add(tipo)
        else:
            bloques.discard(tipo)
        self._estado = replace(self._estado, bloques_en_bypass=frozenset(bloques))

    def estado(self) -> EstadoHost:
        return self._estado

    def _verificar_plugins(self, preset: Preset) -> None:
        if self._plugins is None:
            return
        faltan = sorted({b.plugin for b in preset.bloques} - set(self._plugins))
        if faltan:
            raise PluginNoEncontrado(f"Faltan plugins: {', '.join(faltan)}.")

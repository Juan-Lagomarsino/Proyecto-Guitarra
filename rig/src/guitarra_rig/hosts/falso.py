"""Host en memoria que cumple RigHost: para tests de la API del Rig y de la 4b."""

from dataclasses import replace

from guitarra_rig.hosts.contrato import ConfigAudio, ErrorDeHost, EstadoHost
from guitarra_rig.presets.esquema import Preset, TipoBloque


class HostFalso:
    def __init__(self) -> None:
        self._estado = EstadoHost()
        self.config: ConfigAudio | None = None
        self.preset: Preset | None = None

    def iniciar(self, config: ConfigAudio) -> None:
        self.config = config
        self._estado = replace(self._estado, corriendo=True)

    def detener(self) -> None:
        self._estado = replace(self._estado, corriendo=False)

    def cargar_preset(self, preset: Preset) -> None:
        if not self._estado.corriendo:
            raise ErrorDeHost("El host no está corriendo: llamá a iniciar antes de cargar.")
        self.preset = preset
        self._estado = replace(self._estado, preset_activo=preset.id, bloques_en_bypass=frozenset())

    def bypass_total(self, activo: bool) -> None:
        self._estado = replace(self._estado, bypass_total=activo)

    def bypass_bloque(self, tipo: TipoBloque, activo: bool) -> None:
        bloques = set(self._estado.bloques_en_bypass)
        bloques.add(tipo) if activo else bloques.discard(tipo)
        self._estado = replace(self._estado, bloques_en_bypass=frozenset(bloques))

    def estado(self) -> EstadoHost:
        return self._estado

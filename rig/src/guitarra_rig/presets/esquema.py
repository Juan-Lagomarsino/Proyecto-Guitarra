"""Esquema del preset del Rig (JSON). Solo datos y validación: sin lógica de audio.

Criterio de IR: un preset con bloque `amp` necesita IR. Vale cualquiera de las dos vías:
un bloque `ir` en la cadena o `ir_caja` (archivo de IR). NAM trae un cargador de IR integrado,
así que `ir_caja` sola alcanza: el host la carga en ese cargador.
"""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from guitarra_rig.presets.limitador import ValorParametro, error_de_limitador, parametros_seguros


class TipoBloque(StrEnum):
    """Tipos de bloque, declarados en el orden fijo de la cadena (docs/PLAN.md)."""

    GATE = "gate"
    COMPRESOR = "compresor"
    DRIVE = "drive"
    AMP = "amp"
    IR = "ir"
    MODULACION = "modulacion"
    DELAY = "delay"
    REVERB = "reverb"
    VOLUMEN = "volumen"
    LIMITADOR = "limitador"


ORDEN_DE_BLOQUES: tuple[TipoBloque, ...] = tuple(TipoBloque)

PLUGIN_NAM = "nam"


class Bloque(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tipo: TipoBloque
    plugin: str = Field(min_length=1)
    parametros: dict[str, ValorParametro] = Field(default_factory=dict)
    activo: bool = True


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Slug: minúsculas y dígitos separados por guiones simples (p. ej. "clean-chorus").
    id: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
    nombre: str = Field(min_length=1)
    estilo: str = Field(min_length=1)
    bloques: list[Bloque]
    modelo_nam: str | None = Field(default=None, min_length=1)  # relativo a la carpeta de modelos
    ir_caja: str | None = Field(default=None, min_length=1)  # relativo a la carpeta de IR
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validar_cadena(self) -> Self:
        tipos = [b.tipo for b in self.bloques]
        self._validar_sin_repetidos(tipos)
        self._validar_orden(tipos)
        self._validar_limitador(tipos)
        self._validar_limitador_activo()
        self._validar_limitador_seguro()
        self._validar_amp(tipos)
        return self

    @staticmethod
    def _validar_sin_repetidos(tipos: list[TipoBloque]) -> None:
        repetidos = sorted({t.value for t in tipos if tipos.count(t) > 1})
        if repetidos:
            raise ValueError(f"Tipos de bloque repetidos: {', '.join(repetidos)}.")

    @staticmethod
    def _validar_orden(tipos: list[TipoBloque]) -> None:
        posiciones = [ORDEN_DE_BLOQUES.index(t) for t in tipos]
        if posiciones != sorted(posiciones):
            orden = ", ".join(t.value for t in ORDEN_DE_BLOQUES)
            raise ValueError(
                f"Los bloques no respetan el orden fijo de la cadena: {orden} (limitador al final)."
            )

    @staticmethod
    def _validar_limitador(tipos: list[TipoBloque]) -> None:
        # Con el orden ya validado, si existe el limitador es el último.
        if TipoBloque.LIMITADOR not in tipos:
            raise ValueError("El limitador es obligatorio: protege los auriculares.")

    def _validar_limitador_activo(self) -> None:
        if any(b.tipo is TipoBloque.LIMITADOR and not b.activo for b in self.bloques):
            raise ValueError("El limitador no se puede desactivar: protege los auriculares.")

    def _validar_limitador_seguro(self) -> None:
        for bloque in self.bloques:
            if bloque.tipo is TipoBloque.LIMITADOR:
                if error := error_de_limitador(bloque.plugin, bloque.parametros):
                    raise ValueError(error)

    def con_limitador_seguro(self) -> Self:
        """Copia del preset con los parámetros de seguridad del limitador impuestos.

        Los hosts cargan siempre esta copia: el techo no depende de lo que diga el preset."""
        bloques = [
            b.model_copy(
                update={
                    "parametros": {**b.parametros, **parametros_seguros(b.plugin, b.parametros)}
                }
            )
            if b.tipo is TipoBloque.LIMITADOR
            else b
            for b in self.bloques
        ]
        return self.model_copy(update={"bloques": bloques})

    def _validar_amp(self, tipos: list[TipoBloque]) -> None:
        amps = [b for b in self.bloques if b.tipo is TipoBloque.AMP]
        if not amps:
            return
        if any(b.plugin == PLUGIN_NAM for b in amps) and not self.modelo_nam:
            raise ValueError("Un amp con plugin nam necesita modelo_nam.")
        if TipoBloque.IR not in tipos and not self.ir_caja:
            raise ValueError("Un preset con amp necesita IR: agregá un bloque ir o ir_caja.")

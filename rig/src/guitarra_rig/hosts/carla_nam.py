"""Estado del plugin NAM para Carla (modelo e IR fijados sin interfaz gráfica).

Todavía no se pudo verificar: NAM no estaba instalado cuando se escribió el host. Cuando lo esté,
la implementación real arma el chunk del VST3 con el modelo y la IR; hasta entonces falla claro.
"""

from pathlib import Path

from guitarra_rig.errores import PresetInvalido


def estado_nam_sin_verificar(modelo: Path, ir: Path | None) -> bytes:
    raise PresetInvalido(
        "Fijar el modelo y el IR de NAM en Carla sin interfaz gráfica está sin verificar: "
        "NAM todavía no se probó con este host."
    )

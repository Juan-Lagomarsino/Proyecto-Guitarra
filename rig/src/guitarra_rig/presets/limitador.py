"""Reglas de seguridad del limitador: el techo no depende de lo que diga el preset.

Dominio puro (sin audio ni hosts). El esquema rechaza los presets que intentan saltearse el
techo y los hosts imponen siempre `parametros_seguros` por encima de los del preset.
"""

ValorParametro = float | bool | str

TECHO_DBFS = -1.0

# Parámetros que fuerza el Rig por plugin de limitador (nombres snake_case de pedalboard).
_SEGUROS: dict[str, dict[str, ValorParametro]] = {
    "loudmax": {
        "thresh_db": 0.0,
        "output_db": TECHO_DBFS,  # el fader de salida es el techo
        "bypass": False,
        "fader_link": False,
        "isp_detection": True,  # detecta picos entre muestras
    },
    "zam-maximx2": {"threshold_db": TECHO_DBFS},  # el umbral es el techo
}

# Parámetro que fija el techo por plugin, y el que apaga el limitador (si existe).
_CLAVE_DE_TECHO = {"loudmax": "output_db", "zam-maximx2": "threshold_db"}
_CLAVE_DE_BYPASS = {"loudmax": "bypass"}


def parametros_seguros(
    plugin: str, del_preset: dict[str, ValorParametro] | None = None
) -> dict[str, ValorParametro]:
    """Parámetros que impone el Rig. El techo efectivo es min(el del preset, TECHO_DBFS):
    un preset puede bajarlo, nunca subirlo."""
    seguros = dict(_SEGUROS.get(plugin, {}))
    clave = _CLAVE_DE_TECHO.get(plugin)
    pedido = (del_preset or {}).get(clave) if clave else None
    if isinstance(pedido, int | float) and not isinstance(pedido, bool):
        seguros[clave] = min(float(pedido), TECHO_DBFS)
    return seguros


def error_de_limitador(plugin: str, parametros: dict[str, ValorParametro]) -> str | None:
    """Mensaje en castellano si los parámetros apagan el limitador o suben el techo; si no, None."""
    clave_bypass = _CLAVE_DE_BYPASS.get(plugin)
    if clave_bypass and parametros.get(clave_bypass, False):
        return f"El limitador no puede estar en bypass ({clave_bypass}): protege los auriculares."
    clave_techo = _CLAVE_DE_TECHO.get(plugin)
    techo = parametros.get(clave_techo) if clave_techo else None
    if isinstance(techo, int | float) and not isinstance(techo, bool) and techo > TECHO_DBFS:
        return (
            f"El techo del limitador ({clave_techo}={techo:g}) no puede pasar de "
            f"{TECHO_DBFS:g} dBFS: protege los auriculares."
        )
    return None

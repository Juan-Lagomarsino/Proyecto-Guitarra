"""El catálogo versionado tiene que coincidir con lo que pedalboard ve en los VST3 instalados."""

import pytest

from guitarra_rig.config import RigSettings
from guitarra_rig.diagnostico import binario_vst3, buscar_vst3, carpetas_vst3
from guitarra_rig.hosts.carla_parametros import cargar_catalogo, es_interno_de_dpf
from guitarra_rig.hosts.carla_plugins import CATALOGO_CARLA

pedalboard = pytest.importorskip("pedalboard")


def _bundle(plugin_id: str):
    archivo = CATALOGO_CARLA[plugin_id].archivo.lower()
    for bundle in buscar_vst3(carpetas_vst3(RigSettings())):
        if bundle.name.lower() == archivo:
            return bundle
    return None


@pytest.mark.parametrize("plugin_id", sorted(cargar_catalogo()))
def test_el_catalogo_coincide_con_los_parametros_de_pedalboard(plugin_id):
    bundle = _bundle(plugin_id)
    if bundle is None:
        pytest.skip(f"{CATALOGO_CARLA[plugin_id].archivo} no está instalado")
    plugin = pedalboard.load_plugin(str(binario_vst3(bundle)))
    del_catalogo = cargar_catalogo()[plugin_id]
    for clave, datos in del_catalogo.items():
        assert clave in plugin.parameters, f"{plugin_id}: {clave!r} ya no existe en el plugin"
        parametro = plugin.parameters[clave]
        if parametro.type is bool:
            assert (datos["minimo"], datos["maximo"]) == (0.0, 1.0)
        else:
            assert datos["minimo"] == pytest.approx(parametro.min_value, abs=1e-4)
            assert datos["maximo"] == pytest.approx(parametro.max_value, abs=1e-4)
    # Y al revés: nada de sonido quedó sin catalogar salvo lo que el generador omite a propósito.
    faltan = [
        clave
        for clave, parametro in plugin.parameters.items()
        if clave not in del_catalogo
        and parametro.type in (float, bool)
        and not es_interno_de_dpf(clave)
    ]
    assert faltan == [] or faltan == ["divisor"], f"{plugin_id}: sin catalogar {faltan}"


def test_el_catalogo_no_incluye_parametros_internos_de_dpf():
    for plugin_id, parametros in cargar_catalogo().items():
        internos = [clave for clave in parametros if es_interno_de_dpf(clave)]
        assert internos == [], f"{plugin_id}: {internos}"

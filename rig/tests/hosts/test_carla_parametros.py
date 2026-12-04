import json

import pytest

from guitarra_rig.errores import PresetInvalido
from guitarra_rig.hosts.carla_parametros import (
    RUTA_CATALOGO,
    cargar_catalogo,
    nombre_de_parametro,
    resolver_parametros,
)
from guitarra_rig.hosts.carla_plugins import CATALOGO_CARLA
from guitarra_rig.presets.esquema import PLUGIN_NAM

CATALOGO = {
    "zam-gate": {
        "threshold_db": {"indice": 5, "nombre": "Threshold", "minimo": -60.0, "maximo": 0.0},
        "sidechain": {"indice": 7, "nombre": "Sidechain", "minimo": 0.0, "maximo": 1.0},
    }
}


@pytest.mark.parametrize(
    ("nombre", "unidad", "esperado"),
    [
        ("Threshold", "dB", "threshold_db"),
        ("Attack", "ms", "attack_ms"),
        ("Dry / Wet", "", "dry_wet"),
        ("Mode open/shut", "", "mode_open_shut"),
        ("Dry Level", "%", "dry_level"),
        ("Size", "m", "size_m"),
        ("Low Mult", "X", "low_mult_x"),
        ("Compatible with version <= 1.3.1", "", "compatible_with_version_1_3_1"),
        ("Chorus 1", "", "chorus_1"),
    ],
)
def test_nombre_de_parametro_sigue_la_regla_de_pedalboard(nombre, unidad, esperado):
    assert nombre_de_parametro(nombre, unidad) == esperado


def test_valor_real_se_resuelve_a_indice_y_valor_normalizado_para_carla():
    ((indice, normalizado),) = resolver_parametros("zam-gate", {"threshold_db": -45.0}, CATALOGO)
    assert indice == 5
    assert normalizado == pytest.approx(0.25)


def test_los_extremos_del_rango_real_son_cero_y_uno():
    assert resolver_parametros("zam-gate", {"threshold_db": -60.0}, CATALOGO) == ((5, 0.0),)
    assert resolver_parametros("zam-gate", {"threshold_db": 0.0}, CATALOGO) == ((5, 1.0),)


def test_booleano_pasa_a_uno_o_cero():
    assert resolver_parametros("zam-gate", {"sidechain": True}, CATALOGO) == ((7, 1.0),)
    assert resolver_parametros("zam-gate", {"sidechain": False}, CATALOGO) == ((7, 0.0),)


def test_nombre_inexistente_lista_los_disponibles():
    with pytest.raises(PresetInvalido) as error:
        resolver_parametros("zam-gate", {"umbral": 1.0}, CATALOGO)
    mensaje = str(error.value)
    assert "umbral" in mensaje
    assert "threshold_db" in mensaje
    assert "sidechain" in mensaje


def test_valor_fuera_de_rango_se_rechaza_con_el_rango():
    with pytest.raises(PresetInvalido, match="-60"):
        resolver_parametros("zam-gate", {"threshold_db": -90.0}, CATALOGO)


def test_valor_de_texto_se_rechaza():
    with pytest.raises(PresetInvalido, match="número"):
        resolver_parametros("zam-gate", {"threshold_db": "alto"}, CATALOGO)


def test_plugin_sin_catalogo_con_parametros_se_rechaza():
    with pytest.raises(PresetInvalido, match="catálogo"):
        resolver_parametros("zam-delay", {"x": 1.0}, CATALOGO)


def test_plugin_sin_catalogo_sin_parametros_no_molesta():
    assert resolver_parametros("zam-delay", {}, CATALOGO) == ()


def test_el_catalogo_versionado_es_json_valido_y_cubre_los_plugins_conocidos():
    catalogo = cargar_catalogo()
    assert RUTA_CATALOGO.is_file()
    esperados = set(CATALOGO_CARLA) - {PLUGIN_NAM}  # NAM no estaba instalado al generarlo
    assert esperados <= set(catalogo)
    for parametros in catalogo.values():
        for datos in parametros.values():
            assert set(datos) == {"indice", "nombre", "minimo", "maximo"}
            assert datos["minimo"] <= datos["maximo"]


def test_el_catalogo_versionado_tiene_los_nombres_que_ve_pedalboard():
    catalogo = cargar_catalogo()
    assert "threshold_db" in catalogo["zam-gate"]
    assert "threshold_db" in catalogo["zam-maximx2"]
    assert "decay_s" in catalogo["dragonfly-hall"]
    assert "dry_wet" in catalogo["tal-chorus-lx"]


def test_cargar_catalogo_desde_otra_ruta(tmp_path):
    ruta = tmp_path / "c.json"
    ruta.write_text(json.dumps(CATALOGO), encoding="utf-8")
    assert cargar_catalogo(ruta) == CATALOGO

import pytest
from pydantic import ValidationError

from guitarra_rig.presets.esquema import Preset
from guitarra_rig.presets.limitador import (
    TECHO_DBFS,
    error_de_limitador,
    parametros_seguros,
)


def _preset(plugin: str, parametros: dict | None = None, activo: bool = True) -> Preset:
    bloque = {"tipo": "limitador", "plugin": plugin, "parametros": parametros or {}}
    return Preset.model_validate(
        {"id": "p", "nombre": "P", "estilo": "x", "bloques": [{**bloque, "activo": activo}]}
    )


def test_techo_de_seguridad_es_menos_un_dbfs():
    assert TECHO_DBFS == -1.0


def test_parametros_seguros_de_loudmax():
    assert parametros_seguros("loudmax") == {
        "thresh_db": 0.0,
        "output_db": -1.0,
        "bypass": False,
        "fader_link": False,
        "isp_detection": True,
    }


def test_parametros_seguros_de_zam_maximx2():
    assert parametros_seguros("zam-maximx2") == {"threshold_db": -1.0}


def test_plugin_sin_reglas_no_tiene_parametros_seguros():
    assert parametros_seguros("otro") == {}


@pytest.mark.parametrize(
    "plugin,parametros",
    [
        ("loudmax", {"bypass": True}),
        ("loudmax", {"output_db": -0.5}),
        ("loudmax", {"output_db": 0.0}),
        ("zam-maximx2", {"threshold_db": 0.0}),
        ("zam-maximx2", {"threshold_db": -0.9}),
    ],
)
def test_error_de_limitador_rechaza_bypass_y_techo_alto(plugin, parametros):
    assert error_de_limitador(plugin, parametros)


@pytest.mark.parametrize(
    "plugin,parametros",
    [
        ("loudmax", {}),
        ("loudmax", {"output_db": -1.0, "thresh_db": -6.0, "bypass": False}),
        ("loudmax", {"output_db": -6.0}),
        ("zam-maximx2", {"threshold_db": -3.0}),
        ("otro", {"bypass": True}),
    ],
)
def test_error_de_limitador_acepta_techos_seguros(plugin, parametros):
    assert error_de_limitador(plugin, parametros) is None


def test_el_esquema_rechaza_el_bypass_del_limitador_en_castellano():
    with pytest.raises(ValidationError, match="bypass"):
        _preset("loudmax", {"bypass": True})


def test_el_esquema_rechaza_un_techo_por_encima_de_menos_un_dbfs():
    with pytest.raises(ValidationError, match="-1"):
        _preset("loudmax", {"output_db": 0.0})


def test_con_limitador_seguro_impone_los_valores_sobre_los_del_preset():
    preset = _preset("loudmax", {"thresh_db": -10.0, "fader_link": True})
    seguro = preset.con_limitador_seguro()
    assert seguro.bloques[-1].parametros == parametros_seguros("loudmax")


def test_un_techo_mas_bajo_en_el_preset_se_respeta():
    seguro = _preset("loudmax", {"output_db": -6.0}).con_limitador_seguro()
    assert seguro.bloques[-1].parametros["output_db"] == -6.0
    zam = _preset("zam-maximx2", {"threshold_db": -6.0}).con_limitador_seguro()
    assert zam.bloques[-1].parametros == {"threshold_db": -6.0}


def test_el_techo_efectivo_es_el_minimo_entre_preset_y_menos_un_dbfs():
    assert parametros_seguros("loudmax", {"output_db": -6.0})["output_db"] == -6.0
    assert parametros_seguros("loudmax", {"output_db": 0.0})["output_db"] == -1.0
    assert parametros_seguros("loudmax", {})["output_db"] == -1.0


def test_con_limitador_seguro_no_toca_el_original_ni_otros_bloques():
    datos = {
        "id": "p",
        "nombre": "P",
        "estilo": "x",
        "bloques": [
            {"tipo": "gate", "plugin": "zam-gate", "parametros": {"threshold_db": -50.0}},
            {"tipo": "limitador", "plugin": "loudmax", "parametros": {"output_db": -6.0}},
        ],
    }
    preset = Preset.model_validate(datos)
    seguro = preset.con_limitador_seguro()
    assert preset.bloques[-1].parametros == {"output_db": -6.0}
    assert seguro.bloques[0].parametros == {"threshold_db": -50.0}

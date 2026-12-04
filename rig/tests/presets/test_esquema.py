import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from guitarra_rig.errores import ErrorDePreset
from guitarra_rig.presets.cargar import (
    cargar_preset,
    listar_presets,
    resolver_ir,
    resolver_modelo,
)
from guitarra_rig.presets.esquema import Bloque, Preset, TipoBloque

PRUEBA = Path(__file__).parents[2] / "presets" / "prueba"


def _b(tipo: str, plugin: str = "x") -> dict:
    return {"tipo": tipo, "plugin": plugin}


def _preset(bloques: list[dict], **extra) -> dict:
    base = {"id": "p", "nombre": "P", "estilo": "clean", "bloques": bloques}
    return {**base, **extra}


def test_orden_fijo_del_enum():
    assert [t.value for t in TipoBloque] == [
        "gate", "compresor", "drive", "amp", "ir", "modulacion",
        "delay", "reverb", "volumen", "limitador",
    ]  # fmt: skip


def test_solo_limitador_es_valido():
    p = Preset.model_validate(_preset([_b("limitador")]))
    assert p.bloques[0].activo is True
    assert p.bloques[0].parametros == {}


def test_limitador_obligatorio():
    with pytest.raises(ValidationError, match="limitador"):
        Preset.model_validate(_preset([_b("gate")]))


def test_limitador_debe_ser_el_ultimo():
    with pytest.raises(ValidationError, match="orden"):
        Preset.model_validate(_preset([_b("limitador"), _b("gate")]))


def test_orden_incorrecto_rechazado():
    with pytest.raises(ValidationError, match="orden"):
        Preset.model_validate(_preset([_b("delay"), _b("gate"), _b("limitador")]))


def test_tipo_repetido_rechazado():
    with pytest.raises(ValidationError, match="repet"):
        Preset.model_validate(_preset([_b("gate"), _b("gate"), _b("limitador")]))


def test_nam_sin_modelo_rechazado():
    with pytest.raises(ValidationError, match="modelo_nam"):
        Preset.model_validate(_preset([_b("amp", "nam"), _b("ir"), _b("limitador")]))


def test_amp_sin_ir_rechazado():
    with pytest.raises(ValidationError, match="IR"):
        Preset.model_validate(_preset([_b("amp", "nam"), _b("limitador")], modelo_nam="a.nam"))


def test_amp_con_ir_caja_sin_bloque_ir_es_valido():
    p = Preset.model_validate(
        _preset([_b("amp", "nam"), _b("limitador")], modelo_nam="a.nam", ir_caja="c.wav")
    )
    assert p.ir_caja == "c.wav"


def test_amp_con_bloque_ir_sin_ir_caja_es_valido():
    Preset.model_validate(
        _preset([_b("amp", "nam"), _b("ir"), _b("limitador")], modelo_nam="a.nam")
    )


def test_parametros_aceptan_float_bool_str():
    b = Bloque(tipo="gate", plugin="zam-gate", parametros={"a": 1.5, "b": True, "c": "x"})
    assert b.parametros == {"a": 1.5, "b": True, "c": "x"}


def test_tipo_desconocido_rechazado():
    with pytest.raises(ValidationError):
        Bloque(tipo="flanger", plugin="x")


def test_id_debe_ser_slug():
    with pytest.raises(ValidationError, match="id"):
        Preset.model_validate({**_preset([_b("limitador")]), "id": "Con Espacios"})


@pytest.mark.parametrize("nombre", ["clean-chorus", "crunch", "directo"])
def test_presets_de_prueba_son_validos(nombre):
    p = cargar_preset(PRUEBA / f"{nombre}.json")
    assert p.id == nombre
    assert p.bloques[-1].tipo is TipoBloque.LIMITADOR


def test_directo_solo_tiene_limitador():
    p = cargar_preset(PRUEBA / "directo.json")
    assert [b.tipo for b in p.bloques] == [TipoBloque.LIMITADOR]


def test_listar_presets_de_la_carpeta():
    assert [p.id for p in listar_presets(PRUEBA)] == ["clean-chorus", "crunch", "directo"]


def test_listar_informa_cual_archivo_esta_roto(tmp_path):
    (tmp_path / "bueno.json").write_text(json.dumps(_preset([_b("limitador")])), "utf-8")
    (tmp_path / "roto.json").write_text(json.dumps(_preset([_b("gate")])), "utf-8")
    with pytest.raises(ErrorDePreset, match=r"roto\.json"):
        listar_presets(tmp_path)


def test_json_mal_formado_informa_archivo(tmp_path):
    ruta = tmp_path / "malo.json"
    ruta.write_text("{no es json", "utf-8")
    with pytest.raises(ErrorDePreset, match=r"malo\.json"):
        cargar_preset(ruta)


def test_archivo_inexistente(tmp_path):
    with pytest.raises(ErrorDePreset, match="no existe"):
        cargar_preset(tmp_path / "nada.json")


def test_resolver_modelo_e_ir(tmp_path):
    p = Preset.model_validate(
        _preset([_b("amp", "nam"), _b("limitador")], modelo_nam="a.nam", ir_caja="c.wav")
    )
    assert resolver_modelo(p, tmp_path / "m") == (tmp_path / "m" / "a.nam").resolve()
    assert resolver_ir(p, tmp_path / "i") == (tmp_path / "i" / "c.wav").resolve()


def test_resolver_devuelve_none_sin_modelo_ni_ir(tmp_path):
    p = Preset.model_validate(_preset([_b("limitador")]))
    assert resolver_modelo(p, tmp_path) is None
    assert resolver_ir(p, tmp_path) is None


def test_resolver_rechaza_rutas_que_se_escapan_de_la_carpeta(tmp_path):
    p = Preset.model_validate(
        _preset([_b("amp", "nam"), _b("limitador")], modelo_nam="../x.nam", ir_caja="c.wav")
    )
    with pytest.raises(ErrorDePreset, match="carpeta"):
        resolver_modelo(p, tmp_path)


def test_estilo_no_puede_ser_vacio():
    with pytest.raises(ValidationError):
        Preset.model_validate({**_preset([_b("limitador")]), "estilo": ""})


def test_limitador_no_puede_estar_inactivo():
    with pytest.raises(ValidationError, match="limitador"):
        Preset.model_validate(_preset([{"tipo": "limitador", "plugin": "x", "activo": False}]))


def test_resolver_devuelve_la_ruta_resuelta(tmp_path):
    p = Preset.model_validate(
        _preset([_b("amp", "nam"), _b("limitador")], modelo_nam="sub/../a.nam", ir_caja="c.wav")
    )
    assert resolver_modelo(p, tmp_path) == (tmp_path / "a.nam").resolve()


@pytest.mark.parametrize("ruta", ["C:/x.nam", "C:x.nam", "//srv/x.nam", "/x.nam"])
def test_resolver_rechaza_rutas_absolutas(tmp_path, ruta):
    p = Preset.model_validate(
        _preset([_b("amp", "nam"), _b("limitador")], modelo_nam=ruta, ir_caja="c.wav")
    )
    with pytest.raises(ErrorDePreset):
        resolver_modelo(p, tmp_path)


def test_listar_carpeta_inexistente(tmp_path):
    with pytest.raises(ErrorDePreset, match="carpeta"):
        listar_presets(tmp_path / "nada")


def test_listar_carpeta_vacia(tmp_path):
    assert listar_presets(tmp_path) == []


@pytest.mark.parametrize("campo", ["modelo_nam", "ir_caja"])
def test_modelo_e_ir_vacios_rechazados(campo):
    with pytest.raises(ValidationError):
        Preset.model_validate(_preset([_b("limitador")], **{campo: ""}))

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from guitarra_rig.instalacion.catalogo import RUTA_CATALOGO, leer_catalogo

HASH = "a" * 64


def pieza_zip(**cambios):
    base = {
        "id": "zam",
        "nombre": "ZamGate",
        "version": "4.5",
        "url": "https://github.com/zamaudio/zam-plugins/releases/download/4.5/z.zip",
        "sha256": HASH,
        "licencia": "GPL-2.0-or-later",
        "tipo": "zip",
        "archivo": "z.zip",
        "extraer": [{"origen": "zam-plugins-4.5/ZamGate.vst3", "destino": "vst3"}],
    }
    base.update(cambios)
    return base


def escribir(tmp_path: Path, piezas: list[dict]) -> Path:
    ruta = tmp_path / "instaladores.json"
    ruta.write_text(json.dumps({"piezas": piezas}), encoding="utf-8")
    return ruta


def test_lee_una_pieza_valida(tmp_path):
    catalogo = leer_catalogo(escribir(tmp_path, [pieza_zip()]))
    assert [p.id for p in catalogo.piezas] == ["zam"]
    assert catalogo.piezas[0].extraer[0].destino == "vst3"


def test_el_catalogo_del_repo_es_valido():
    catalogo = leer_catalogo(RUTA_CATALOGO)
    ids = {p.id for p in catalogo.piezas}
    assert {"nam", "flexasio", "asio4all", "carla"} <= ids


def test_el_catalogo_del_repo_solo_usa_https():
    assert all(p.url.startswith("https://") for p in leer_catalogo(RUTA_CATALOGO).piezas)


def test_rechaza_hash_mal_formado(tmp_path):
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza_zip(sha256="xyz")]))


def test_rechaza_pieza_descargable_sin_hash(tmp_path):
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza_zip(sha256=None)]))


def test_rechaza_zip_sin_nada_que_extraer(tmp_path):
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza_zip(extraer=[])]))


def test_rechaza_instalador_sin_comprobacion(tmp_path):
    pieza = pieza_zip(tipo="instalador", extraer=[])
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza]))


def test_rechaza_url_que_no_es_https(tmp_path):
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza_zip(url="http://sitio/z.zip")]))


def test_rechaza_ids_repetidos(tmp_path):
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza_zip(), pieza_zip()]))


def test_rechaza_destino_desconocido(tmp_path):
    pieza = pieza_zip(extraer=[{"origen": "x", "destino": "c:/windows"}])
    with pytest.raises(ValidationError):
        leer_catalogo(escribir(tmp_path, [pieza]))


def test_pieza_manual_no_lleva_hash_ni_archivo(tmp_path):
    manual = {
        "id": "asio4all",
        "nombre": "ASIO4ALL",
        "version": "2.16",
        "url": "https://www.asio4all.org/",
        "licencia": "Freeware",
        "tipo": "manual",
        "comprobacion": {"tipo": "registro_asio", "valor": "ASIO4ALL v2"},
    }
    catalogo = leer_catalogo(escribir(tmp_path, [manual]))
    assert catalogo.piezas[0].sha256 is None

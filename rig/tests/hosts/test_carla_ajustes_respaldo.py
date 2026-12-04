import os

from test_carla_ajustes import CONFIG, RegistroFalso

from guitarra_rig.hosts.carla_ajustes import AjustesDeCarla


def test_el_respaldo_se_escribe_con_un_temporal_en_la_misma_carpeta_y_os_replace(
    tmp_path, monkeypatch
):
    reemplazos = []
    original = os.replace

    def espia(origen, destino):
        reemplazos.append((origen, destino))
        original(origen, destino)

    monkeypatch.setattr(os, "replace", espia)
    respaldo = tmp_path / "carla" / "previos.json"
    AjustesDeCarla(RegistroFalso(), respaldo).aplicar(CONFIG)
    assert len(reemplazos) == 1
    origen, destino = reemplazos[0]
    assert destino == respaldo
    assert os.fspath(origen) != os.fspath(destino)
    assert os.path.dirname(origen) == os.path.dirname(destino)
    assert [p.name for p in respaldo.parent.iterdir()] == ["previos.json"]


def test_un_respaldo_json_invalido_se_renombra_y_avisa_sin_lanzar(tmp_path):
    respaldo = tmp_path / "previos.json"
    respaldo.write_text("{ esto no es json", encoding="utf-8")
    registro = RegistroFalso({"Engine/AudioDriver": "ASIO"})
    avisos: list[str] = []
    AjustesDeCarla(registro, respaldo, avisar=avisos.append).restaurar()
    assert not respaldo.exists()
    assert (tmp_path / "previos.json.corrupto").read_text(encoding="utf-8").startswith("{ esto")
    assert len(avisos) == 1
    assert "dañado" in avisos[0]
    assert "previos.json.corrupto" in avisos[0]
    assert registro.valores == {"Engine/AudioDriver": "ASIO"}


def test_un_respaldo_que_no_es_un_objeto_tambien_se_trata_como_corrupto(tmp_path):
    respaldo = tmp_path / "previos.json"
    respaldo.write_text("[1, 2]", encoding="utf-8")
    avisos: list[str] = []
    AjustesDeCarla(RegistroFalso(), respaldo, avisar=avisos.append).restaurar()
    assert (tmp_path / "previos.json.corrupto").exists()
    assert avisos

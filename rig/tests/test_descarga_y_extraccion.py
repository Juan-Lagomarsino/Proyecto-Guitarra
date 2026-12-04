import zipfile

import pytest

from guitarra_rig.instalacion.descarga import DescargaFallida, descargar_verificado
from guitarra_rig.instalacion.extraccion import extraer_zip
from guitarra_rig.instalacion.hashes import sha256_de


def test_descarga_y_verifica_el_hash(tmp_path):
    origen = tmp_path / "origen.bin"
    origen.write_bytes(b"datos")
    destino = tmp_path / "salida" / "copia.bin"
    descargar_verificado(origen.as_uri(), destino, sha256_de(origen))
    assert destino.read_bytes() == b"datos"
    assert not destino.with_name("copia.bin.part").exists()


def test_descarga_con_hash_incorrecto_no_deja_el_archivo(tmp_path):
    origen = tmp_path / "origen.bin"
    origen.write_bytes(b"datos")
    destino = tmp_path / "copia.bin"
    with pytest.raises(DescargaFallida, match="SHA-256"):
        descargar_verificado(origen.as_uri(), destino, "0" * 64)
    assert not destino.exists()
    assert not destino.with_name("copia.bin.part").exists()


def test_descarga_de_url_inexistente_falla_con_mensaje(tmp_path):
    with pytest.raises(DescargaFallida):
        descargar_verificado((tmp_path / "no.bin").as_uri(), tmp_path / "x.bin", "0" * 64)


def hacer_zip(ruta, entradas):
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, contenido in entradas.items():
            z.writestr(nombre, contenido)
    return ruta


def test_extrae_solo_el_prefijo_pedido(tmp_path):
    z = hacer_zip(
        tmp_path / "a.zip",
        {
            "raiz/ZamGate.vst3/Contents/x86_64-win/ZamGate.vst3": "dll",
            "raiz/ZamDelay.vst3/Contents/x86_64-win/ZamDelay.vst3": "otra",
            "raiz/ZamGate.vst3.lv2/x": "no",
        },
    )
    destino = tmp_path / "vst3"
    extraer_zip(z, "raiz/ZamGate.vst3", destino)
    assert (destino / "ZamGate.vst3/Contents/x86_64-win/ZamGate.vst3").read_text() == "dll"
    assert not (destino / "ZamDelay.vst3").exists()
    assert not (destino / "ZamGate.vst3.lv2").exists()


def test_extraccion_no_deja_carpeta_temporal(tmp_path):
    z = hacer_zip(tmp_path / "a.zip", {"raiz/P.vst3/f": "x"})
    extraer_zip(z, "raiz/P.vst3", tmp_path / "vst3")
    assert sorted(p.name for p in (tmp_path / "vst3").iterdir()) == ["P.vst3"]


def test_reextraer_reemplaza_lo_anterior(tmp_path):
    destino = tmp_path / "vst3"
    extraer_zip(hacer_zip(tmp_path / "a.zip", {"r/P.vst3/viejo": "1"}), "r/P.vst3", destino)
    extraer_zip(hacer_zip(tmp_path / "b.zip", {"r/P.vst3/nuevo": "2"}), "r/P.vst3", destino)
    assert not (destino / "P.vst3/viejo").exists()
    assert (destino / "P.vst3/nuevo").exists()


def test_rechaza_rutas_que_se_escapan_del_destino(tmp_path):
    z = hacer_zip(tmp_path / "mala.zip", {"raiz/P.vst3/../../../afuera.txt": "x"})
    with pytest.raises(ValueError, match="fuera"):
        extraer_zip(z, "raiz/P.vst3", tmp_path / "vst3")
    assert not (tmp_path / "afuera.txt").exists()


def test_prefijo_ausente_falla(tmp_path):
    z = hacer_zip(tmp_path / "a.zip", {"raiz/otro/f": "x"})
    with pytest.raises(ValueError, match="no está"):
        extraer_zip(z, "raiz/P.vst3", tmp_path / "vst3")


def test_escribe_la_marca_dentro_de_la_carpeta_extraida(tmp_path):
    z = hacer_zip(tmp_path / "a.zip", {"r/P.vst3/f": "x"})
    final = extraer_zip(z, "r/P.vst3", tmp_path / "vst3", marca="1.0\nabc")
    assert (final / ".version").read_text(encoding="utf-8") == "1.0\nabc"


def test_zip_corrupto_falla_y_no_deja_restos(tmp_path):
    malo = tmp_path / "malo.zip"
    malo.write_bytes(b"no es un zip")
    with pytest.raises(zipfile.BadZipFile):
        extraer_zip(malo, "r/P.vst3", tmp_path / "vst3")
    assert list((tmp_path / "vst3").iterdir()) == []


def test_un_vst3_de_un_solo_archivo_se_envuelve_en_un_bundle(tmp_path):
    z = hacer_zip(tmp_path / "a.zip", {"LoudMax.vst3": "dll", "README.txt": "x"})
    final = extraer_zip(z, "LoudMax.vst3", tmp_path / "vst3", marca="1.47")
    assert (final / "Contents/x86_64-win/LoudMax.vst3").read_text() == "dll"
    assert (final / ".version").read_text(encoding="utf-8") == "1.47"
    assert not (tmp_path / "vst3/README.txt").exists()


def test_vst3_suelto_reextraido_reemplaza_el_bundle_anterior(tmp_path):
    destino = tmp_path / "vst3"
    extraer_zip(hacer_zip(tmp_path / "a.zip", {"L.vst3": "viejo"}), "L.vst3", destino, marca="1")
    extraer_zip(hacer_zip(tmp_path / "b.zip", {"L.vst3": "nuevo"}), "L.vst3", destino, marca="2")
    assert (destino / "L.vst3/Contents/x86_64-win/L.vst3").read_text() == "nuevo"
    assert (destino / "L.vst3/.version").read_text(encoding="utf-8") == "2"
    assert sorted(p.name for p in destino.iterdir()) == ["L.vst3"]


def test_zip_con_archivo_y_carpeta_del_mismo_nombre_falla_claro_sin_dejar_restos(tmp_path):
    z = hacer_zip(tmp_path / "a.zip", {"L.vst3": "dll", "L.vst3/Contents/x": "otro"})
    with pytest.raises(ValueError, match="ambig"):
        extraer_zip(z, "L.vst3", tmp_path / "vst3")
    assert list((tmp_path / "vst3").iterdir()) == []

import hashlib

from guitarra_rig.instalacion.hashes import sha256_de, verificar_hash


def archivo_falso(tmp_path, contenido=b"contenido de prueba"):
    ruta = tmp_path / "falso.bin"
    ruta.write_bytes(contenido)
    return ruta, hashlib.sha256(contenido).hexdigest()


def test_calcula_el_sha256(tmp_path):
    ruta, esperado = archivo_falso(tmp_path)
    assert sha256_de(ruta) == esperado


def test_hash_de_archivo_grande_por_bloques(tmp_path):
    contenido = b"x" * (3 * 1024 * 1024 + 7)
    ruta, esperado = archivo_falso(tmp_path, contenido)
    assert sha256_de(ruta) == esperado


def test_hash_correcto(tmp_path):
    ruta, esperado = archivo_falso(tmp_path)
    assert verificar_hash(ruta, esperado)


def test_hash_correcto_ignora_mayusculas(tmp_path):
    ruta, esperado = archivo_falso(tmp_path)
    assert verificar_hash(ruta, esperado.upper())


def test_hash_incorrecto(tmp_path):
    ruta, _ = archivo_falso(tmp_path)
    assert not verificar_hash(ruta, "0" * 64)


def test_archivo_inexistente_no_verifica(tmp_path):
    assert not verificar_hash(tmp_path / "no-esta.bin", "0" * 64)

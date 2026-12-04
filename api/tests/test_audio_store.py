"""Almacén de audio en disco: nombres propios, escritura atómica y tope de tamaño."""

import pytest

from guitarra_api.infra.audio_store import AudioStore, AudioTooLargeError


@pytest.fixture
def store(tmp_path):
    return AudioStore(tmp_path / "audio", max_bytes=100)


def upload(store, data: bytes, chunk=7):
    with store.incoming() as incoming:
        for start in range(0, len(data), chunk):
            incoming.write(data[start : start + chunk])
        return incoming


def stored(store, data: bytes, **target):
    with store.incoming() as incoming:
        incoming.write(data)
        return store.commit(incoming, **target)


def test_guarda_con_nombre_propio_y_devuelve_ruta_relativa(store):
    relative = stored(store, b"x" * 30, song_id=7, kind="original", fmt="ogg")
    assert relative == "7/original.ogg"
    assert store.resolve(relative).read_bytes() == b"x" * 30


def test_reemplazar_deja_un_solo_archivo_aunque_cambie_el_formato(store):
    first = stored(store, b"a" * 10, song_id=1, kind="original", fmt="ogg")
    second = stored(store, b"b" * 20, song_id=1, kind="original", fmt="wav")
    assert not store.resolve(first).exists()
    assert store.resolve(second).read_bytes() == b"b" * 20
    assert [p.name for p in store.resolve(second).parent.iterdir()] == ["original.wav"]


def test_no_deja_temporales_si_se_pasa_del_tope(store):
    with pytest.raises(AudioTooLargeError):
        upload(store, b"x" * 101)
    assert list((store.root / ".incoming").iterdir()) == []


def test_acepta_justo_el_tope(store):
    assert upload(store, b"x" * 100).size == 100


def test_no_deja_temporales_si_se_cancela_la_subida(store):
    with pytest.raises(RuntimeError), store.incoming() as incoming:
        incoming.write(b"abc")
        raise RuntimeError("cliente cortó")
    assert list((store.root / ".incoming").iterdir()) == []


def test_resolve_rechaza_rutas_que_salen_de_la_carpeta(store):
    with pytest.raises(ValueError):
        store.resolve("../afuera.ogg")
    with pytest.raises(ValueError):
        store.resolve("/etc/passwd")


def test_vacio_se_reconoce(store):
    assert upload(store, b"").size == 0

"""API de audio: subida del worker, descarga con Range para la UI y kinds en el detalle."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from guitarra_api.config import Settings
from guitarra_api.http.auth import get_api_settings
from guitarra_api.infra.db.models import AudioAsset
from guitarra_api.infra.db.repositories.songs import SongRepository
from guitarra_api.infra.db.session import get_session
from guitarra_api.main import create_app

UI = {"Authorization": "Bearer token-ui"}
WORKER = {"Authorization": "Bearer token-worker"}
DATA = bytes(range(256)) * 4  # 1024 bytes, cada posición distinguible
MAX_MB = 1


@pytest.fixture
def settings(tmp_path):
    return Settings(
        guitar_api_token="token-ui",
        guitar_worker_token="token-worker",
        guitar_audio_dir=tmp_path / "audio",
        guitar_audio_max_mb=MAX_MB,
    )


@pytest.fixture
def client(session, settings):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_api_settings] = lambda: settings
    return TestClient(app)


@pytest.fixture
def song_id(session) -> int:
    created = SongRepository(session).add_song(
        title="Come Together", artist="Beatles", source="search"
    )
    session.commit()
    return created.id


def put(client, song_id, kind="original", data=DATA, content_type="audio/ogg", headers=WORKER):
    return client.put(
        f"/api/v1/songs/{song_id}/audio/{kind}",
        content=data,
        headers={**headers, "Content-Type": content_type},
    )


def get(client, song_id, kind="original", **headers):
    return client.get(f"/api/v1/songs/{song_id}/audio/{kind}", headers={**UI, **headers})


def test_sube_y_baja_el_original(client, song_id):
    uploaded = put(client, song_id)
    assert uploaded.status_code == 201
    assert uploaded.json() == {"kind": "original", "format": "ogg", "size_bytes": len(DATA)}
    downloaded = get(client, song_id)
    assert downloaded.status_code == 200
    assert downloaded.content == DATA
    assert downloaded.headers["content-type"] == "audio/ogg"
    assert downloaded.headers["accept-ranges"] == "bytes"


def test_reemplazar_responde_200_y_deja_una_sola_fila_y_el_contenido_nuevo(
    client, session, song_id
):
    put(client, song_id)
    again = put(client, song_id, data=b"nuevo" * 10, content_type="audio/wav")
    assert again.status_code == 200
    assert again.json()["format"] == "wav"
    body = get(client, song_id)
    assert body.content == b"nuevo" * 10 and body.headers["content-type"] == "audio/wav"
    assert session.scalar(select(func.count()).select_from(AudioAsset)) == 1


@pytest.mark.parametrize(
    ("content_type", "fmt"),
    [
        ("audio/ogg", "ogg"),
        ("audio/mpeg", "mp3"),
        ("audio/mp4", "m4a"),
        ("audio/wav", "wav"),
        ("Audio/OGG; codecs=opus", "ogg"),
    ],
)
def test_guarda_el_formato_segun_el_tipo(client, song_id, content_type, fmt):
    assert put(client, song_id, content_type=content_type).json()["format"] == fmt


def test_kinds_son_independientes(client, song_id):
    put(client, song_id, "original", data=b"o" * 10)
    put(client, song_id, "no_guitar", data=b"n" * 10)
    assert get(client, song_id, "original").content == b"o" * 10
    assert get(client, song_id, "no_guitar").content == b"n" * 10


@pytest.mark.parametrize("content_type", ["video/mp4", "application/octet-stream", "text/plain"])
def test_415_con_tipo_no_soportado(client, song_id, content_type):
    assert put(client, song_id, content_type=content_type).status_code == 415
    assert get(client, song_id).status_code == 404


def test_413_si_se_pasa_del_maximo_y_no_queda_nada(client, song_id, settings):
    too_big = b"x" * (MAX_MB * 1024 * 1024 + 1)
    assert put(client, song_id, data=too_big).status_code == 413
    assert get(client, song_id).status_code == 404
    leftovers = [p for p in settings.guitar_audio_dir.rglob("*") if p.is_file()]
    assert leftovers == []


def test_justo_el_maximo_se_acepta(client, song_id):
    assert put(client, song_id, data=b"x" * (MAX_MB * 1024 * 1024)).status_code == 201


def test_413_si_el_error_falla_a_mitad_de_un_reemplazo_conserva_el_audio_anterior(client, song_id):
    put(client, song_id)
    put(client, song_id, data=b"x" * (MAX_MB * 1024 * 1024 + 1))
    assert get(client, song_id).content == DATA


def test_422_con_cuerpo_vacio(client, song_id):
    assert put(client, song_id, data=b"").status_code == 422


def test_subida_exige_el_token_del_worker(client, song_id):
    assert put(client, song_id, headers={}).status_code == 401
    assert put(client, song_id, headers={"Authorization": "Bearer otro"}).status_code == 401
    assert put(client, song_id, headers=UI).status_code == 401
    assert get(client, song_id).status_code == 404  # nada se guardó


def test_descarga_exige_el_token_de_la_ui(client, song_id):
    put(client, song_id)
    url = f"/api/v1/songs/{song_id}/audio/original"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=WORKER).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer otro"}).status_code == 401


def test_404_si_la_cancion_no_existe(client):
    assert put(client, 999).status_code == 404
    assert get(client, 999).status_code == 404


def test_404_si_la_cancion_no_tiene_ese_audio(client, song_id):
    put(client, song_id, "original")
    assert get(client, song_id, "no_guitar").status_code == 404


def test_404_si_la_fila_existe_pero_falta_el_archivo(client, song_id, settings):
    put(client, song_id)
    next(settings.guitar_audio_dir.rglob("original.ogg")).unlink()
    assert get(client, song_id).status_code == 404


def test_kind_desconocido_se_rechaza(client, song_id):
    assert put(client, song_id, "stem").status_code == 422
    assert get(client, song_id, "stem").status_code == 422
    # La ruta normalizada cae en otra ruta (404, o 405 si hay SPA compilada): nunca se acepta.
    assert put(client, song_id, "..%2Fx").status_code in (404, 405, 422)


def test_el_nombre_del_archivo_no_depende_del_cliente(client, song_id, settings):
    client.put(
        f"/api/v1/songs/{song_id}/audio/original",
        content=DATA,
        headers={
            **WORKER,
            "Content-Type": "audio/ogg",
            "Content-Disposition": 'attachment; filename="../../x.ogg"',
        },
    )
    files = sorted(
        p.relative_to(settings.guitar_audio_dir).as_posix()
        for p in settings.guitar_audio_dir.rglob("*")
        if p.is_file()
    )
    assert files == [f"{song_id}/original.ogg"]


# --- Range ---


@pytest.fixture
def uploaded(client, song_id):
    put(client, song_id)
    return song_id


def test_range_desde_el_inicio(client, uploaded):
    response = get(client, uploaded, Range="bytes=0-99")
    assert response.status_code == 206
    assert response.content == DATA[:100]
    assert response.headers["content-range"] == f"bytes 0-99/{len(DATA)}"
    assert response.headers["content-length"] == "100"
    assert response.headers["accept-ranges"] == "bytes"


def test_range_en_el_medio(client, uploaded):
    response = get(client, uploaded, Range="bytes=300-399")
    assert response.status_code == 206
    assert response.content == DATA[300:400]
    assert response.headers["content-range"] == f"bytes 300-399/{len(DATA)}"


def test_range_abierto_hasta_el_final(client, uploaded):
    response = get(client, uploaded, Range="bytes=1000-")
    assert response.status_code == 206
    assert response.content == DATA[1000:]
    assert response.headers["content-range"] == f"bytes 1000-1023/{len(DATA)}"


def test_range_de_los_ultimos_bytes(client, uploaded):
    response = get(client, uploaded, Range="bytes=-24")
    assert response.status_code == 206
    assert response.content == DATA[-24:]


def test_range_con_fin_pasado_del_archivo_se_recorta(client, uploaded):
    response = get(client, uploaded, Range="bytes=1000-5000")
    assert response.status_code == 206
    assert response.content == DATA[1000:]


def test_range_fuera_del_archivo_da_416(client, uploaded):
    response = get(client, uploaded, Range=f"bytes={len(DATA)}-")
    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{len(DATA)}"


@pytest.mark.parametrize("header", ["bytes=abc", "bytes=10-5", "items=0-5", "bytes="])
def test_range_mal_formado_se_rechaza(client, uploaded, header):
    assert get(client, uploaded, Range=header).status_code in (400, 416)


def test_range_exige_token(client, uploaded):
    url = f"/api/v1/songs/{uploaded}/audio/original"
    assert client.get(url, headers={"Range": "bytes=0-9"}).status_code == 401


# --- detalle de la canción ---


def test_el_detalle_informa_los_kinds_disponibles(client, song_id):
    url = f"/api/v1/songs/{song_id}"
    assert client.get(url, headers=UI).json()["audio"] == []
    put(client, song_id, "no_guitar")
    assert client.get(url, headers=UI).json()["audio"] == ["no_guitar"]
    put(client, song_id, "original")
    assert client.get(url, headers=UI).json()["audio"] == ["original", "no_guitar"]

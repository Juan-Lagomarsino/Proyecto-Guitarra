import json
import shutil
import subprocess
import wave
from pathlib import Path

import httpx
import pytest

from conftest import JOB, FakeApi
from guitarra_worker.adapters.ffmpeg import encode_opus
from guitarra_worker.api_client import ApiClient, ApiError, Job
from guitarra_worker.audio_upload import (
    OriginalAudioUploader,
    assign_song_ids,
    backfill,
    known_song_id,
    upload_action,
    write_song_marker,
)
from guitarra_worker.loop import process_job

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


class AudioApi:
    """API falsa de audio: guarda lo recibido; `fail_times` respuestas 503 antes de aceptar."""

    def __init__(self, fail_times=0, status=None):
        self.fail_times = fail_times
        self.status = status
        self.puts = []
        self.separations = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/jobs/separations"):  # --subir-audio también la encola
            self.separations.append(request.read())
            return httpx.Response(200, json={"status": "queued", "job_id": 1})
        assert request.method == "PUT"
        if self.fail_times:
            self.fail_times -= 1
            return httpx.Response(503)
        if self.status:
            return httpx.Response(self.status)
        self.puts.append(
            (
                request.url.path,
                request.headers["content-type"],
                request.headers["authorization"],
                request.read(),
            )
        )
        return httpx.Response(200)


def make_client(api, **kwargs):
    return ApiClient(
        "http://api",
        "tok",
        "w1",
        transport=httpx.MockTransport(api.handler),
        sleep=lambda s: None,
        **kwargs,
    )


def fake_encode(ffmpeg, wav, ogg):
    ogg.write_bytes(b"OggS" + wav.read_bytes())


class OneStep:
    name = "x"
    version = "1"

    def run(self, ctx):
        return {}


@pytest.fixture
def song_dir(tmp_path):
    folder = tmp_path / "abc123"
    folder.mkdir()
    (folder / "original.wav").write_bytes(b"wav-v1")
    return folder


def uploader(api, encode=fake_encode):
    return OriginalAudioUploader(make_client(api), "ffmpeg", encode)


def test_cliente_sube_archivo_crudo_con_token_y_tipo(tmp_path):
    api = AudioApi()
    archivo = tmp_path / "a.ogg"
    archivo.write_bytes(b"OggS-datos")
    make_client(api).upload_audio(3, "original", archivo, "audio/ogg")
    assert api.puts == [
        ("/api/v1/songs/3/audio/original", "audio/ogg", "Bearer tok", b"OggS-datos")
    ]


def test_cliente_reintenta_5xx_y_luego_sube(tmp_path):
    api = AudioApi(fail_times=2)
    archivo = tmp_path / "a.ogg"
    archivo.write_bytes(b"x")
    make_client(api).upload_audio(3, "original", archivo, "audio/ogg")
    assert len(api.puts) == 1


def test_cliente_4xx_falla_sin_reintentar(tmp_path):
    api = AudioApi(fail_times=0, status=413)
    archivo = tmp_path / "a.ogg"
    archivo.write_bytes(b"x")
    with pytest.raises(ApiError, match="413"):
        make_client(api).upload_audio(3, "original", archivo, "audio/ogg")


def test_cliente_reintentos_acotados(tmp_path):
    api = AudioApi(fail_times=99)
    archivo = tmp_path / "a.ogg"
    archivo.write_bytes(b"x")
    with pytest.raises(ApiError):
        make_client(api, retries=2).upload_audio(3, "original", archivo, "audio/ogg")
    assert api.fail_times == 99 - 3


def test_sube_una_vez_y_no_resube_si_no_cambio(song_dir):
    api = AudioApi()
    up = uploader(api)
    assert up.upload(song_dir, 3) is True
    assert up.upload(song_dir, 3) is False
    assert len(api.puts) == 1


def test_resube_si_cambia_el_audio(song_dir):
    api = AudioApi()
    up = uploader(api)
    up.upload(song_dir, 3)
    (song_dir / "original.wav").write_bytes(b"wav-v2-distinto")
    (song_dir / "original.ogg").unlink()
    assert up.upload(song_dir, 3) is True
    assert len(api.puts) == 2


def test_resube_si_cambia_el_song_id(song_dir):
    api = AudioApi()
    up = uploader(api)
    up.upload(song_dir, 3)
    assert up.upload(song_dir, 4) is True


def test_fallo_de_subida_no_deja_marcador_y_se_reintenta_despues(song_dir):
    api = AudioApi(status=500)
    up = uploader(api)
    up.upload_after_result(song_dir, 3, "abc123")  # no lanza
    assert not (song_dir / "original.upload.json").exists()
    api.status = None
    assert up.upload(song_dir, 3) is True


def test_after_result_anota_song_id(song_dir):
    uploader(AudioApi()).upload_after_result(song_dir, 3, "abc123")
    assert json.loads((song_dir / "song.json").read_text()) == {
        "song_id": 3,
        "youtube_id": "abc123",
    }


def test_fallo_de_subida_no_rompe_el_analisis(tmp_path):
    api = FakeApi()
    audio = AudioApi(status=500)
    song_dir = tmp_path / "abc123"
    song_dir.mkdir()
    (song_dir / "original.wav").write_bytes(b"w")
    up = uploader(audio)
    client = ApiClient(
        "http://api", "tok", "w1", transport=httpx.MockTransport(api.handler), sleep=lambda s: None
    )
    sent = process_job(
        client,
        Job.model_validate(JOB),
        [OneStep()],
        lambda outputs: {"sections": []},
        tmp_path,
        30.0,
        lambda j, d: up.upload_after_result(d, j.song_id, j.youtube_id),
    )
    assert sent is True
    assert api.paths("/result") and not api.paths("/fail")
    assert audio.puts == []


def test_subida_ocurre_despues_del_resultado(tmp_path):
    order = []
    api = FakeApi()
    original = api.handler

    def handler(request):
        order.append(request.url.path.rsplit("/", 1)[-1])
        return original(request)

    client = ApiClient(
        "http://api", "tok", "w1", transport=httpx.MockTransport(handler), sleep=lambda s: None
    )
    process_job(
        client,
        Job.model_validate(JOB),
        [OneStep()],
        lambda o: {},
        tmp_path,
        30.0,
        lambda j, d: order.append("subida"),
    )
    assert order.index("result") < order.index("subida")


def test_backfill_sube_lo_que_falta_y_lista_lo_desconocido(tmp_path):
    api = AudioApi()
    conocida = tmp_path / "abc123"
    conocida.mkdir()
    (conocida / "original.wav").write_bytes(b"a")
    write_song_marker(conocida, 3, "abc123")
    desconocida = tmp_path / "zzz"
    desconocida.mkdir()
    (desconocida / "original.wav").write_bytes(b"b")
    (tmp_path / "btc").mkdir()  # carpeta sin original.wav: se ignora
    report = backfill(tmp_path, [upload_action(uploader(api))])
    assert len(api.puts) == 1 and api.puts[0][0] == "/api/v1/songs/3/audio/original"
    assert len(report.done) == 1 and len(report.unknown) == 1 and not report.failed
    assert backfill(tmp_path, [upload_action(uploader(api))]).done  # segunda corrida
    assert len(api.puts) == 1  # sin re-subir


def test_backfill_sigue_tras_un_fallo(tmp_path):
    for name, song_id in (("a", 1), ("b", 2)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "original.wav").write_bytes(name.encode())
        write_song_marker(folder, song_id, name)
    seen = []

    def action(song):
        seen.append(song.song_id)
        if song.song_id == 1:
            raise ApiError("boom")

    report = backfill(tmp_path, [action])
    assert seen == [1, 2] and len(report.failed) == 1 and len(report.done) == 1


def test_song_id_de_carpeta_song_n_y_asignacion_manual(tmp_path):
    folder = tmp_path / "song-12"
    folder.mkdir()
    assert known_song_id(folder) == 12
    otra = tmp_path / "abc"
    otra.mkdir()
    assert known_song_id(otra) is None
    assign_song_ids(tmp_path, {"abc": 9})
    assert known_song_id(otra) == 9
    with pytest.raises(ValueError, match="no-existe"):
        assign_song_ids(tmp_path, {"no-existe": 1})


def decoded_seconds(path: Path) -> float:
    command = [
        FFMPEG,
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "s16le",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-",
    ]
    raw = subprocess.run(command, capture_output=True, check=True).stdout
    return len(raw) / 4 / 48_000


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="hace falta ffmpeg y ffprobe en el PATH")
def test_opus_dura_lo_mismo_que_el_wav_dentro_de_10_ms(tmp_path):
    wav = tmp_path / "t.wav"
    with wave.open(str(wav), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48_000)
        out.writeframes(b"\x10\x20\x30\x40" * 48_000 * 3)  # 3 s
    ogg = tmp_path / "t.ogg"
    encode_opus(FFMPEG, wav, ogg)
    assert abs(decoded_seconds(ogg) - decoded_seconds(wav)) <= 0.010

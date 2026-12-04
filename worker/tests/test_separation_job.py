"""Trabajo `separation` en el worker: cliente HTTP, loop y encolado desde `--subir-audio`."""

import httpx
import numpy as np
import pytest

from conftest import JOB, FakeApi
from guitarra_worker.api_client import ApiClient, ApiError, Job, LeaseLostError
from guitarra_worker.audio_upload import (
    CachedSong,
    backfill,
    request_forced_separations,
    separation_action,
)
from guitarra_worker.config import Settings
from guitarra_worker.domain.stems import SeparatedStems
from guitarra_worker.loop import process_separation_job, run_loop
from guitarra_worker.pipeline.runner import Heartbeat, run_pipeline
from guitarra_worker.pipeline.step import PermanentStepError, RetryableStepError
from guitarra_worker.steps.no_guitar import NoGuitarStep, UploadNoGuitarStep

SEPARATION_JOB = {**JOB, "type": "separation"}


class Step:
    version = "1"

    def __init__(self, name="sep", error=None):
        self.name, self.error, self.ran = name, error, 0

    def run(self, ctx):
        self.ran += 1
        if self.error:
            raise self.error
        return {"ok": True}


@pytest.fixture
def separation_job():
    return Job.model_validate(SEPARATION_JOB)


def test_el_job_sin_tipo_es_un_analisis(job):
    assert job.type == "analyze"


def test_el_job_acepta_el_tipo_separation(separation_job):
    assert separation_job.type == "separation"


# --- cliente --------------------------------------------------------------------------------


def test_pedir_la_separacion_manda_el_song_id_y_devuelve_el_estado(make_client):
    seen = []

    def handler(request):
        seen.append((request.url.path, request.read(), request.headers["authorization"]))
        return httpx.Response(200, json={"status": "queued", "job_id": 9})

    client = ApiClient("http://api", "tok", "w1", transport=httpx.MockTransport(handler))
    assert client.request_separation(5) == "queued"
    assert seen == [("/api/v1/jobs/separations", b'{"song_id":5}', "Bearer tok")]


def test_pedir_la_separacion_forzada_manda_force(make_client):
    seen = []

    def handler(request):
        seen.append(request.read())
        return httpx.Response(200, json={"status": "queued", "job_id": 9})

    client = ApiClient("http://api", "tok", "w1", transport=httpx.MockTransport(handler))
    assert client.request_separation(5, force=True) == "queued"
    assert seen == [b'{"song_id":5,"force":true}']


def test_pedir_la_separacion_con_error_de_la_api_falla(make_client):
    client = ApiClient(
        "http://api",
        "tok",
        "w1",
        transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )
    with pytest.raises(ApiError):
        client.request_separation(5)


def test_cerrar_la_separacion_pega_a_done(make_client):
    api = FakeApi()
    make_client(api).finish_separation(7)
    ((path, body, _),) = api.paths("/done")
    assert path == "/api/v1/jobs/7/done"
    assert body == {"worker_id": "w1"}


def test_cerrar_la_separacion_con_409_es_lease_perdido(make_client):
    client = ApiClient(
        "http://api",
        "tok",
        "w1",
        transport=httpx.MockTransport(lambda request: httpx.Response(409)),
    )
    with pytest.raises(LeaseLostError):
        client.finish_separation(7)


# --- process_separation_job --------------------------------------------------------------------


def test_exito_cierra_con_done_y_no_manda_result(make_client, separation_job, tmp_path):
    api, step = FakeApi(), Step()
    assert process_separation_job(make_client(api), separation_job, [step], tmp_path, 60)
    assert step.ran == 1
    assert len(api.paths("/done")) == 1
    assert not api.paths("/result") and not api.paths("/fail")


@pytest.mark.parametrize(
    ("error", "retryable"),
    [
        (RetryableStepError("red"), True),
        (PermanentStepError("sin demucs"), False),
        (MemoryError("sin RAM"), False),
    ],
)
def test_paso_que_falla_manda_fail_y_no_done(
    make_client, separation_job, tmp_path, error, retryable
):
    api = FakeApi()
    assert not process_separation_job(
        make_client(api), separation_job, [Step(error=error)], tmp_path, 60
    )
    ((_, body, _),) = api.paths("/fail")
    assert body["retryable"] is retryable
    assert not api.paths("/done")


def test_lease_perdido_aborta_sin_done_ni_fail(make_client, separation_job, tmp_path):
    api = FakeApi(heartbeat_status=409)
    assert not process_separation_job(make_client(api), separation_job, [Step()], tmp_path, 60)
    assert not api.paths("/done") and not api.paths("/fail")


# --- run_loop ----------------------------------------------------------------------------------


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, cache_dir=tmp_path / "cache", poll_interval_s=1)


def test_el_loop_manda_cada_tipo_a_su_pipeline(make_client, settings):
    api = FakeApi(jobs=[JOB, SEPARATION_JOB])
    analysis, separation = Step("a"), Step("s")
    after = []

    run_loop(
        make_client(api),
        settings,
        [analysis],
        lambda outputs: {"metadata": {}},
        once=True,
        separation_steps=[separation],
        after_result=lambda job, song_dir: after.append(job.type),
    )
    assert (analysis.ran, separation.ran) == (1, 0)

    run_loop(
        make_client(api),
        settings,
        [analysis],
        lambda outputs: {"metadata": {}},
        once=True,
        separation_steps=[separation],
        after_result=lambda job, song_dir: after.append(job.type),
    )
    assert (analysis.ran, separation.ran) == (1, 1)
    assert after == ["analyze"]  # la subida del original no corre tras una separación
    assert len(api.paths("/result")) == 1 and len(api.paths("/done")) == 1


def test_el_loop_sin_pipeline_de_separacion_devuelve_el_trabajo_a_la_cola(make_client, settings):
    api = FakeApi(jobs=[SEPARATION_JOB])
    run_loop(make_client(api), settings, [Step()], lambda outputs: {}, once=True)
    ((_, body, _),) = api.paths("/fail")
    assert body["retryable"] is True
    assert not api.paths("/done")


# --- --subir-audio: encolar la separación ------------------------------------------------------


class SeparationApi:
    def __init__(self, fail_for=()):
        self.requested, self.forced, self.fail_for = [], [], set(fail_for)

    def request_separation(self, song_id, force=False):
        if song_id in self.fail_for:
            raise ApiError("caída")
        self.requested.append(song_id)
        self.forced.append(force)
        return "queued"


def cache_with_songs(tmp_path, folders):
    for folder, song_id in folders.items():
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "original.wav").write_bytes(b"x")
        (tmp_path / folder / "song.json").write_text(
            f'{{"song_id": {song_id}, "youtube_id": "{folder}"}}', encoding="utf-8"
        )


def test_backfill_encola_la_separacion_de_cada_cancion(tmp_path):
    cache_with_songs(tmp_path, {"aaa": 1, "bbb": 2})
    api = SeparationApi()
    report = backfill(tmp_path, [separation_action(api)])
    assert sorted(api.requested) == [1, 2]
    assert len(report.done) == 2 and not report.failed


def test_backfill_sigue_si_falla_el_encolado_de_una(tmp_path):
    cache_with_songs(tmp_path, {"aaa": 1, "bbb": 2})
    api = SeparationApi(fail_for={1})
    report = backfill(tmp_path, [separation_action(api)])
    assert api.requested == [2]
    assert len(report.failed) == 1 and len(report.done) == 1


def test_reseparar_pide_la_separacion_forzada_solo_de_esas_canciones(tmp_path):
    api = SeparationApi()
    assert request_forced_separations(api, [3, 5], tmp_path) == 0
    assert api.requested == [3, 5] and api.forced == [True, True]


def test_reseparar_informa_el_error_y_sigue(tmp_path):
    api = SeparationApi(fail_for={3})
    assert request_forced_separations(api, [3, 5], tmp_path) == 1
    assert api.requested == [5]


class CountingSeparator:
    def __init__(self):
        self.calls = 0

    def separate(self, wav, progress):
        self.calls += 1
        tracks = {n: np.full((2, 100), 0.1, np.float32) for n in ("drums", "guitar")}
        return SeparatedStems(tracks, 8000)


class CountingUploads:
    def __init__(self):
        self.uploads = 0

    def upload_audio(self, song_id, kind, path, content_type):
        self.uploads += 1


def test_reseparar_borra_la_cache_para_que_demucs_corra_de_nuevo(tmp_path):
    def fake_encode(ffmpeg, wav, ogg):
        ogg.write_bytes(b"ogg")

    separator, uploads = CountingSeparator(), CountingUploads()
    steps = [
        NoGuitarStep(
            separator, "ffmpeg", encode=fake_encode, write_wav=lambda p, a, r: p.write_bytes(b"w")
        ),
        UploadNoGuitarStep(uploads),
    ]
    job = Job.model_validate({"job_id": 1, "song_id": 3, "type": "separation"})
    song_dir = tmp_path / "song-3"
    song_dir.mkdir()
    (song_dir / "original.wav").write_bytes(b"riff")

    def run():
        with Heartbeat(lambda step: None, 60) as hb:
            run_pipeline(steps, job, tmp_path, hb, lambda outputs: outputs)

    run()
    run()  # con la caché intacta no hace nada
    assert (separator.calls, uploads.uploads) == (1, 1)

    request_forced_separations(SeparationApi(), [3], tmp_path)
    assert (song_dir / "original.wav").exists()  # el audio del análisis no se toca
    run()
    assert (separator.calls, uploads.uploads) == (2, 2)


def test_la_accion_ignora_canciones_sin_song_id(tmp_path):
    api = SeparationApi()
    separation_action(api)(CachedSong(tmp_path, None))
    assert api.requested == []

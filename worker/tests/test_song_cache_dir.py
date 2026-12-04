"""Carpeta de caché de una canción: la separación reusa el audio del análisis (F3-T12, bug B1)."""

import pytest

from guitarra_worker.adapters.youtube import VideoInfo
from guitarra_worker.api_client import Job
from guitarra_worker.pipeline.runner import Heartbeat, run_pipeline
from guitarra_worker.pipeline.step import song_cache_dir
from guitarra_worker.steps.download import DownloadStep
from guitarra_worker.steps.source import SourceStep
from test_source_download_steps import FakeSpotify, NoSearchYoutube
from wavs import make_wav


def job_with(job, **changes):
    return Job.model_validate({**job.model_dump(), **changes})


def test_sin_carpetas_previas_usa_el_youtube_id(job, tmp_path):
    assert song_cache_dir(tmp_path, job) == tmp_path / "abc123"


def test_sin_youtube_id_usa_song_id(job, tmp_path):
    assert song_cache_dir(tmp_path, job_with(job, youtube_id=None)) == tmp_path / "song-3"


def test_cache_vieja_por_youtube_id_sigue_sirviendo(job, tmp_path):
    (tmp_path / "abc123").mkdir()
    assert song_cache_dir(tmp_path, job) == tmp_path / "abc123"


def test_cache_vieja_song_id_gana_si_el_trabajo_ya_trae_youtube_id(job, tmp_path):
    make_wav(tmp_path / "song-3" / "original.wav")
    (tmp_path / "abc123").mkdir()  # duplicado que dejó el bug
    assert song_cache_dir(tmp_path, job) == tmp_path / "song-3"


def test_song_json_alcanza_para_que_song_id_gane(job, tmp_path):
    (tmp_path / "song-3").mkdir()
    (tmp_path / "song-3" / "song.json").write_text('{"song_id": 3}', encoding="utf-8")
    assert song_cache_dir(tmp_path, job) == tmp_path / "song-3"


def test_carpeta_song_id_vacia_no_gana_sobre_el_youtube_id(job, tmp_path):
    (tmp_path / "song-3" / "steps").mkdir(parents=True)  # un intento fallido al inicio
    assert song_cache_dir(tmp_path, job) == tmp_path / "abc123"


def test_cache_song_id_sirve_sin_youtube_id(job, tmp_path):
    (tmp_path / "song-3").mkdir()
    assert song_cache_dir(tmp_path, job_with(job, youtube_id=None)) == tmp_path / "song-3"


def test_la_separacion_de_una_cancion_analizada_por_busqueda_usa_el_wav_del_analisis(job, tmp_path):
    analysis_wav = make_wav(
        tmp_path / "song-3" / "original.wav", seconds=10, rate=48_000, channels=2
    )
    youtube = NoSearchYoutube(video=VideoInfo("abc123", "T", "A", 10, None))
    youtube.download_wav = lambda *args, **kwargs: pytest.fail("no debería bajar audio de nuevo")
    separation = job_with(job, type="separation", source="search", title="T", artist="A")
    seen = {}

    class Capture:
        name, version = "capture", "1"

        def run(self, ctx):
            seen["song_dir"] = ctx.song_dir
            seen["wav"] = ctx.outputs["download"]["wav_path"]
            return {}

    steps = [SourceStep(youtube, FakeSpotify()), DownloadStep(youtube), Capture()]
    with Heartbeat(lambda step: None, 60) as hb:
        run_pipeline(steps, separation, tmp_path, hb, lambda outputs: outputs)

    assert seen["song_dir"] == tmp_path / "song-3"
    assert seen["wav"] == str(analysis_wav.resolve())
    assert not (tmp_path / "abc123").exists()

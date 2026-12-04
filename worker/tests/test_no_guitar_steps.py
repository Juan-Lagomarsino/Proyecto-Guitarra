"""Pasos de la separación: mezcla sin guitarra, codificación, subida y caché (todo con falsos)."""

from pathlib import Path

import numpy as np
import pytest

from guitarra_worker.api_client import Job
from guitarra_worker.domain.stems import SeparatedStems
from guitarra_worker.pipeline.runner import Heartbeat, run_pipeline
from guitarra_worker.pipeline.step import PermanentStepError, PipelineContext
from guitarra_worker.steps.no_guitar import (
    OGG_NAME,
    TEMP_WAV_NAME,
    NoGuitarStep,
    UploadNoGuitarStep,
)

RATE = 8000


def make_job(song_id=3) -> Job:
    return Job.model_validate({"job_id": 1, "song_id": song_id, "youtube_id": "abc123"})


class FakeSeparator:
    def __init__(self, tracks=None):
        self.calls = 0
        self.tracks = tracks or {
            "drums": np.full((2, 100), 0.1, np.float32),
            "bass": np.full((2, 100), 0.2, np.float32),
            "guitar": np.full((2, 100), 0.4, np.float32),
        }

    def separate(self, wav, progress):
        self.calls += 1
        progress("separando")
        return SeparatedStems(self.tracks, RATE)


class Recorder:
    """write_wav y encode falsos: guardan lo que reciben y dejan archivos de mentira."""

    def __init__(self):
        self.written = []
        self.encoded = []

    def write_wav(self, path: Path, audio, rate):
        self.written.append((audio.copy(), rate))
        path.write_bytes(b"wav")

    def encode(self, ffmpeg, wav: Path, ogg: Path):
        assert wav.exists(), "el WAV temporal tiene que existir al codificar"
        self.encoded.append((ffmpeg, wav.name, ogg.name))
        ogg.write_bytes(b"ogg-opus")


class FakeApi:
    def __init__(self):
        self.uploads = []

    def upload_audio(self, song_id, kind, path, content_type):
        self.uploads.append((song_id, kind, path.name, content_type, path.read_bytes()))


@pytest.fixture
def song_dir(tmp_path):
    folder = tmp_path / "abc123"
    folder.mkdir()
    (folder / "original.wav").write_bytes(b"riff")
    return folder


def ctx_for(song_dir) -> PipelineContext:
    return PipelineContext(job=make_job(), song_dir=song_dir)


def no_guitar_step(separator, recorder):
    return NoGuitarStep(
        separator, "ffmpeg-falso", encode=recorder.encode, write_wav=recorder.write_wav
    )


def test_el_paso_arma_la_mezcla_sin_guitarra_y_la_codifica(song_dir):
    recorder = Recorder()
    output = no_guitar_step(FakeSeparator(), recorder).run(ctx_for(song_dir))

    ((mix, rate),) = recorder.written
    np.testing.assert_allclose(mix, np.full((2, 100), 0.3, np.float32), atol=1e-6)
    assert rate == RATE
    assert recorder.encoded == [("ffmpeg-falso", TEMP_WAV_NAME, OGG_NAME)]
    assert (song_dir / OGG_NAME).read_bytes() == b"ogg-opus"
    assert output["stems"] == ["bass", "drums", "guitar"]
    assert output["ogg_path"] == str((song_dir / OGG_NAME).resolve())


def test_las_pistas_sueltas_no_se_guardan_y_el_wav_temporal_se_borra(song_dir):
    no_guitar_step(FakeSeparator(), Recorder()).run(ctx_for(song_dir))
    assert sorted(p.name for p in song_dir.iterdir()) == [OGG_NAME, "original.wav"]


def test_si_falla_la_codificacion_no_queda_el_wav_temporal(song_dir):
    recorder = Recorder()

    def broken(ffmpeg, wav, ogg):
        raise PermanentStepError("sin ffmpeg")

    step = NoGuitarStep(FakeSeparator(), None, encode=broken, write_wav=recorder.write_wav)
    with pytest.raises(PermanentStepError):
        step.run(ctx_for(song_dir))
    assert not (song_dir / TEMP_WAV_NAME).exists()


def test_sin_original_en_cache_falla_claro(song_dir):
    (song_dir / "original.wav").unlink()
    with pytest.raises(PermanentStepError, match="original.wav"):
        no_guitar_step(FakeSeparator(), Recorder()).run(ctx_for(song_dir))


def test_el_paso_de_subida_manda_no_guitar_como_ogg(song_dir):
    (song_dir / OGG_NAME).write_bytes(b"ogg-opus")
    api = FakeApi()
    output = UploadNoGuitarStep(api).run(ctx_for(song_dir))
    assert api.uploads == [(3, "no_guitar", OGG_NAME, "audio/ogg", b"ogg-opus")]
    assert output == {"song_id": 3, "size_bytes": 8}


def test_la_subida_sin_el_ogg_falla_claro(song_dir):
    with pytest.raises(PermanentStepError, match="no_guitar.ogg"):
        UploadNoGuitarStep(FakeApi()).run(ctx_for(song_dir))


def test_la_subida_depende_del_song_id_para_la_cache():
    step = UploadNoGuitarStep(FakeApi())
    assert step.cache_token(make_job(3)) != step.cache_token(make_job(4))


class Beats:
    def beat(self, step):
        return None

    def check(self):
        return None


def run(steps, job, cache_dir):
    return run_pipeline(steps, job, cache_dir, Beats(), lambda outputs: outputs)


def test_reintento_reusa_la_cache_y_no_vuelve_a_separar(tmp_path):
    cache = tmp_path / "cache"
    (cache / "abc123").mkdir(parents=True)
    (cache / "abc123" / "original.wav").write_bytes(b"riff")
    separator, recorder, api = FakeSeparator(), Recorder(), FakeApi()
    steps = [no_guitar_step(separator, recorder), UploadNoGuitarStep(api)]

    run(steps, make_job(), cache)
    run(steps, make_job(), cache)

    assert separator.calls == 1
    assert len(api.uploads) == 1


def test_si_cambia_el_song_id_se_vuelve_a_subir_sin_volver_a_separar(tmp_path):
    cache = tmp_path / "cache"
    (cache / "abc123").mkdir(parents=True)
    (cache / "abc123" / "original.wav").write_bytes(b"riff")
    separator, recorder, api = FakeSeparator(), Recorder(), FakeApi()
    steps = [no_guitar_step(separator, recorder), UploadNoGuitarStep(api)]

    run(steps, make_job(3), cache)
    run(steps, make_job(4), cache)

    assert separator.calls == 1
    assert [upload[0] for upload in api.uploads] == [3, 4]


def test_heartbeat_sigue_mandando_mientras_el_paso_largo_corre(tmp_path):
    import threading
    import time

    beats = []
    slow_done = threading.Event()

    class SlowStep:
        name = "separa"
        version = "1"

        def run(self, ctx):
            time.sleep(0.4)  # Demucs: un paso largo que no puede dar el control
            slow_done.set()
            return {}

    with Heartbeat(lambda step: beats.append(step), 0.05) as heartbeat:
        run_pipeline([SlowStep()], make_job(), tmp_path, heartbeat, lambda outputs: outputs)

    assert slow_done.is_set()
    assert beats.count("separa") >= 4  # uno al empezar el paso y varios durante

"""Ronda 1 de F3-T04: --forzar, hook que lanza, timeout de ffmpeg, escrituras y CLI."""

import argparse
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from conftest import JOB, FakeApi
from guitarra_worker.__main__ import parse_assignment, run_audio_backfill
from guitarra_worker.adapters.ffmpeg import encode_opus
from guitarra_worker.api_client import ApiClient, Job
from guitarra_worker.audio_upload import _write_json, assign_song_ids
from guitarra_worker.loop import process_job
from guitarra_worker.pipeline.step import RetryableStepError
from test_audio_upload import AudioApi, OneStep, make_client, song_dir, uploader  # noqa: F401


def test_upload_forzar_ignora_el_marcador(song_dir):  # noqa: F811
    api = AudioApi()
    up = uploader(api)
    up.upload(song_dir, 3)
    assert up.upload(song_dir, 3) is False
    assert up.upload(song_dir, 3, force=True) is True
    assert len(api.puts) == 2


def test_hook_posterior_que_lanza_no_tumba_el_loop(tmp_path):
    client = ApiClient(
        "http://api",
        "tok",
        "w1",
        transport=httpx.MockTransport(FakeApi().handler),
        sleep=lambda s: None,
    )

    def hook(job, carpeta):
        raise RuntimeError("hook roto")

    sent = process_job(
        client, Job.model_validate(JOB), [OneStep()], lambda o: {}, tmp_path, 30.0, hook
    )
    assert sent is True


def test_upload_audio_manda_un_iterador_y_no_bytes(tmp_path):
    seen = []
    client = make_client(AudioApi())
    original_put = client._http.put

    def spy(url, **kwargs):  # MockTransport lee el cuerpo antes del handler: se mira el argumento
        seen.append(kwargs["content"])
        return original_put(url, **kwargs)

    client._http.put = spy
    archivo = tmp_path / "a.ogg"
    archivo.write_bytes(b"x")
    client.upload_audio(3, "original", archivo, "audio/ogg")
    assert not isinstance(seen[0], bytes | str) and iter(seen[0])


def test_assign_song_ids_valida_todo_antes_de_escribir(tmp_path):
    (tmp_path / "abc").mkdir()
    with pytest.raises(ValueError):
        assign_song_ids(tmp_path, {"abc": 1, "no-existe": 2})
    assert not (tmp_path / "abc" / "song.json").exists()


def test_write_json_borra_el_tmp_si_falla(tmp_path):
    with pytest.raises(TypeError):
        _write_json(tmp_path / "m.json", {"x": object()})
    assert list(tmp_path.iterdir()) == []


def test_encode_opus_con_timeout_borra_el_part_y_avisa(tmp_path, monkeypatch):
    wav = tmp_path / "t.wav"
    wav.write_bytes(b"w")
    ogg = tmp_path / "t.ogg"
    (tmp_path / "t.ogg.part").write_bytes(b"medio")

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired("ffmpeg", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RetryableStepError, match="tardó"):
        encode_opus("ffmpeg", wav, ogg)
    assert not (tmp_path / "t.ogg.part").exists() and not ogg.exists()


def test_parse_assignment():
    assert parse_assignment("abc=12") == ("abc", 12)
    for malo in ("abc", "=3", "abc=", "abc=x"):
        with pytest.raises(argparse.ArgumentTypeError):
            parse_assignment(malo)


def test_run_audio_backfill_codigos_de_salida_y_forzar(tmp_path):
    folder = tmp_path / "abc"
    folder.mkdir()
    (folder / "original.wav").write_bytes(b"w")
    (folder / "original.ogg").write_bytes(b"OggS")  # ya codificado: no hace falta ffmpeg
    settings = SimpleNamespace(cache_dir=tmp_path, ffmpeg="ffmpeg")
    api = AudioApi()
    client = make_client(api)
    assert run_audio_backfill(client, settings, {}) == 1  # sin song_id
    assert run_audio_backfill(client, settings, {"nada": 1}) == 2  # carpeta inexistente
    api.status = 500
    assert run_audio_backfill(client, settings, {"abc": 5}) == 1  # falla la subida
    api.status = None
    assert run_audio_backfill(client, settings, {"abc": 5}) == 0
    assert run_audio_backfill(client, settings, {}) == 0
    assert len(api.puts) == 1  # la segunda no re-sube
    assert run_audio_backfill(client, settings, {}, force=True) == 0
    assert len(api.puts) == 2  # --forzar sí
    assert len(api.separations) == 3  # y encola la separación (idempotente en la API) cada vez

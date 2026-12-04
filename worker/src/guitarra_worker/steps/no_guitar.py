"""Pasos de la separación (trabajo `separation`): mezcla "sin guitarra" y su subida.

`no_guitar`: separa `original.wav` con Demucs, suma las pistas menos la guitarra (queda en memoria:
las pistas sueltas nunca se escriben) y la codifica a `no_guitar.ogg` (Ogg Opus 48 kHz 160 kbps,
igual que el original). Salida: `{ogg_path, stems, duration_s, separation_s}`.

`upload_no_guitar`: sube el `.ogg` como `no_guitar`. Su caché depende del `song_id` (la carpeta es
por youtube_id: si la canción se borra y se da de alta de nuevo, hay que volver a subir).
"""

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from guitarra_worker.adapters.demucs import write_wav
from guitarra_worker.adapters.ffmpeg import encode_opus, find_ffmpeg
from guitarra_worker.api_client import Job
from guitarra_worker.domain.stems import GUITAR, SeparatedStems, mix_without
from guitarra_worker.pipeline.step import PermanentStepError, PipelineContext, ProgressCallback

log = logging.getLogger(__name__)

WAV_NAME = "original.wav"
TEMP_WAV_NAME = "no_guitar.tmp.wav"
OGG_NAME = "no_guitar.ogg"
KIND = "no_guitar"
CONTENT_TYPE = "audio/ogg"


class StemSeparator(Protocol):
    def separate(self, wav: Path, progress: ProgressCallback) -> SeparatedStems: ...


class AudioUploader(Protocol):
    def upload_audio(
        self, song_id: int | str, kind: str, path: Path, content_type: str
    ) -> None: ...


class NoGuitarStep:
    name = "no_guitar"
    version = "1"

    def __init__(
        self,
        separator: StemSeparator,
        ffmpeg: str | None,
        encode: Callable[[str, Path, Path], None] = encode_opus,
        write_wav: Callable[[Path, np.ndarray, int], None] = write_wav,
    ) -> None:
        self._separator = separator
        self._ffmpeg = ffmpeg
        self._encode = encode
        self._write_wav = write_wav

    def run(self, ctx: PipelineContext) -> dict[str, Any]:
        wav = ctx.song_dir / WAV_NAME
        if not wav.is_file():
            raise PermanentStepError(f"No encuentro {WAV_NAME} en {ctx.song_dir}")
        ctx.progress("Separando con Demucs")
        started = time.perf_counter()
        stems = self._separator.separate(wav, ctx.progress)
        separation_s = time.perf_counter() - started
        mix = mix_without(stems.tracks, GUITAR)
        ogg = self._encode_mix(ctx, mix, stems.sample_rate)
        log.info("Separación de %s en %.1f s", ctx.song_dir.name, separation_s)
        return {
            "ogg_path": str(ogg.resolve()),
            "stems": sorted(stems.tracks),
            "duration_s": round(mix.shape[1] / stems.sample_rate, 3),
            "separation_s": round(separation_s, 1),
        }

    def _encode_mix(self, ctx: PipelineContext, mix: np.ndarray, sample_rate: int) -> Path:
        temp, ogg = ctx.song_dir / TEMP_WAV_NAME, ctx.song_dir / OGG_NAME
        ctx.progress("Codificando sin guitarra")
        try:
            self._write_wav(temp, mix, sample_rate)
            self._encode(find_ffmpeg(self._ffmpeg), temp, ogg)
        finally:
            temp.unlink(missing_ok=True)
        return ogg


class UploadNoGuitarStep:
    name = "upload_no_guitar"
    version = "1"

    def __init__(self, api: AudioUploader) -> None:
        self._api = api

    def cache_token(self, job: Job) -> str:
        return f"song-{job.song_id}"

    def run(self, ctx: PipelineContext) -> dict[str, Any]:
        ogg = ctx.song_dir / OGG_NAME
        if not ogg.is_file():
            raise PermanentStepError(
                f"Falta {OGG_NAME} en {ctx.song_dir}; borrá steps/{NoGuitarStep.name}.json"
            )
        ctx.progress("Subiendo sin guitarra")
        self._api.upload_audio(ctx.job.song_id, KIND, ogg, CONTENT_TYPE)
        return {"song_id": int(ctx.job.song_id), "size_bytes": ogg.stat().st_size}

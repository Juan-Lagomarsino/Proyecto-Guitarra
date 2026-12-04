"""Subida del audio original a la API (ADR 0015), fuera del pipeline de análisis.

Corre después de `send_result` (el chart no espera al audio) y desde el comando
`--subir-audio` para canciones que ya están en caché. Un fallo acá nunca rompe el análisis:
se loguea y el comando de backfill lo cubre.

Archivos en `song_dir`:
- `song.json`: `{song_id, youtube_id}`. Es de dónde el backfill saca el song_id (el nombre de la
  carpeta no alcanza: va por youtube_id).
- `original.ogg`: el WAV codificado a Opus.
- `original.upload.json`: `{song_id, sha256}` de lo último subido, para no re-subir lo mismo.
"""

import hashlib
import json
import logging
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from guitarra_worker.adapters.ffmpeg import encode_opus, find_ffmpeg
from guitarra_worker.api_client import ApiError
from guitarra_worker.pipeline.step import PermanentStepError, RetryableStepError
from guitarra_worker.steps.no_guitar import OGG_NAME as NO_GUITAR_OGG

log = logging.getLogger(__name__)

WAV_NAME = "original.wav"
OGG_NAME = "original.ogg"
SONG_MARKER = "song.json"
UPLOAD_MARKER = "original.upload.json"
KIND = "original"
CONTENT_TYPE = "audio/ogg"
_SONG_DIR_NAME = re.compile(r"^song-(\d+)$")  # carpetas de Spotify/búsqueda: <cache>/song-<id>


class SeparationApi(Protocol):
    def request_separation(self, song_id: int | str, force: bool = False) -> str: ...


class AudioApi(Protocol):
    def upload_audio(
        self, song_id: int | str, kind: str, path: Path, content_type: str
    ) -> None: ...


@dataclass(frozen=True)
class CachedSong:
    song_dir: Path
    song_id: int | None


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_song_marker(song_dir: Path, song_id: int | str, youtube_id: str | None) -> None:
    song_dir.mkdir(parents=True, exist_ok=True)
    _write_json(song_dir / SONG_MARKER, {"song_id": int(song_id), "youtube_id": youtube_id})


def known_song_id(song_dir: Path) -> int | None:
    marker = _read_json(song_dir / SONG_MARKER).get("song_id")
    if isinstance(marker, int) and not isinstance(marker, bool):
        return marker
    match = _SONG_DIR_NAME.match(song_dir.name)
    return int(match.group(1)) if match else None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class OriginalAudioUploader:
    """Codifica `original.wav` a Ogg Opus y lo sube una sola vez por contenido y canción."""

    def __init__(
        self,
        api: AudioApi,
        ffmpeg: str | None,
        encode: Callable[[str, Path, Path], None] = encode_opus,
    ) -> None:
        self._api = api
        self._ffmpeg = ffmpeg
        self._encode = encode

    def upload(self, song_dir: Path, song_id: int | str, *, force: bool = False) -> bool:
        """True si subió; False si ya estaba subido igual. Lanza ApiError si la subida falla.

        `force` ignora el marcador: sirve si la API perdió el archivo (ADR 0015).
        """
        ogg = self._ensure_ogg(song_dir)
        digest = file_sha256(ogg)
        marker = _read_json(song_dir / UPLOAD_MARKER)
        if not force and marker == {"song_id": int(song_id), "sha256": digest}:
            log.info("Audio de la canción %s ya subido; no se repite", song_id)
            return False
        self._api.upload_audio(song_id, KIND, ogg, CONTENT_TYPE)
        _write_json(song_dir / UPLOAD_MARKER, {"song_id": int(song_id), "sha256": digest})
        log.info("Audio de la canción %s subido (%d bytes)", song_id, ogg.stat().st_size)
        return True

    def _ensure_ogg(self, song_dir: Path) -> Path:
        wav, ogg = song_dir / WAV_NAME, song_dir / OGG_NAME
        if not ogg.exists() or ogg.stat().st_mtime < wav.stat().st_mtime:
            self._encode(find_ffmpeg(self._ffmpeg), wav, ogg)
        return ogg

    def upload_after_result(
        self, song_dir: Path, song_id: int | str, youtube_id: str | None
    ) -> None:
        """Etapa posterior al resultado: deja el song_id anotado y sube. Nunca lanza."""
        try:
            write_song_marker(song_dir, song_id, youtube_id)
            if (song_dir / WAV_NAME).exists():
                self.upload(song_dir, song_id)
        except Exception as exc:  # noqa: BLE001 - el análisis ya terminó bien; se reintenta luego
            log.warning(
                "No se pudo subir el audio de la canción %s (queda para --subir-audio): %s",
                song_id,
                exc,
            )


# Punto de extensión: una acción por canción de la caché. `--subir-audio` aplica la de subida y la
# de encolar la separación al mismo recorrido, sin que `backfill` conozca ninguna.
SongAction = Callable[[CachedSong], None]


def find_cached_songs(cache_dir: Path) -> list[CachedSong]:
    """Carpetas de la caché con `original.wav`, con su song_id si se conoce."""
    if not cache_dir.is_dir():
        return []
    dirs = sorted(d for d in cache_dir.iterdir() if (d / WAV_NAME).is_file())
    return [CachedSong(d, known_song_id(d)) for d in dirs]


def assign_song_ids(cache_dir: Path, assignments: dict[str, int]) -> None:
    """Anota a mano `<carpeta de la caché>=song_id` para canciones sin marcador."""
    for folder in assignments:  # validar todo antes de escribir la primera
        if not (cache_dir / folder).is_dir():
            raise ValueError(f"No existe la carpeta {folder!r} en la caché")
    for folder, song_id in assignments.items():
        youtube_id = None if folder.startswith("song-") else folder
        write_song_marker(cache_dir / folder, song_id, youtube_id)


def song_label(song: CachedSong) -> str:
    cached = _read_json(song.song_dir / "steps" / "source.json").get("output")
    source = cached if isinstance(cached, dict) else {}
    return f"{song.song_dir.name} ({source.get('title') or '?'} - {source.get('artist') or '?'})"


@dataclass
class BackfillReport:
    done: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def backfill(cache_dir: Path, actions: Sequence[SongAction]) -> BackfillReport:
    """Aplica las acciones a cada canción de la caché; sin song_id la lista y sigue."""
    report = BackfillReport()
    for song in find_cached_songs(cache_dir):
        label = song_label(song)
        if song.song_id is None:
            log.warning("%s: no sé su song_id; usá --cancion %s=<id>", label, song.song_dir.name)
            report.unknown.append(label)
            continue
        try:
            for action in actions:
                action(song)
        except (ApiError, RetryableStepError, PermanentStepError, OSError) as exc:
            log.error("%s: falló: %s", label, exc)
            report.failed.append(label)
            continue
        report.done.append(label)
    return report


def upload_action(uploader: OriginalAudioUploader, *, force: bool = False) -> SongAction:
    def action(song: CachedSong) -> None:
        if song.song_id is not None:
            uploader.upload(song.song_dir, song.song_id, force=force)

    return action


SEPARATION_CACHE_FILES = (
    Path("steps") / "no_guitar.json",
    Path("steps") / "upload_no_guitar.json",
    Path(NO_GUITAR_OGG),
)


def clear_separation_cache(song_dir: Path) -> None:
    """Borra lo cacheado de la separación (no el `original.wav`), para que se rehaga entera."""
    for relative in SEPARATION_CACHE_FILES:
        (song_dir / relative).unlink(missing_ok=True)


def request_forced_separations(api: SeparationApi, song_ids: Sequence[int], cache_dir: Path) -> int:
    """Rehace la separación de esas canciones aunque ya tengan `no_guitar`.

    Borra primero la caché de la separación de su carpeta (si no, los pasos se saltarían y se
    volvería a subir el mismo audio) y después re-encola con `force`. Devuelve cuántas fallaron.
    """
    folders = {song.song_id: song.song_dir for song in find_cached_songs(cache_dir)}
    failed = 0
    for song_id in song_ids:
        try:
            if song_id in folders:
                clear_separation_cache(folders[song_id])
            status = api.request_separation(song_id, force=True)
        except (ApiError, OSError) as exc:
            log.error("Canción %s: no se pudo rehacer la separación: %s", song_id, exc)
            failed += 1
        else:
            log.info("Separación forzada de la canción %s: %s", song_id, status)
    return failed


def separation_action(api: SeparationApi) -> SongAction:
    """Pide a la API que encole la separación (ella decide si ya está hecha o en curso)."""

    def action(song: CachedSong) -> None:
        if song.song_id is not None:
            status = api.request_separation(song.song_id)
            log.info("Separación de %s: %s", song.song_dir.name, status)

    return action

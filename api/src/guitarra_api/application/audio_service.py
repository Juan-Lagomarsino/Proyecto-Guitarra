"""Casos de uso del audio de una canción: guardar lo que sube el worker y servirlo a la UI."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from guitarra_api.application.song_service import SongNotFoundError
from guitarra_api.domain.audio import CONTENT_TYPE_BY_FORMAT, format_for_content_type
from guitarra_api.infra.audio_store import AudioStore, IncomingAudio
from guitarra_api.infra.db.repositories.audio import AudioRepository
from guitarra_api.infra.db.repositories.songs import SongRepository


class AudioNotFoundError(Exception):
    def __init__(self, song_id: int, kind: str) -> None:
        super().__init__(f"La canción {song_id} no tiene audio {kind}")


class EmptyAudioError(Exception):
    def __init__(self) -> None:
        super().__init__("El audio llegó vacío")


@dataclass(frozen=True)
class StoredAudio:
    kind: str
    format: str
    size_bytes: int
    created: bool


@dataclass(frozen=True)
class AudioFile:
    path: Path
    media_type: str


class AudioService:
    def __init__(self, session: Session, store: AudioStore) -> None:
        self._session = session
        self._store = store
        self._songs = SongRepository(session)
        self._assets = AudioRepository(session)

    def prepare_upload(self, song_id: int, content_type: str | None) -> str:
        """Valida canción y tipo antes de leer el cuerpo; devuelve el formato a guardar.

        Raises: SongNotFoundError, UnsupportedAudioTypeError.
        """
        self._require_song(song_id)
        return format_for_content_type(content_type)

    def save(self, song_id: int, kind: str, fmt: str, upload: IncomingAudio) -> StoredAudio:
        """Deja el temporal como el audio vigente de ese tipo (reemplaza el anterior).

        Raises: EmptyAudioError, SongNotFoundError.
        """
        if upload.size == 0:
            raise EmptyAudioError
        self._require_song(song_id)
        path = self._store.commit(upload, song_id=song_id, kind=kind, fmt=fmt)
        created = self._assets.upsert(song_id, kind, path, fmt)
        self._session.commit()
        return StoredAudio(kind, fmt, upload.size, created)

    def open(self, song_id: int, kind: str) -> AudioFile:
        """Raises: SongNotFoundError, AudioNotFoundError (sin fila o sin archivo en disco)."""
        self._require_song(song_id)
        asset = self._assets.get(song_id, kind)
        if asset is None:
            raise AudioNotFoundError(song_id, kind)
        path = self._store.resolve(asset.path)
        if not path.is_file():
            raise AudioNotFoundError(song_id, kind)
        return AudioFile(path, CONTENT_TYPE_BY_FORMAT[asset.format])

    def _require_song(self, song_id: int) -> None:
        if self._songs.get(song_id) is None:
            raise SongNotFoundError(song_id)

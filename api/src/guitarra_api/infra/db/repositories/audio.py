from sqlalchemy import select
from sqlalchemy.orm import Session

from guitarra_api.domain.audio import AUDIO_KINDS
from guitarra_api.infra.db.models import AudioAsset


class AudioRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, song_id: int, kind: str) -> AudioAsset | None:
        return self._session.scalar(
            select(AudioAsset).where(AudioAsset.song_id == song_id, AudioAsset.kind == kind)
        )

    def upsert(self, song_id: int, kind: str, path: str, fmt: str) -> bool:
        """Un solo audio por canción y tipo: reemplaza el anterior. Devuelve si lo creó."""
        asset = self.get(song_id, kind)
        created = asset is None
        if asset is None:
            asset = AudioAsset(song_id=song_id, kind=kind)
            self._session.add(asset)
        asset.path, asset.format = path, fmt
        self._session.flush()
        return created

    def kinds(self, song_id: int) -> list[str]:
        """Tipos que tienen audio, en el orden fijo de `AUDIO_KINDS`."""
        present = set(
            self._session.scalars(select(AudioAsset.kind).where(AudioAsset.song_id == song_id))
        )
        return [kind for kind in AUDIO_KINDS if kind in present]

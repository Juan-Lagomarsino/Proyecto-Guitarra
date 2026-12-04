"""Cola de análisis: claim con lease, heartbeat, resultado y fallo. El worker no toca la base."""

import datetime as dt
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from guitarra_api.application.clock import Clock, utc_now
from guitarra_api.domain.analysis_result import AnalysisResult
from guitarra_api.infra.db.models import AnalysisJob, Exercise, Song, SongSection
from guitarra_api.infra.db.repositories.audio import AudioRepository
from guitarra_api.infra.db.repositories.jobs import ANALYZE, SEPARATION, JobRepository
from guitarra_api.infra.db.repositories.songs import SongRepository

AUTO_ORIGIN = "auto"
NO_GUITAR = "no_guitar"
SeparationRequestStatus = Literal["queued", "already_active", "already_done"]


class JobNotFound(Exception):
    pass


class JobNotOwned(Exception):
    """El job no está `running` o lo tiene otro worker."""


class YoutubeIdConflict(Exception):
    """La búsqueda resolvió a un video que ya pertenece a otra canción."""


class WrongJobType(Exception):
    """La operación no corresponde al tipo de este trabajo (p. ej. `result` de una separación)."""


class SeparationAudioMissing(Exception):
    """El worker cerró la separación sin haber subido el audio `no_guitar`."""


@dataclass(frozen=True)
class SeparationRequest:
    status: SeparationRequestStatus
    job_id: int | None


@dataclass(frozen=True)
class ClaimedJob:
    job_id: int
    type: str
    song_id: int
    title: str | None
    artist: str | None
    source: str
    url: str | None
    youtube_id: str | None
    spotify_id: str | None
    cifra_text: str | None
    attempt: int
    max_attempts: int
    lease_until: dt.datetime


class JobQueue:
    def __init__(self, session: Session, lease_seconds: int, clock: Clock = utc_now) -> None:
        self._session = session
        self._jobs = JobRepository(session)
        self._songs = SongRepository(session)
        self._audio = AudioRepository(session)
        self._lease = dt.timedelta(seconds=lease_seconds)
        self._clock = clock

    def claim(self, worker_id: str) -> ClaimedJob | None:
        now = self._clock()
        while (job := self._jobs.lock_next_available(now)) is not None:
            song = self._require_song(job.song_id)
            if job.attempts >= job.max_attempts:
                self._give_up(job, song, "Se agotaron los intentos (lease vencido)", now)
                self._session.commit()
                continue
            job.status = "running"
            job.attempts += 1
            job.claimed_by = worker_id
            job.lease_until = now + self._lease
            job.current_step = None
            job.error = None
            if job.type == ANALYZE:
                song.analysis_status = "processing"
            self._session.commit()
            return self._claimed(job, song)
        self._session.rollback()
        return None

    def heartbeat(self, job_id: int, worker_id: str, current_step: str | None) -> AnalysisJob:
        job = self._lock_owned(job_id, worker_id)
        job.lease_until = self._clock() + self._lease
        job.current_step = current_step
        self._session.commit()
        return job

    def complete(self, job_id: int, worker_id: str, result: AnalysisResult) -> AnalysisJob:
        job = self._lock_owned(job_id, worker_id, ANALYZE)
        try:
            song = self._require_song(job.song_id)
            self._apply_metadata(song, result)
            self._sync_sections(song, result)
            for chart in result.charts:
                self._songs.stage_chart(song.id, AUTO_ORIGIN, chart)
            song.analysis_status = "ready"
            self._finish(job)
            self._stage_separation_if_missing(song.id)
            self._session.commit()
        except IntegrityError as error:
            self._session.rollback()
            if "youtube_id" in str(error.orig):
                raise YoutubeIdConflict("youtube_id ya pertenece a otra canción") from error
            raise
        except Exception:
            self._session.rollback()
            raise
        return job

    def complete_separation(self, job_id: int, worker_id: str) -> AnalysisJob:
        """Cierra una separación; el worker ya subió `no_guitar` por la API de audio.

        Raises: JobNotFound, JobNotOwned, WrongJobType, SeparationAudioMissing.
        """
        job = self._lock_owned(job_id, worker_id, SEPARATION)
        if self._audio.get(job.song_id, NO_GUITAR) is None:
            self._session.rollback()
            raise SeparationAudioMissing(f"La canción {job.song_id} no tiene audio {NO_GUITAR}")
        self._finish(job)
        self._session.commit()
        return job

    def request_separation(self, song_id: int, force: bool = False) -> SeparationRequest:
        """Encola la separación de una canción (canciones viejas); idempotente.

        `force` encola aunque ya haya `no_guitar` (para rehacer uno incorrecto).

        Raises: JobNotFound si la canción no existe.
        """
        self._require_song(song_id)
        active = self._jobs.active_separation(song_id)
        if active is not None:
            return SeparationRequest("already_active", active.id)
        if not force and self._audio.get(song_id, NO_GUITAR) is not None:
            return SeparationRequest("already_done", None)
        job, created = self._jobs.stage_separation(song_id)
        self._session.commit()
        return SeparationRequest("queued" if created else "already_active", job.id)

    def fail(self, job_id: int, worker_id: str, error: str, retryable: bool) -> AnalysisJob:
        job = self._lock_owned(job_id, worker_id)
        song = self._require_song(job.song_id)
        if retryable and job.attempts < job.max_attempts:
            job.status = "queued"
            job.error = error
            job.claimed_by = None
            job.lease_until = None
            job.current_step = None
            if job.type == ANALYZE:
                song.analysis_status = "queued"
        else:
            self._give_up(job, song, error, self._clock())
        self._session.commit()
        return job

    def _finish(self, job: AnalysisJob) -> None:
        job.status = "done"
        job.error = None
        job.finished_at = self._clock()
        job.lease_until = None

    def _stage_separation_if_missing(self, song_id: int) -> None:
        """Tras un análisis: separar salvo que ya haya `no_guitar` o una separación en curso."""
        if self._audio.get(song_id, NO_GUITAR) is None and (
            self._jobs.active_separation(song_id) is None
        ):
            self._jobs.stage_separation(song_id)

    def _lock_owned(
        self, job_id: int, worker_id: str, expected_type: str | None = None
    ) -> AnalysisJob:
        job = self._jobs.lock(job_id)
        if job is None:
            self._session.rollback()
            raise JobNotFound(f"No existe el trabajo {job_id}")
        if job.status != "running" or job.claimed_by != worker_id:
            self._session.rollback()
            raise JobNotOwned(f"El trabajo {job_id} no está en curso para '{worker_id}'")
        if expected_type is not None and job.type != expected_type:
            self._session.rollback()
            raise WrongJobType(f"El trabajo {job_id} es de tipo '{job.type}'")
        return job

    def _require_song(self, song_id: int) -> Song:
        song = self._songs.get(song_id)
        if song is None:  # imposible por la FK con cascade; defensa ante datos inconsistentes
            raise JobNotFound(f"No existe la canción {song_id}")
        return song

    @staticmethod
    def _give_up(job: AnalysisJob, song: Song, error: str, now: dt.datetime) -> None:
        job.status = "error"
        job.error = error
        job.finished_at = now
        job.lease_until = None
        if job.type == ANALYZE:
            song.analysis_status = "error"

    def _apply_metadata(self, song: Song, result: AnalysisResult) -> None:
        metadata = result.metadata
        if metadata.youtube_id and metadata.youtube_id != song.youtube_id:
            owner = self._songs.get_by_youtube_id(metadata.youtube_id)
            if owner is not None and owner.id != song.id:
                raise YoutubeIdConflict(
                    f"El video {metadata.youtube_id} ya pertenece a la canción {owner.id}"
                )
        for field, value in metadata.model_dump(exclude_none=True).items():
            setattr(song, field, value)

    def _sync_sections(self, song: Song, result: AnalysisResult) -> None:
        """Upsert por (song_id, slug); las que desaparecen se borran salvo que tengan ejercicios."""
        existing = {s.slug: s for s in self._session.scalars(
            select(SongSection).where(SongSection.song_id == song.id)
        )}  # fmt: skip
        incoming = {s.slug for s in result.sections}
        for slug, section in existing.items():
            if slug not in incoming:
                self._retire(section)
        self._session.flush()
        # Las posiciones son únicas por canción: se liberan antes de reasignarlas.
        for section in existing.values():
            if section.slug in incoming:
                section.position = -section.id
        self._session.flush()
        for data in result.sections:
            section = existing.get(data.slug)
            if section is None:
                self._session.add(SongSection(song_id=song.id, **data.model_dump()))
            else:
                for field, value in data.model_dump().items():
                    setattr(section, field, value)
                section.stale = False
        self._session.flush()
        self._session.expire(song, ["sections"])

    def _retire(self, section: SongSection) -> None:
        in_use = self._session.scalar(
            select(exists().where(Exercise.song_section_id == section.id))
        )
        if in_use:
            section.stale = True
            section.position = -section.id  # libera la posición para las secciones nuevas
        else:
            self._session.delete(section)

    @staticmethod
    def _claimed(job: AnalysisJob, song: Song) -> ClaimedJob:
        assert job.lease_until is not None
        return ClaimedJob(
            job_id=job.id,
            type=job.type,
            song_id=song.id,
            title=song.title,
            artist=song.artist,
            source=song.source,
            url=song.url,
            youtube_id=song.youtube_id,
            spotify_id=song.spotify_id,
            cifra_text=song.cifra_text,
            attempt=job.attempts,
            max_attempts=job.max_attempts,
            lease_until=job.lease_until,
        )

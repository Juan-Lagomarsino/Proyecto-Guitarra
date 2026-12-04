import datetime as dt

from sqlalchemy import and_, case, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from guitarra_api.infra.db.models import AnalysisJob, Song

ANALYZE = "analyze"
SEPARATION = "separation"
ACTIVE_STATUSES = ("queued", "running")


class JobRepository:
    """Acceso a `analysis_jobs`. Solo `add_job` hace commit; el resto lo maneja el servicio."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def stage_job(self, song_id: int, max_attempts: int = 3) -> AnalysisJob:
        """Encola un análisis y deja la canción en `queued`, con flush y sin commit."""
        job = AnalysisJob(song_id=song_id, type=ANALYZE, status="queued", max_attempts=max_attempts)
        self._session.add(job)
        song = self._session.get(Song, song_id)
        if song is not None:
            song.analysis_status = "queued"
        self._session.flush()
        return job

    def stage_separation(self, song_id: int, max_attempts: int = 3) -> tuple[AnalysisJob, bool]:
        """Encola una separación (no toca el estado del análisis), con flush y sin commit.

        Devuelve `(trabajo, creado)`. Si otra transacción ganó la carrera (índice único parcial
        de una activa por canción) devuelve la existente con `creado=False`. El INSERT corre en un
        savepoint: perder la carrera no deshace el resto de la transacción del llamador.
        """
        job = AnalysisJob(
            song_id=song_id, type=SEPARATION, status="queued", max_attempts=max_attempts
        )
        try:
            with self._session.begin_nested():
                self._session.add(job)
        except IntegrityError:
            existing = self.active_separation(song_id)
            if existing is None:  # no era la carrera: otra restricción
                raise
            return existing, False
        return job, True

    def active_separation(self, song_id: int) -> AnalysisJob | None:
        return self._session.scalar(
            select(AnalysisJob)
            .where(
                AnalysisJob.song_id == song_id,
                AnalysisJob.type == SEPARATION,
                AnalysisJob.status.in_(ACTIVE_STATUSES),
            )
            .order_by(AnalysisJob.id.desc())
            .limit(1)
        )

    def latest_separation(self, song_id: int) -> AnalysisJob | None:
        return self._session.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.song_id == song_id, AnalysisJob.type == SEPARATION)
            .order_by(AnalysisJob.id.desc())
            .limit(1)
        )

    def add_job(self, song_id: int, max_attempts: int = 3) -> AnalysisJob:
        job = self.stage_job(song_id, max_attempts)
        self._session.commit()
        return job

    def get(self, job_id: int) -> AnalysisJob | None:
        return self._session.get(AnalysisJob, job_id)

    def lock_next_available(self, now: dt.datetime) -> AnalysisJob | None:
        """El más viejo en cola o con el lease vencido, bloqueado y salteando los ya bloqueados.

        Los análisis van antes que las separaciones: un análisis nuevo no espera a Demucs.
        """
        available = or_(
            AnalysisJob.status == "queued",
            and_(AnalysisJob.status == "running", AnalysisJob.lease_until < now),
        )
        return self._session.scalar(
            select(AnalysisJob)
            .where(available)
            .order_by(
                case((AnalysisJob.type == SEPARATION, 1), else_=0),
                AnalysisJob.created_at,
                AnalysisJob.id,
            )
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    def lock(self, job_id: int) -> AnalysisJob | None:
        """Bloquea el job (espera si otro lo tiene) y refresca su estado desde la base."""
        return self._session.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

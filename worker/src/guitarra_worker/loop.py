"""Loop principal: claim -> pipeline -> result/fail, con backoff si no hay trabajo."""

import logging
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from guitarra_worker.api_client import ApiClient, ApiError, Job, LeaseLostError
from guitarra_worker.config import Settings
from guitarra_worker.pipeline.runner import AssembleFn, Heartbeat, run_pipeline
from guitarra_worker.pipeline.step import (
    PermanentStepError,
    RetryableStepError,
    Step,
    song_cache_dir,
)

log = logging.getLogger(__name__)

# Etapa posterior al resultado: recibe el trabajo y la carpeta de caché de la canción.
# No debe lanzar (ver `OriginalAudioUploader.upload_after_result`).
AfterResult = Callable[[Job, Path], None]
SEPARATION = "separation"


def next_backoff(current_s: float, max_s: float) -> float:
    return min(current_s * 2, max_s)


def process_job(
    client: ApiClient,
    job: Job,
    steps: Sequence[Step],
    assemble: AssembleFn,
    cache_dir: Path,
    heartbeat_interval_s: float,
    after_result: AfterResult | None = None,
) -> bool:
    """Procesa un trabajo de análisis. Devuelve True si se envió resultado.

    `after_result` corre ya enviado el resultado y sin heartbeat (el trabajo está cerrado).
    """
    sent = _run_job(
        client,
        job,
        steps,
        assemble,
        cache_dir,
        heartbeat_interval_s,
        deliver=lambda result: client.send_result(job.job_id, result),
    )
    if sent and after_result is not None:
        try:
            after_result(job, song_cache_dir(cache_dir, job))
        except Exception as exc:  # noqa: BLE001 - ningún hook posterior tumba el loop
            log.warning("Trabajo %s: falló la etapa posterior al resultado: %s", job.job_id, exc)
    return sent


def process_separation_job(
    client: ApiClient,
    job: Job,
    steps: Sequence[Step],
    cache_dir: Path,
    heartbeat_interval_s: float,
) -> bool:
    """Procesa un trabajo de separación: los pasos suben el audio y acá se cierra con `done`.

    El heartbeat corre en su propio hilo, así que el lease sigue vivo durante Demucs aunque el
    paso no devuelva el control durante minutos. Devuelve True si la API lo dio por cerrado.
    """
    return _run_job(
        client,
        job,
        steps,
        lambda outputs: outputs,
        cache_dir,
        heartbeat_interval_s,
        deliver=lambda _outputs: client.finish_separation(job.job_id),
    )


def _run_job(
    client: ApiClient,
    job: Job,
    steps: Sequence[Step],
    assemble: AssembleFn,
    cache_dir: Path,
    heartbeat_interval_s: float,
    deliver: Callable[[Any], None],
) -> bool:
    """Corre el pipeline y entrega lo que salga; informa los fallos. True si se entregó."""
    sent = False
    with Heartbeat(lambda step: client.heartbeat(job.job_id, step), heartbeat_interval_s) as hb:
        try:
            deliver(run_pipeline(steps, job, cache_dir, hb, assemble))
            sent = True
        except LeaseLostError:
            log.warning("Trabajo %s: lease perdido, se aborta", job.job_id)
        except (RetryableStepError, ApiError) as exc:  # ApiError: red caída, vale reintentar
            _report_failure(client, job, exc, retryable=True)
        except PermanentStepError as exc:  # no reintentable: se informa directo
            _report_failure(client, job, exc, retryable=False)
        except Exception as exc:  # noqa: BLE001 - cualquier fallo del paso se informa a la API
            _report_failure(client, job, exc, retryable=False)
    return sent


def _report_failure(client: ApiClient, job: Job, exc: Exception, *, retryable: bool) -> None:
    log.error("Trabajo %s falló (retryable=%s): %s", job.job_id, retryable, exc, exc_info=exc)
    try:
        client.fail(job.job_id, f"{type(exc).__name__}: {exc}", retryable)
    except (LeaseLostError, ApiError) as report_error:
        log.error("No se pudo informar el fallo del trabajo %s: %s", job.job_id, report_error)


def _dispatch(
    client: ApiClient,
    job: Job,
    settings: Settings,
    steps: Sequence[Step],
    assemble: AssembleFn,
    after_result: AfterResult | None,
    separation_steps: Sequence[Step] | None,
) -> None:
    if job.type != SEPARATION:
        process_job(
            client, job, steps, assemble, settings.cache_dir, settings.heartbeat_interval_s,
            after_result,
        )  # fmt: skip
    elif separation_steps is not None:
        process_separation_job(
            client, job, separation_steps, settings.cache_dir, settings.heartbeat_interval_s
        )
    else:  # este worker no separa: que otro lo tome
        _report_failure(
            client, job, PermanentStepError("Este worker no tiene pipeline de separación"),
            retryable=True,
        )  # fmt: skip


def run_loop(
    client: ApiClient,
    settings: Settings,
    steps: Sequence[Step],
    assemble: AssembleFn,
    *,
    once: bool = False,
    after_result: AfterResult | None = None,
    separation_steps: Sequence[Step] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    delay = settings.poll_interval_s
    while True:
        try:
            job = client.claim()
        except ApiError as exc:
            log.warning("No se pudo reclamar trabajo: %s", exc)
            job = None
        if job is not None:
            log.info("Trabajo %s reclamado (canción %s)", job.job_id, job.song_id)
            _dispatch(client, job, settings, steps, assemble, after_result, separation_steps)
            delay = settings.poll_interval_s
            if once:
                return
            continue
        if once:
            log.info("No hay trabajo")
            return
        sleep(delay)
        delay = next_backoff(delay, settings.max_backoff_s)

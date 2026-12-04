"""Separación (Demucs): encolado, prioridad en el claim, cierre y estado en la canción."""

# Las fixtures se importan de test_jobs_api: ruff las ve como redefinidas en cada test.
# ruff: noqa: F811

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from test_jobs_api import (  # noqa: F401 - fixtures compartidas con test_jobs_api
    LEASE,
    UI_TOKEN,
    WORKER,
    claim,
    client,
    clock,
    jobs,
    new_song,
    result_body,
    songs,
)

from guitarra_api.infra.db.models import AnalysisJob, Song
from guitarra_api.infra.db.repositories.audio import AudioRepository
from guitarra_api.infra.db.repositories.jobs import JobRepository

UI = {"Authorization": f"Bearer {UI_TOKEN}"}


def request_separation(client, song_id):
    return client.post("/api/v1/jobs/separations", json={"song_id": song_id}, headers=WORKER)


def done(client, job_id, worker="w1"):
    return client.post(f"/api/v1/jobs/{job_id}/done", json={"worker_id": worker}, headers=WORKER)


def fail(client, job_id, worker="w1"):
    return client.post(
        f"/api/v1/jobs/{job_id}/fail",
        json={"worker_id": worker, "error": "Demucs murió", "retryable": False},
        headers=WORKER,
    )


def separation_jobs(session, song_id) -> list[AnalysisJob]:
    return list(
        session.scalars(
            select(AnalysisJob)
            .where(AnalysisJob.song_id == song_id, AnalysisJob.type == "separation")
            .order_by(AnalysisJob.id)
        )
    )


def detail(client, song_id) -> dict:
    return client.get(f"/api/v1/songs/{song_id}", headers=UI).json()


def add_no_guitar(session, song_id):
    AudioRepository(session).upsert(song_id, "no_guitar", f"{song_id}/no_guitar.ogg", "ogg")
    session.commit()


def analyzed_song(client, songs, jobs):
    song = new_song(songs)
    jobs.add_job(song.id)
    job_id = claim(client).json()["job_id"]
    response = client.post(f"/api/v1/jobs/{job_id}/result", json=result_body(), headers=WORKER)
    assert response.status_code == 200
    return song


# --- encolado ------------------------------------------------------------------------------


def test_un_analisis_exitoso_encola_la_separacion(client, songs, jobs, session):
    song = analyzed_song(client, songs, jobs)
    (job,) = separation_jobs(session, song.id)
    assert job.status == "queued"
    assert session.get(Song, song.id).analysis_status == "ready"


def test_reanalizar_con_el_audio_ya_separado_no_encola_otra(client, songs, jobs, session):
    song = new_song(songs)
    add_no_guitar(session, song.id)
    jobs.add_job(song.id)
    job_id = claim(client).json()["job_id"]
    client.post(f"/api/v1/jobs/{job_id}/result", json=result_body(), headers=WORKER)
    assert separation_jobs(session, song.id) == []


def test_un_analisis_fallido_no_encola_separacion(client, songs, jobs, session):
    song = new_song(songs)
    jobs.add_job(song.id, max_attempts=1)
    job_id = claim(client).json()["job_id"]
    fail(client, job_id)
    assert separation_jobs(session, song.id) == []


def test_el_worker_pide_la_separacion_de_una_cancion_vieja(client, songs, session):
    song = new_song(songs)
    response = request_separation(client, song.id)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued"
    (job,) = separation_jobs(session, song.id)
    assert body["job_id"] == job.id


def test_pedir_la_separacion_es_idempotente_si_hay_una_en_cola_o_en_curso(client, songs, session):
    song = new_song(songs)
    first = request_separation(client, song.id).json()
    again = request_separation(client, song.id).json()
    assert again == {"status": "already_active", "job_id": first["job_id"]}
    claim(client)
    assert request_separation(client, song.id).json()["status"] == "already_active"
    assert len(separation_jobs(session, song.id)) == 1


def test_pedir_la_separacion_con_no_guitar_ya_subido_no_encola(client, songs, session):
    song = new_song(songs)
    add_no_guitar(session, song.id)
    assert request_separation(client, song.id).json() == {"status": "already_done", "job_id": None}
    assert separation_jobs(session, song.id) == []


def test_pedir_la_separacion_forzada_encola_aunque_haya_no_guitar(client, songs, session):
    song = new_song(songs)
    add_no_guitar(session, song.id)
    response = client.post(
        "/api/v1/jobs/separations", json={"song_id": song.id, "force": True}, headers=WORKER
    )
    assert response.json()["status"] == "queued"
    assert len(separation_jobs(session, song.id)) == 1


def test_pedir_la_separacion_forzada_sigue_siendo_idempotente_si_hay_una_activa(
    client, songs, session
):
    song = new_song(songs)
    first = request_separation(client, song.id).json()
    body = {"song_id": song.id, "force": True}
    again = client.post("/api/v1/jobs/separations", json=body, headers=WORKER).json()
    assert again == {"status": "already_active", "job_id": first["job_id"]}


def test_pedir_la_separacion_tras_un_fallo_encola_de_nuevo(client, songs, session):
    song = new_song(songs)
    job_id = request_separation(client, song.id).json()["job_id"]
    claim(client)
    fail(client, job_id)
    assert request_separation(client, song.id).json()["status"] == "queued"
    assert len(separation_jobs(session, song.id)) == 2


def test_pedir_la_separacion_de_una_cancion_inexistente_da_404(client):
    assert request_separation(client, 999).status_code == 404


def test_pedir_la_separacion_exige_el_token_del_worker(client, songs):
    song = new_song(songs)
    response = client.post("/api/v1/jobs/separations", json={"song_id": song.id}, headers=UI)
    assert response.status_code == 401


# --- claim y prioridad -----------------------------------------------------------------------


def test_el_claim_prioriza_el_analisis_aunque_la_separacion_sea_mas_vieja(client, songs, jobs):
    old = new_song(songs, "v1", "Vieja")
    request_separation(client, old.id)
    fresh = new_song(songs, "v2", "Nueva")
    jobs.add_job(fresh.id)

    first = claim(client).json()
    second = claim(client, "w2").json()

    assert (first["type"], first["song_id"]) == ("analyze", fresh.id)
    assert (second["type"], second["song_id"]) == ("separation", old.id)


def test_claim_de_separacion_no_toca_el_estado_del_analisis(client, songs, jobs, session):
    song = analyzed_song(client, songs, jobs)
    claimed = claim(client, "w2").json()
    assert claimed["type"] == "separation"
    assert session.get(Song, song.id).analysis_status == "ready"
    assert detail(client, song.id)["current_step"] is None


def test_la_separacion_con_lease_vencido_vuelve_a_la_cola(client, songs, clock):
    song = new_song(songs)
    request_separation(client, song.id)
    assert claim(client, "w1").json()["attempt"] == 1
    clock.advance(LEASE + 1)
    assert claim(client, "w2").json()["attempt"] == 2


def test_separacion_sin_intentos_no_deja_la_cancion_en_error(client, songs, jobs, session, clock):
    song = analyzed_song(client, songs, jobs)
    (job,) = separation_jobs(session, song.id)
    job.max_attempts = 1
    session.commit()
    claim(client, "w1")
    clock.advance(LEASE + 1)
    assert claim(client, "w2").status_code == 204
    assert session.get(AnalysisJob, job.id).status == "error"
    assert session.get(Song, song.id).analysis_status == "ready"


# --- cierre ----------------------------------------------------------------------------------


def test_done_cierra_la_separacion_si_el_audio_esta_subido(client, songs, session):
    song = new_song(songs)
    request_separation(client, song.id)
    job_id = claim(client).json()["job_id"]
    add_no_guitar(session, song.id)

    response = done(client, job_id)

    assert response.status_code == 200
    assert response.json() == {"job_id": job_id, "status": "done"}
    job = session.get(AnalysisJob, job_id)
    assert job.finished_at is not None and job.lease_until is None


def test_done_sin_el_audio_subido_es_conflicto(client, songs, session):
    song = new_song(songs)
    request_separation(client, song.id)
    job_id = claim(client).json()["job_id"]
    assert done(client, job_id).status_code == 409
    assert session.get(AnalysisJob, job_id).status == "running"


def test_done_de_otro_worker_es_conflicto(client, songs, session):
    song = new_song(songs)
    request_separation(client, song.id)
    job_id = claim(client).json()["job_id"]
    add_no_guitar(session, song.id)
    assert done(client, job_id, worker="otro").status_code == 409


def test_done_sobre_un_analisis_es_conflicto(client, songs, jobs):
    jobs.add_job(new_song(songs).id)
    job_id = claim(client).json()["job_id"]
    assert done(client, job_id).status_code == 409


def test_result_sobre_una_separacion_es_conflicto(client, songs):
    request_separation(client, new_song(songs).id)
    job_id = claim(client).json()["job_id"]
    response = client.post(f"/api/v1/jobs/{job_id}/result", json=result_body(), headers=WORKER)
    assert response.status_code == 409


def test_fallar_la_separacion_no_cambia_el_analisis(client, songs, jobs, session):
    song = analyzed_song(client, songs, jobs)
    job_id = claim(client, "w2").json()["job_id"]
    fail(client, job_id, worker="w2")
    assert session.get(Song, song.id).analysis_status == "ready"
    body = detail(client, song.id)
    assert body["analysis_status"] == "ready" and body["error"] is None
    assert body["separation"] == "failed"


# --- estado en GET /songs/{id} -----------------------------------------------------------------


def test_separation_es_null_sin_trabajo_de_separacion(client, songs):
    assert detail(client, new_song(songs).id)["separation"] is None


def test_separation_recorre_pending_running_done(client, songs, session):
    song = new_song(songs)
    request_separation(client, song.id)
    assert detail(client, song.id)["separation"] == "pending"
    job_id = claim(client).json()["job_id"]
    assert detail(client, song.id)["separation"] == "running"
    add_no_guitar(session, song.id)
    done(client, job_id)
    body = detail(client, song.id)
    assert body["separation"] == "done"
    assert body["audio"] == ["no_guitar"]


def test_separation_toma_el_ultimo_trabajo(client, songs):
    song = new_song(songs)
    job_id = request_separation(client, song.id).json()["job_id"]
    claim(client)
    fail(client, job_id)
    assert detail(client, song.id)["separation"] == "failed"
    request_separation(client, song.id)
    assert detail(client, song.id)["separation"] == "pending"


def test_la_separacion_pendiente_no_se_confunde_con_el_analisis(client, songs, jobs):
    song = new_song(songs)
    jobs.add_job(song.id)
    request_separation(client, song.id)
    body = detail(client, song.id)
    assert body["analysis_status"] == "queued"
    assert body["separation"] == "pending"


# --- una separación activa por canción, garantizado en la base ---------------------------------


def test_la_base_rechaza_una_segunda_separacion_activa(songs, session):
    song = new_song(songs)
    session.add_all(
        [AnalysisJob(song_id=song.id, type="separation", status="queued") for _ in range(2)]
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_la_base_permite_una_activa_y_varias_terminadas_y_un_analisis(songs, jobs, session):
    song = new_song(songs)
    for status in ("done", "error", "done"):
        session.add(AnalysisJob(song_id=song.id, type="separation", status=status))
    session.add(AnalysisJob(song_id=song.id, type="separation", status="running"))
    jobs.add_job(song.id)  # un análisis activo no cuenta
    session.commit()


def test_stage_separation_perdiendo_la_carrera_devuelve_la_existente(songs, jobs, session):
    song = new_song(songs)
    first, created_first = jobs.stage_separation(song.id)
    again, created_again = jobs.stage_separation(song.id)  # sin chequeo previo: carrera
    assert (created_first, created_again) == (True, False)
    assert again.id == first.id
    session.commit()
    assert len(separation_jobs(session, song.id)) == 1


def test_request_separation_que_pierde_la_carrera_responde_already_active(
    client, songs, jobs, session, monkeypatch
):
    song = new_song(songs)
    winner, _ = jobs.stage_separation(song.id)
    session.commit()
    # El chequeo previo no la ve (otro request la encoló justo después de mirar): solo la 1.ª vez.
    real = JobRepository.active_separation
    calls = []

    def blind_once(self, song_id):
        calls.append(song_id)
        return None if len(calls) == 1 else real(self, song_id)

    monkeypatch.setattr(JobRepository, "active_separation", blind_once)

    response = request_separation(client, song.id)

    assert response.status_code == 200
    assert response.json() == {"status": "already_active", "job_id": winner.id}
    assert len(separation_jobs(session, song.id)) == 1

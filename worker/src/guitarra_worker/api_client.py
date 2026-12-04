"""Adaptador HTTP hacia la API. Es el único módulo del worker que conoce las rutas."""

import logging
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

log = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 4000  # límite del campo en la API
UPLOAD_CHUNK_BYTES = 1024 * 1024
UPLOAD_TIMEOUT = httpx.Timeout(120.0, connect=5.0)  # por operación de red, no total


class LeaseLostError(Exception):
    """La API respondió 409: el trabajo ya no es de este worker."""


class ApiError(Exception):
    """Falla de red o respuesta inesperada de la API, después de los reintentos."""


class Job(BaseModel):
    job_id: int | str
    type: str = "analyze"  # "analyze" o "separation"
    song_id: int | str
    title: str | None = None
    artist: str | None = None
    source: str | None = None
    url: str | None = None
    youtube_id: str | None = None
    spotify_id: str | None = None
    attempt: int = 1
    max_attempts: int | None = None
    lease_until: str | None = None
    cifra_text: str | None = None  # cifra de Cifra Club pegada a mano (ADR 0012)


class ApiClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        worker_id: str,
        *,
        transport: httpx.BaseTransport | None = None,
        retries: int = 3,
        retry_delay_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._worker_id = worker_id
        self._retries = retries
        self._retry_delay_s = retry_delay_s
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(30.0, connect=5.0),
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def claim(self) -> Job | None:
        response = self._post("/api/v1/jobs/claim", {"worker_id": self._worker_id})
        if response.status_code == 204:
            return None
        self._expect_ok(response)
        return Job.model_validate(response.json())

    def heartbeat(self, job_id: int | str, current_step: str | None) -> None:
        body = {"worker_id": self._worker_id, "current_step": current_step}
        self._post_job(job_id, "heartbeat", body)

    def send_result(self, job_id: int | str, result: dict[str, Any]) -> None:
        self._post_job(job_id, "result", {"worker_id": self._worker_id, **result})

    def finish_separation(self, job_id: int | str) -> None:
        """Cierra un trabajo de separación (el `no_guitar` ya se subió)."""
        self._post_job(job_id, "done", {"worker_id": self._worker_id})

    def request_separation(self, song_id: int | str, force: bool = False) -> str:
        """Pide encolar la separación de una canción (idempotente).

        `force` la encola aunque ya exista el `no_guitar` (para rehacer uno incorrecto).

        Devuelve `queued`, `already_active` o `already_done`.
        """
        body: dict[str, object] = {"song_id": int(song_id)}
        if force:
            body["force"] = True
        response = self._post("/api/v1/jobs/separations", body)
        self._expect_ok(response)
        return str(response.json()["status"])

    def fail(self, job_id: int | str, error: str, retryable: bool = True) -> None:
        body = {
            "worker_id": self._worker_id,
            "error": error[:MAX_ERROR_LENGTH],
            "retryable": retryable,
        }
        self._post_job(job_id, "fail", body)

    def upload_audio(self, song_id: int | str, kind: str, path: Path, content_type: str) -> None:
        """PUT del archivo crudo a `/songs/{id}/audio/{kind}`, leído en trozos.

        Reintenta ante red y 5xx. 4xx (token, canción inexistente, tamaño, formato) falla sin
        reintentar: repetirlo no lo arregla. Subir de nuevo reemplaza el archivo en la API.
        """
        url = f"/api/v1/songs/{song_id}/audio/{kind}"
        headers = {"Content-Type": content_type, "Content-Length": str(path.stat().st_size)}
        response = self._with_retries(
            url,
            lambda: self._http.put(
                url, content=_file_chunks(path), headers=headers, timeout=UPLOAD_TIMEOUT
            ),
        )
        self._expect_ok(response)

    def _post_job(self, job_id: int | str, action: str, body: dict[str, Any]) -> None:
        response = self._post(f"/api/v1/jobs/{job_id}/{action}", body)
        if response.status_code == 409:
            raise LeaseLostError(f"El trabajo {job_id} ya no es de este worker")
        self._expect_ok(response)

    def _post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        """POST con reintentos acotados ante errores de red y 5xx."""
        return self._with_retries(path, lambda: self._http.post(path, json=body))

    def _with_retries(self, path: str, send: Callable[[], httpx.Response]) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            if attempt:
                self._sleep(self._retry_delay_s * 2 ** (attempt - 1))
            try:
                response = send()
            except httpx.TransportError as exc:
                last_error = exc
                log.warning("Error de red en %s (intento %d): %s", path, attempt + 1, exc)
                continue
            if response.status_code >= 500:
                last_error = ApiError(f"{path} respondió {response.status_code}")
                log.warning("%s (intento %d)", last_error, attempt + 1)
                continue
            return response
        raise ApiError(f"{path} falló tras {self._retries + 1} intentos: {last_error}")

    @staticmethod
    def _expect_ok(response: httpx.Response) -> None:
        if response.status_code >= 400:
            raise ApiError(f"{response.request.url.path} respondió {response.status_code}")


def _file_chunks(path: Path) -> Iterator[bytes]:
    with path.open("rb") as stream:
        while chunk := stream.read(UPLOAD_CHUNK_BYTES):
            yield chunk

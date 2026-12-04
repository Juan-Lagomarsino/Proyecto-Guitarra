"""Audio de una canción: lo sube el worker (su token) y lo baja la UI (el suyo), con Range."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from guitarra_api.application.audio_service import (
    AudioNotFoundError,
    AudioService,
    EmptyAudioError,
)
from guitarra_api.application.song_service import SongNotFoundError
from guitarra_api.config import Settings
from guitarra_api.domain.audio import AudioKind, UnsupportedAudioTypeError
from guitarra_api.http.auth import get_api_settings, require_token, require_worker_token
from guitarra_api.infra.audio_store import AudioStore, AudioTooLargeError
from guitarra_api.infra.db.session import get_session

router = APIRouter(tags=["audio"])

BYTES_PER_MB = 1024 * 1024


class AudioStoredOut(BaseModel):
    kind: AudioKind
    format: str
    size_bytes: int


def get_audio_store(settings: Annotated[Settings, Depends(get_api_settings)]) -> AudioStore:
    return AudioStore(settings.guitar_audio_dir, settings.guitar_audio_max_mb * BYTES_PER_MB)


def get_audio_service(
    session: Annotated[Session, Depends(get_session)],
    store: Annotated[AudioStore, Depends(get_audio_store)],
) -> AudioService:
    return AudioService(session, store)


Service = Annotated[AudioService, Depends(get_audio_service)]
Store = Annotated[AudioStore, Depends(get_audio_store)]


@router.put(
    "/songs/{song_id}/audio/{kind}",
    response_model=AudioStoredOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_worker_token)],
    responses={
        200: {"description": "Había audio de ese tipo y se reemplazó"},
        413: {"description": "Supera GUITAR_AUDIO_MAX_MB"},
        415: {"description": "Tipo distinto de audio/ogg, audio/mpeg, audio/mp4 o audio/wav"},
    },
)
async def put_audio(
    song_id: int,
    kind: AudioKind,
    request: Request,
    response: Response,
    service: Service,
    store: Store,
):
    """Cuerpo: el archivo tal cual, con su `Content-Type`. Reemplaza el audio anterior."""
    try:
        fmt = await run_in_threadpool(
            service.prepare_upload, song_id, request.headers.get("content-type")
        )
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit():
            store.ensure_fits(int(declared))
        with store.incoming() as upload:
            async for chunk in request.stream():
                upload.write(chunk)
            stored = await run_in_threadpool(service.save, song_id, kind, fmt, upload)
    except SongNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except UnsupportedAudioTypeError as error:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(error)) from error
    except AudioTooLargeError as error:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, detail=str(error)) from error
    except EmptyAudioError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    if not stored.created:
        response.status_code = status.HTTP_200_OK
    return AudioStoredOut(kind=stored.kind, format=stored.format, size_bytes=stored.size_bytes)


@router.get(
    "/songs/{song_id}/audio/{kind}",
    dependencies=[Depends(require_token)],
    response_class=FileResponse,
    responses={
        200: {"content": {"audio/*": {}}},
        206: {"description": "Rango pedido con `Range: bytes=...`"},
        416: {"description": "El rango empieza después del final del archivo"},
    },
)
def get_audio(song_id: int, kind: AudioKind, service: Service):
    """Sirve el archivo con `Accept-Ranges: bytes` y respuestas 206 para `Range`."""
    try:
        audio = service.open(song_id, kind)
    except (SongNotFoundError, AudioNotFoundError) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return FileResponse(audio.path, media_type=audio.media_type)

"""Tipos de audio de una canción y formatos que acepta la API (sin nada de infraestructura)."""

from typing import Literal

# Los nombres son los del modelo (`AudioAsset.kind`). "stem" queda reservado para más adelante.
AudioKind = Literal["original", "no_guitar"]
AUDIO_KINDS: tuple[AudioKind, ...] = ("original", "no_guitar")

# Content-Type aceptado en la subida -> formato que se guarda (y extensión del archivo).
FORMAT_BY_CONTENT_TYPE = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
}
CONTENT_TYPE_BY_FORMAT = {fmt: content for content, fmt in FORMAT_BY_CONTENT_TYPE.items()}


class UnsupportedAudioTypeError(Exception):
    def __init__(self, content_type: str) -> None:
        accepted = ", ".join(FORMAT_BY_CONTENT_TYPE)
        super().__init__(f"Tipo de audio no soportado: {content_type or 'ninguno'} ({accepted})")


def format_for_content_type(content_type: str | None) -> str:
    """Ignora parámetros (`audio/ogg; codecs=opus`) y mayúsculas.

    Raises: UnsupportedAudioTypeError si no es uno de los tipos aceptados.
    """
    bare = (content_type or "").split(";", 1)[0].strip().lower()
    try:
        return FORMAT_BY_CONTENT_TYPE[bare]
    except KeyError:
        raise UnsupportedAudioTypeError(bare) from None

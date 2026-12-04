"""Archivos de audio en una carpeta (el volumen `audio` en Docker).

Los nombres salen solo de ids y tipos propios (`<song_id>/<kind>.<formato>`): nada de lo que
manda el cliente llega al sistema de archivos. Se escribe a un temporal y se renombra.
"""

import contextlib
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

INCOMING_DIR = ".incoming"


class AudioTooLargeError(Exception):
    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"El audio supera el máximo de {max_bytes // (1024 * 1024)} MB")
        self.max_bytes = max_bytes


@dataclass
class IncomingAudio:
    """Subida en curso: un temporal que cuenta bytes y corta al pasar el tope."""

    path: Path
    max_bytes: int
    size: int = 0
    _file: BinaryIO = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._file = self.path.open("wb")

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > self.max_bytes:
            raise AudioTooLargeError(self.max_bytes)
        self._file.write(chunk)

    def close(self) -> None:
        self._file.close()


class AudioStore:
    def __init__(self, root: Path, max_bytes: int) -> None:
        self.root = Path(root)
        self._max_bytes = max_bytes

    def ensure_fits(self, declared_bytes: int) -> None:
        """Corta antes de leer el cuerpo si el cliente ya declaró un tamaño de más.

        Raises: AudioTooLargeError.
        """
        if declared_bytes > self._max_bytes:
            raise AudioTooLargeError(self._max_bytes)

    @contextlib.contextmanager
    def incoming(self) -> Iterator[IncomingAudio]:
        """Temporal dentro de la carpeta (mismo volumen, así el rename es atómico).

        Se borra al salir si no se confirmó con `commit`, sea por error o por corte.
        """
        directory = self.root / INCOMING_DIR
        directory.mkdir(parents=True, exist_ok=True)
        upload = IncomingAudio(directory / uuid.uuid4().hex, self._max_bytes)
        try:
            yield upload
        finally:
            upload.close()
            upload.path.unlink(missing_ok=True)

    def commit(self, upload: IncomingAudio, *, song_id: int, kind: str, fmt: str) -> str:
        """Deja el temporal como `<song_id>/<kind>.<fmt>`, borrando la versión anterior.

        Devuelve la ruta relativa a la carpeta (es lo que se guarda en la base).
        """
        upload.close()
        relative = f"{song_id}/{kind}.{fmt}"
        target = self.resolve(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        for previous in target.parent.glob(f"{kind}.*"):
            if previous != target:
                previous.unlink(missing_ok=True)
        os.replace(upload.path, target)
        return relative

    def resolve(self, relative: str) -> Path:
        """Ruta absoluta de un archivo guardado.

        Raises: ValueError si la ruta sale de la carpeta del almacén.
        """
        root = self.root.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"Ruta fuera del almacén de audio: {relative}")
        return target

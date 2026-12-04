"""Demucs `htdemucs_6s` en CPU (ADR 0014) y escritura de WAV.

`demucs`, `torch` y `soundfile` se importan recién al usarlos: importar este módulo es barato y
los tests no necesitan Demucs. Los pesos se bajan de Hugging Face la primera vez; `HF_HOME` apunta
a la caché del worker (config `hf_home_path`) y se fija antes de importar `huggingface_hub`.

`python -m guitarra_worker.adapters.demucs` predescarga el modelo (lo usa `install.ps1`; es
idempotente: si los pesos ya están, no baja nada).
"""

import logging
import os
from pathlib import Path

import numpy as np

from guitarra_worker.config import Settings
from guitarra_worker.domain.stems import SeparatedStems
from guitarra_worker.pipeline.step import PermanentStepError, ProgressCallback

log = logging.getLogger(__name__)

MODEL_NAME = "htdemucs_6s"
OVERLAP = 0.25  # el de la CLI de Demucs
EPSILON = 1e-8


def write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    """Escribe `(canales, muestras)` como WAV PCM de 16 bits."""
    import soundfile

    path.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(path, audio.T.clip(-1.0, 1.0), sample_rate, subtype="PCM_16")


def configure_hf_home(hf_home: Path) -> None:
    """Fija `HF_HOME` para este proceso (antes de importar Demucs / huggingface_hub)."""
    hf_home.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(hf_home)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


class DemucsSeparator:
    """Separa en las 6 pistas de `htdemucs_6s` (guitar, bass, drums, vocals, piano, other)."""

    def __init__(self, hf_home: Path, model_name: str = MODEL_NAME) -> None:
        self._hf_home = hf_home
        self._model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            configure_hf_home(self._hf_home)
            try:
                from demucs.pretrained import get_model
            except ImportError as exc:
                raise PermanentStepError(
                    "Falta demucs en el venv del worker: corré scripts/install.ps1"
                ) from exc
            model = get_model(self._model_name)
            model.eval()
            self._model = model
        return self._model

    def separate(self, wav: Path, progress: ProgressCallback) -> SeparatedStems:
        import soundfile
        import torch
        from demucs.apply import apply_model

        model = self._load()
        rate = int(model.samplerate)
        data, source_rate = soundfile.read(wav, dtype="float32", always_2d=True)
        audio = torch.from_numpy(data.T.copy())
        if source_rate != rate:
            import julius

            audio = julius.resample_frac(audio, source_rate, rate)
        reference = audio.mean(0)
        mean, std = reference.mean(), reference.std() + EPSILON
        progress(f"Demucs {self._model_name} en CPU ({audio.shape[1] / rate:.0f} s de audio)")
        with torch.no_grad():
            stems = apply_model(
                model,
                ((audio - mean) / std)[None],
                device=torch.device("cpu"),
                split=True,
                overlap=OVERLAP,
                progress=False,
            )[0]
        stems = (stems.cpu() * std + mean).numpy()
        return SeparatedStems(dict(zip(model.sources, stems, strict=True)), rate)


def prefetch(settings: Settings | None = None) -> None:
    """Baja (si falta) y carga `htdemucs_6s`."""
    settings = settings or Settings()
    DemucsSeparator(settings.hf_home_path)._load()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    prefetch()
    log.info("Modelo %s listo", MODEL_NAME)

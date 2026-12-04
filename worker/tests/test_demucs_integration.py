"""Demucs real sobre unos segundos de audio. Lento y con descarga de pesos: se saltea por defecto.

Para correrlo: `$env:GUITAR_TEST_DEMUCS = "1"; pytest tests/test_demucs_integration.py`
"""

import os

import numpy as np
import pytest

from guitarra_worker.adapters.demucs import DemucsSeparator, write_wav
from guitarra_worker.domain.stems import GUITAR, mix_without

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        not os.environ.get("GUITAR_TEST_DEMUCS"), reason="GUITAR_TEST_DEMUCS sin definir"
    ),
]


def test_separa_en_seis_pistas_y_arma_la_mezcla(tmp_path):
    pytest.importorskip("demucs")
    rate = 48_000
    t = np.arange(rate * 4) / rate
    audio = 0.3 * np.sin(2 * np.pi * 220 * t) + 0.2 * np.sin(2 * np.pi * 440 * t)
    wav = tmp_path / "original.wav"
    write_wav(wav, np.tile(audio.astype(np.float32), (2, 1)), rate)

    messages = []
    stems = DemucsSeparator(tmp_path / "hf").separate(wav, messages.append)

    assert sorted(stems.tracks) == ["bass", "drums", "guitar", "other", "piano", "vocals"]
    assert stems.sample_rate == 44_100
    assert all(track.shape == (2, 4 * 44_100) for track in stems.tracks.values())
    assert mix_without(stems.tracks, GUITAR).shape == (2, 4 * 44_100)
    assert messages

"""Armado de la mezcla "sin guitarra" con señales sintéticas (sin Demucs)."""

import numpy as np
import pytest

from guitarra_worker.domain.stems import mix_without

RATE = 8000


def tone(freq: float, amplitude: float, seconds: float = 0.5, channels: int = 2) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    wave = (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return np.tile(wave, (channels, 1))


def stems(**amplitudes: float) -> dict[str, np.ndarray]:
    freqs = {"drums": 100.0, "bass": 220.0, "vocals": 440.0, "guitar": 880.0, "piano": 1320.0}
    return {name: tone(freqs[name], amp) for name, amp in amplitudes.items()}


def test_la_mezcla_es_la_suma_de_las_pistas_menos_la_guitarra():
    tracks = stems(drums=0.1, bass=0.1, vocals=0.1, guitar=0.3, piano=0.1)
    mix = mix_without(tracks, "guitar")
    expected = tracks["drums"] + tracks["bass"] + tracks["vocals"] + tracks["piano"]
    np.testing.assert_allclose(mix, expected, atol=1e-6)


def test_la_guitarra_no_queda_en_la_mezcla():
    tracks = stems(drums=0.1, bass=0.1, guitar=0.3)
    mix = mix_without(tracks, "guitar")
    spectrum = np.abs(np.fft.rfft(mix[0]))
    freqs = np.fft.rfftfreq(mix.shape[1], 1 / RATE)
    at = lambda f: spectrum[np.argmin(np.abs(freqs - f))]  # noqa: E731
    assert at(880.0) < 1e-3 * at(220.0)


def test_no_toca_las_pistas_de_entrada():
    tracks = stems(drums=0.1, bass=0.1, guitar=0.3)
    before = {name: track.copy() for name, track in tracks.items()}
    mix_without(tracks, "guitar")
    for name, track in tracks.items():
        np.testing.assert_array_equal(track, before[name])


def test_si_la_suma_pasa_de_0_dbfs_baja_el_nivel_sin_deformar():
    tracks = stems(drums=0.8, bass=0.8, vocals=0.8, guitar=0.2)
    raw = tracks["drums"] + tracks["bass"] + tracks["vocals"]
    assert np.abs(raw).max() > 1.0
    mix = mix_without(tracks, "guitar")
    assert np.abs(mix).max() == pytest.approx(1.0, abs=1e-6)
    ratio = mix / np.where(np.abs(raw) > 1e-3, raw, 1)
    assert np.ptp(ratio[np.abs(raw) > 0.1]) < 1e-4  # mismo factor en toda la señal


def test_si_la_suma_no_pasa_el_techo_no_se_cambia_el_nivel():
    tracks = stems(drums=0.1, bass=0.1, guitar=0.3)
    mix = mix_without(tracks, "guitar")
    np.testing.assert_allclose(mix, tracks["drums"] + tracks["bass"], atol=1e-6)


def test_mezcla_silenciosa_no_divide_por_cero():
    tracks = {"guitar": tone(880, 0.5), "drums": np.zeros((2, 100), np.float32)}
    tracks["guitar"] = tracks["guitar"][:, :100]
    mix = mix_without(tracks, "guitar")
    assert not np.any(mix)


def test_sin_la_pista_a_excluir_falla_claro():
    with pytest.raises(ValueError, match="guitar"):
        mix_without(stems(drums=0.1, bass=0.1), "guitar")


def test_si_solo_hay_guitarra_falla_claro():
    with pytest.raises(ValueError, match="otras pistas"):
        mix_without(stems(guitar=0.3), "guitar")


def test_pistas_de_distinto_largo_fallan():
    tracks = {"drums": tone(100, 0.1, 0.5), "guitar": tone(880, 0.1, 0.5)}
    tracks["bass"] = tone(220, 0.1, 0.4)
    with pytest.raises(ValueError, match="forma"):
        mix_without(tracks, "guitar")

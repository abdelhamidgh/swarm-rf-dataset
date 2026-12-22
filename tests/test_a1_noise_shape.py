import numpy as np
import pytest

from scripts.validate_a1_noise_shape import (
    NFFT,
    N_BOOT,
    normalize_psd,
    spectral_distance,
    window_psd,
    contiguous_runs,
    bootstrap_spectra,
    compare,
)


def test_identical_psd():
    p = np.linspace(1, 10, NFFT)
    assert spectral_distance(p, p) == pytest.approx(0)


def test_amplitude_scaling():
    p = np.linspace(1, 10, NFFT)
    assert spectral_distance(p, p * 25) == pytest.approx(
        0, abs=1e-12
    )


def test_different_spectral_shapes():
    a = np.ones(NFFT)
    b = np.linspace(1, 10, NFFT)
    assert spectral_distance(a, b) > 0


def test_known_spectral_distance():
    a = np.array([1.0, 1.0])
    b = np.array([0.5, 1.5])

    expected = np.sqrt(
        ((10 * np.log10(2)) ** 2
         + (10 * np.log10(2 / 3)) ** 2) / 2
    )

    assert spectral_distance(a, b) == pytest.approx(expected)


def test_awgn_vs_colored_noise():
    rng = np.random.default_rng(2026)

    x = (
        rng.standard_normal((512, 480))
        + 1j * rng.standard_normal((512, 480))
    )

    y = x[:, 1:] + 0.9 * x[:, :-1]

    white = window_psd(x, 60e6).mean(axis=0)
    colored = window_psd(y, 60e6).mean(axis=0)

    assert spectral_distance(white, colored) > 1.0


@pytest.mark.parametrize("p", [
    np.zeros(NFFT),
    -np.ones(NFFT),
    np.full(NFFT, np.nan),
    np.full(NFFT, np.inf),
])
def test_invalid_psd(p):
    with pytest.raises(ValueError):
        normalize_psd(p)


def test_psd_shape_mismatch():
    with pytest.raises(ValueError):
        spectral_distance(np.ones(256), np.ones(128))


def test_noise_gaps():
    starts = np.array([0, 480, 960, 5000, 5480])
    runs = np.array([0, 0, 0, 0, 0])

    segments = contiguous_runs(starts, runs, 480)

    assert [s.tolist() for s in segments] == [
        [0, 1, 2], [3, 4]
    ]


def test_run_boundaries():
    starts = np.array([0, 480, 960, 1440])
    runs = np.array([0, 0, 1, 1])

    segments = contiguous_runs(starts, runs, 480)

    assert [s.tolist() for s in segments] == [
        [0, 1], [2, 3]
    ]


def test_bootstrap_reproducibility():
    rng = np.random.default_rng(7)
    spectra = rng.uniform(0.5, 1.5, (64, NFFT))

    starts = np.arange(64) * 480
    runs = np.zeros(64, dtype=int)

    a, block_a, n_a, coverage_a, retained_a = bootstrap_spectra(
        spectra, starts, runs, 480,
        np.random.default_rng(2026)
    )

    b, block_b, n_b, coverage_b, retained_b = bootstrap_spectra(
        spectra, starts, runs, 480,
        np.random.default_rng(2026)
    )

    assert a.shape == (N_BOOT, NFFT)
    assert np.array_equal(a, b)
    assert block_a == block_b
    assert n_a == n_b
    assert coverage_a == coverage_b
    np.testing.assert_array_equal(retained_a, retained_b)
    used = block_a * n_a
    expected = spectra[:used].mean(axis=0)
    np.testing.assert_allclose(
        retained_a, expected, rtol=1e-7, atol=1e-10
    )
    assert coverage_a["used_windows"] == block_a * n_a
    assert coverage_a["used_windows"] + coverage_a["excluded_windows"] == 64
    assert 0 < coverage_a["coverage_pct"] <= 100
    assert coverage_a["excluded_shape_effect_db"] >= 0


def test_insufficient_blocks():
    spectra = np.ones((5, NFFT))
    starts = np.arange(5) * 480
    runs = np.zeros(5, dtype=int)

    with pytest.raises(ValueError):
        bootstrap_spectra(
            spectra, starts, runs, 480,
            np.random.default_rng(2026)
        )


def test_sampling_rate_mismatch():
    with pytest.raises(ValueError):
        compare({"fs": 60e6}, {"fs": 30e6})


def test_strict_pass_threshold():
    rec = {
        "fs": 60e6,
        "floor": 1.0,
        "psd": np.ones(NFFT),
        "retained_psd": np.ones(NFFT),
        "draws": np.ones((N_BOOT, NFFT)),
    }

    assert compare(rec, rec, 0.1)["passed"]
    assert not compare(rec, rec, 0.0)["passed"]


def test_retained_distance_is_separate_from_acceptance():
    flat = np.ones(NFFT)
    shaped = np.linspace(0.1, 2.0, NFFT)

    a = {
        "fs": 60e6,
        "floor": 1.0,
        "psd": flat,
        "retained_psd": flat,
        "draws": np.tile(flat, (N_BOOT, 1)),
    }
    b = {
        "fs": 60e6,
        "floor": 1.0,
        "psd": flat,
        "retained_psd": shaped,
        "draws": np.tile(shaped, (N_BOOT, 1)),
    }

    result = compare(a, b, limit=0.1)

    assert result["distance_db"] == pytest.approx(0.0)
    assert result["retained_distance_db"] > 0.1
    assert result["retained_distance_db"] == pytest.approx(
        result["ci_low_db"]
    )
    assert result["retained_distance_db"] == pytest.approx(
        result["ci_high_db"]
    )
    assert result["passed"]

"""B3 fading: known-truth tests (docs/validation/B3_fading.md; the frozen run is
scripts/validate_fading.py)."""
import os
import sys

import numpy as np
import pytest

from swarmrf.scenario.fading import rician_gain

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import validate_fading as vf  # noqa: E402


@pytest.mark.parametrize("k", vf.K_SET)
def test_k_power_shape_and_phase_come_back(k):
    h = vf.gains(k, np.random.default_rng(1))
    assert abs(vf.measured_k_db(h) - k) <= 0.5
    assert vf.shape_p_value(h, k) >= 0.001
    assert 0.97 <= np.mean(np.abs(h) ** 2) <= 1.03
    assert vf.phase_vector(h) < 0.05


def test_the_checks_notice_a_wrong_generator():
    h = vf.gains(10.0, np.random.default_rng(2))
    assert vf.measured_k_db(vf.gains(None, None)) == float("inf")        # off
    assert vf.shape_p_value(h, 11.0) < 0.001                              # K 1 dB off
    assert vf.phase_vector(np.abs(h)) > 0.05                              # no phase


def test_same_stream_same_gains_and_bad_k_is_refused():
    a, b = (vf.gains(10.0, np.random.default_rng(3), 5) for _ in range(2))
    assert np.array_equal(a, b) and len(set(a)) == 5
    with pytest.raises(ValueError):
        rician_gain(float("nan"), np.random.default_rng(0))


def test_logged_fade_is_the_power_change_of_every_message():
    assert max(vf.chain_errors(4, n=60)) <= 0.05


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_builds_differ_only_by_the_fading(tmp_path, mode):
    import make_demo_corpus
    r = vf.compare_builds(vf.demo_builds(make_demo_corpus.build(str(tmp_path / "c")), str(tmp_path), mode, 5))
    assert r["messages"] > 0 and r["no_overlaps"] and r["worst_error_db"] <= 0.05
    assert r["same_messages_and_places"] and r["gains_all_new"]


def test_lagged_jumps_by_hand():
    # bursts 0.15 s apart: pairs (0, 1) and (1, 2) are 0.1-0.3 s apart, and (0, 2) is 0.3 s
    j = vf.lagged_jumps([0.0, 0.15, 0.3, 0.301], [10.0, 12.0, 11.0, 30.0])
    assert sorted(np.round(j, 6)) == [1.0, 1.0, 2.0]                      # 30 dB is not in the main group


def test_clipping_is_found_only_when_the_extreme_code_repeats():
    rng = np.random.default_rng(6)
    x = np.round(300 * (rng.standard_normal(100_000) + 1j * rng.standard_normal(100_000))) / 2048
    mask = np.ones(len(x), bool)
    assert vf.clipped_share(x, mask) == 0.0
    c = np.clip(x.real, -0.2, 0.2) + 1j * x.imag
    assert vf.clipped_share(c, mask) > vf.CLIP_SHARE

"""The check script of the A6 new-recordings test (docs/validation/A6_rounding.md, section 9)."""
import importlib.util
import os
import sys

import numpy as np
import pytest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")


@pytest.fixture(scope="module")
def s():
    spec = importlib.util.spec_from_file_location(
        "validate_resnap_new_recordings", os.path.join(SCRIPTS, "validate_resnap_new_recordings.py"))
    m = importlib.util.module_from_spec(spec)
    before = list(sys.path)
    spec.loader.exec_module(m)
    sys.path[:] = before
    return m


GOOD = {"r1_on_grid_share": 1.0, "r2_on_empty_codes": 0, "r3b_b_vs_a_db": -0.25, "a1_selection_pre_resnap": True,
        "r4_gap_db": 0.01, "r4_v4b_rise_db": 3.0, "r4_v4b_error_db": 0.1, "r5_untouched_identical": True,
        "r6_msg_clip_share": 0.0, "r6_a_burst_cp_upper": 1e-7, "r7_wrong_file_raises": True}


def test_a_good_pair_passes(s):
    assert set(s.judge(GOOD).values()) == {"PASS"}


@pytest.mark.parametrize("rule, change", [
    ("N1", {"r1_on_grid_share": 0.9998}), ("N2", {"r2_on_empty_codes": 1}),
    ("N3", {"r3b_b_vs_a_db": 0.251}), ("N3", {"r3b_b_vs_a_db": float("nan")}),
    ("N4", {"a1_selection_pre_resnap": False}), ("N4", {"r4_gap_db": -0.51}),
    ("N4", {"r4_v4b_rise_db": 0.4}), ("N4", {"r4_v4b_error_db": 0.6}),
    ("N6", {"r5_untouched_identical": False}), ("N7", {"r6_msg_clip_share": 1e-6}),
    ("N7", {"r6_msg_clip_share": float("inf")}), ("N8", {"r7_wrong_file_raises": False})])
def test_each_broken_value_fails_only_its_rule(s, rule, change):
    got = s.judge({**GOOD, **change})
    assert [k for k, x in got.items() if x == "FAIL"] == [rule]


def test_the_hard_pair_counts_in_the_overall_verdict_only(s):
    assert s.verdicts(["PASS"] * 6) == ("PASS", "PASS")
    assert s.verdicts(["FAIL"] + ["PASS"] * 5) == ("FAIL", "PASS")
    assert s.verdicts(["PASS", "FAIL"] + ["PASS"] * 4) == ("FAIL", "FAIL")


def test_pairs_use_each_recording_once_and_two_drones(s):
    used = [r for p in s.PAIRS for r in p]
    assert len(used) == len(set(used)) == 12
    assert all(a[:3] != b[:3] for a, b in s.PAIRS)
    assert not set(used) & set(s.v.RECORDINGS)           # none of Phase A's recordings
    assert s.SEED not in (7, 20261217)


def quiet(n, rng, sd=2.0):
    return (sd * (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / 2048).astype(np.complex64)


def test_gain_step_finds_a_gain_change_and_ignores_bursts(s):
    fs, rng = 1e6, np.random.default_rng(1)
    x = quiet(1_000_000, rng)
    x[100_000:130_000] *= 30                             # a loud burst is not a gain change
    assert s.gain_step(x, fs)[0] < s.GAIN_STEP_DB
    x[400_000:] *= 10 ** (-7.3 / 20)
    step, at = s.gain_step(x, fs)
    assert abs(step - 7.3) < 0.7 and at == 0.4


def test_clipped_share_counts_only_inside_the_mask_and_only_real_limits(s):
    x = quiet(200_000, np.random.default_rng(2))
    mask = np.zeros(len(x), bool)
    mask[:50_000] = True
    assert s.clipped_share(x, mask) == 0.0               # the largest value occurs once: no limit
    x.real[:500] = 1.0
    assert s.clipped_share(x, mask) == pytest.approx(0.01)


@pytest.mark.parametrize("stage", ["measure", "run"])
def test_two_files_of_the_same_name_stop_both_stages(s, stage, tmp_path):
    for folder in ("one", "two"):
        (tmp_path / "new" / folder).mkdir(parents=True)
        (tmp_path / "new" / folder / "AIR_0010_02.dat").write_bytes(b"")
    work = tmp_path / "work"
    with pytest.raises(SystemExit, match="must be unique.*AIR_0010_02"):
        s.main([stage, "--new", str(tmp_path / "new"), "--used", str(tmp_path), "--work", str(work)])
    assert not work.exists()                             # stopped before anything was made


def test_different_names_pass_the_name_check(s):
    s.check_unique_names(["a/AIR_0010_02.dat", "b/AIR_0010_03.dat"])

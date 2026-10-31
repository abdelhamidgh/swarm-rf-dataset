"""Tests for the overlap mode (Member 1): drones may overlap, gaps = both quiet."""
import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.overlay import find_joint_gaps, overlap_overlay

FS = 60_000_000
MS = int(FS * 1e-3)          # samples in 1 ms


def _mask(n, bursts):
    m = np.zeros(n, dtype=bool)
    for a, b in bursts:
        m[a * MS:b * MS] = True
    return m


def _meta(name):
    return {"fs_hz": FS, "fc_hz": 2.4375e9, "drone": name}


def test_gaps_are_where_both_drones_are_quiet():
    n = 20 * MS
    m1 = _mask(n, [(0, 3), (10, 12)])       # drone 1 on 0-3 ms and 10-12 ms
    m2 = _mask(n, [(2, 5), (15, 16)])       # drone 2 on 2-5 ms and 15-16 ms
    gaps = find_joint_gaps(m1, m2, FS, min_gap_ms=0.5)
    got = [(g["start_sample"] // MS, g["end_sample"] // MS) for g in gaps]
    assert got == [(5, 10), (12, 15), (16, 20)]


def test_no_gap_contains_any_activity():
    rng = np.random.default_rng(0)
    n = 50 * MS
    m1 = rng.random(n // 1000) < 0.3
    m2 = rng.random(n // 1000) < 0.3
    m1, m2 = np.repeat(m1, 1000), np.repeat(m2, 1000)
    for g in find_joint_gaps(m1, m2, FS, min_gap_ms=0.5):
        s, e = g["start_sample"], g["end_sample"]
        assert not m1[s:e].any() and not m2[s:e].any()


def test_gaps_sorted_non_overlapping_and_long_enough():
    rng = np.random.default_rng(1)
    n = 600 * MS
    block = MS // 2                          # 0.5 ms blocks, on with probability 0.3
    m1 = np.repeat(rng.random(n // block) < 0.3, block)
    m2 = np.repeat(rng.random(n // block) < 0.3, block)
    gaps = find_joint_gaps(m1, m2, FS, min_gap_ms=0.5)
    assert gaps, "expected some gaps"
    for a, b in zip(gaps, gaps[1:]):
        assert a["end_sample"] <= b["start_sample"]
    for g in gaps:
        assert g["end_sample"] - g["start_sample"] >= int(0.5e-3 * FS)
        assert 0 <= g["start_sample"] < g["end_sample"] <= n


def test_short_quiet_stretches_are_dropped():
    n = 10 * MS
    # quiet stretch of 0.25 ms between two bursts must be dropped
    m = np.ones(n, dtype=bool)
    m[4 * MS:4 * MS + MS // 4] = False
    assert find_joint_gaps(m, np.zeros(n, dtype=bool), FS, 0.5) == []


def test_all_quiet_is_one_gap_and_all_active_is_none():
    n = 5 * MS
    quiet = np.zeros(n, dtype=bool)
    assert len(find_joint_gaps(quiet, quiet, FS, 0.5)) == 1
    busy = np.ones(n, dtype=bool)
    assert find_joint_gaps(busy, quiet, FS, 0.5) == []


def test_overlap_overlay_keeps_overlap_and_silences_gaps():
    n = 20 * MS
    rng = np.random.default_rng(2)
    iq1 = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64)
    iq2 = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64)
    m1 = _mask(n, [(0, 6)])
    m2 = _mask(n, [(4, 8)])                   # overlaps drone 1 during 4-6 ms
    combined, gaps, meta = overlap_overlay(iq1, m1, _meta("A"), iq2, m2, _meta("B"), Config())

    assert meta["overlap_fraction"] == pytest.approx(2 / 20)
    # in the overlap, both signals are present
    s, e = 4 * MS, 6 * MS
    assert np.allclose(combined[s:e], iq1[s:e] + iq2[s:e])
    # outside any activity the output is exactly zero (no noise at Level 0)
    assert not combined[8 * MS:].any()
    # every gap is silent in the combined stream
    for g in gaps:
        assert not combined[g["start_sample"]:g["end_sample"]].any()
    assert [(g["start_sample"], g["end_sample"]) for g in gaps] == [(8 * MS, 20 * MS)]


def test_sample_rate_mismatch_is_rejected():
    n = 4 * MS
    iq = np.zeros(n, dtype=np.complex64)
    m = np.zeros(n, dtype=bool)
    bad = {"fs_hz": FS // 2, "fc_hz": 2.4375e9, "drone": "B"}
    with pytest.raises(AssertionError):
        overlap_overlay(iq, m, _meta("A"), iq, m, bad, Config())


def test_process_pair_writes_gap_file_and_passes(tmp_path):
    import csv
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    from gap_file import process_pair
    from swarmrf.io import save_conditioned

    n = 40 * MS
    rng = np.random.default_rng(3)
    for name, bursts in [("A", [(0, 5), (20, 24)]), ("B", [(4, 8), (30, 33)])]:
        iq = (rng.normal(size=n) + 1j * rng.normal(size=n)).astype(np.complex64)
        save_conditioned(str(tmp_path / f"{name}.npz"), iq, _mask(n, bursts), _meta(name))

    out = tmp_path / "out"
    s = process_pair(str(tmp_path / "A.npz"), str(tmp_path / "B.npz"), str(out), "overlap")
    assert s["all_checks_passed"]
    assert s["n_gaps"] == 3                      # 8-20 ms, 24-30 ms, 33-40 ms
    with open(out / "gaps.csv") as f:
        assert len(list(csv.DictReader(f))) == 3
    assert (out / "gaps_check.png").exists()

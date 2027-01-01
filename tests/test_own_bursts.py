"""The drone's own bursts, one by one (realism.measure.own_burst_levels): known truth.

Bursts of noise-like signal at known levels over unit receiver noise, the activity mask made by the
pipeline's own conditioning.activity_mask, so the mask reaches past the edges as on real recordings."""
import csv
import json
import os
import subprocess
import sys

import numpy as np
import pytest

from swarmrf.conditioning import activity_mask
from swarmrf.realism import measure
from swarmrf.realism.measure import own_burst_levels, own_burst_summary

FS = 60e6
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = [(0.5, 25), (2, 10), (0.3, 15), (1, 8), (5, 30), (0.4, 20), (3, 12)]   # (ms, dB over the floor)


def recording(seed=1, plan=PLAN, total_s=0.06, gap_ms=(1, 4)):
    rng = np.random.default_rng(seed)
    n = int(total_s * FS)
    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)      # floor power 1
    truth, t = [], int(0.002 * FS)
    for dur_ms, lvl in plan:
        L = int(dur_ms * 1e-3 * FS)
        if t + L > n - int(0.002 * FS):
            break
        a = np.sqrt(10 ** (lvl / 10) / 2)
        x[t:t + L] += a * (rng.standard_normal(L) + 1j * rng.standard_normal(L))
        truth.append((t, t + L, lvl))
        t += L + int(rng.uniform(*gap_ms) * 1e-3 * FS)
    return x.astype(np.complex64), activity_mask(x, FS, 0.2, 5.0), truth


def test_known_levels_come_back():
    x, m, truth = recording(total_s=0.06)
    r = own_burst_levels(x, m, FS, 1.0)
    assert len(r) == len(truth) == len(PLAN)
    for b, (s, e, lvl) in zip(r, truth):
        assert b["trimmed"] and not b["at_edge"]
        assert abs(b["level_db"] - lvl) < 0.1
        if lvl >= 12:                         # strong bursts: the mask covers the whole burst
            assert b["start_s"] * FS <= s and b["end_s"] * FS >= e


def test_without_the_trim_short_strong_bursts_read_low(monkeypatch):
    # negative control: the mask reaches ~0.1 ms past each edge, so whole runs take in noise
    x, m, truth = recording(total_s=0.06)
    monkeypatch.setattr(measure, "OWN_TRIM_MS", 0.0)
    r = own_burst_levels(x, m, FS, 1.0)
    err = [b["level_db"] - lvl for b, (_, _, lvl) in zip(r, truth)]
    worst = min(err)
    assert worst < -1.0                       # e.g. the 0.3 ms burst at 15 dB


def test_gaps_order_and_first_burst():
    x, m, truth = recording(total_s=0.06)
    r = own_burst_levels(x, m, FS, 1.0)
    assert r[0]["gap_before_ms"] is None
    for prev, b in zip(r, r[1:]):
        assert b["start_s"] > prev["end_s"]
        assert b["gap_before_ms"] == pytest.approx((b["start_s"] - prev["end_s"]) * 1e3)


def test_short_runs_edges_and_below_floor_are_flagged():
    n = int(0.01 * FS)
    x = np.full(n, 0.5 + 0j, np.complex64)                  # power 0.25 everywhere
    m = np.zeros(n, bool)
    m[:3000] = True                                          # touches the start
    m[100000:100300] = True                                  # 5 us: too short to trim
    m[200000:260000] = True                                  # 1 ms, trimmed
    m[-5000:] = True                                         # touches the end
    x[200000:260000] = 2.0                                   # power 4
    r = own_burst_levels(x, m, FS, 1.0)
    assert [b["at_edge"] for b in r] == [True, False, False, True]
    assert [b["trimmed"] for b in r] == [False, False, True, False]
    assert r[1]["core_us"] == pytest.approx(r[1]["duration_us"])
    assert r[1]["level_db"] is None                          # 0.25 < floor 1
    assert r[2]["level_db"] == pytest.approx(10 * np.log10(3.0))
    assert r[2]["core_us"] == pytest.approx(1000 - 200)
    s = own_burst_summary(r)
    assert (s["n_bursts"], s["n_used"], s["n_at_edge"], s["n_not_trimmed"], s["n_below_floor"]) == (4, 1, 2, 3, 3)
    assert s["n_jumps"] == 0 and s["jump_abs_db_p50"] is None


def test_summary_jumps_skip_unusable_bursts():
    lv = [10.0, 12.0, None, 9.0, 8.0, 11.0]
    bursts = [{"level_db": v, "trimmed": True, "at_edge": False} for v in lv]
    bursts[4]["trimmed"] = False                             # breaks the chain on both sides
    s = own_burst_summary(bursts)
    assert s["n_used"] == 4 and s["n_jumps"] == 1            # only 10 -> 12
    assert s["jump_abs_db_p50"] == pytest.approx(2.0)


def test_bad_input_is_refused():
    x = np.ones(1000, np.complex64)
    with pytest.raises(ValueError):
        own_burst_levels(x, np.zeros(999, bool), FS, 1.0)
    with pytest.raises(ValueError):
        own_burst_levels(x, np.zeros(1000, bool), FS, 0.0)
    with pytest.raises(ValueError):
        own_burst_levels(x, np.zeros(1000, bool), FS, float("nan"))
    with pytest.raises(ValueError):
        own_burst_levels(np.zeros(0, np.complex64), np.zeros(0, bool), FS, 1.0)
    assert own_burst_levels(x, np.zeros(1000, bool), FS, 1.0) == []


def test_script_on_a_folder(tmp_path):
    names = []
    rows = []
    for k, floor_in_file in ((0, True), (1, False)):
        x, m, _ = recording(seed=10 + k, total_s=0.05)
        npz = tmp_path / f"rec{k}.npz"
        np.savez(npz, iq=x, mask=m, meta=np.array([{"fs_hz": FS}], dtype=object))
        name = f"TST_0010_0{k}"
        names.append(name)
        rows.append({"source_file": f"{name}.dat", "drone_model": "T", "condition": "clean",
                     "conditioned_npz_path": str(npz)})
    meas = tmp_path / "measured"
    meas.mkdir()
    (meas / "TST_0010_00.json").write_text(json.dumps({"floor_power": 1.0}))
    cat = tmp_path / "cat.csv"
    with open(cat, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    out = tmp_path / "out"
    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "measure_own_bursts.py"), "--catalog", str(cat),
                        "--measured", str(meas), "--out", str(out)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    with open(out / "summary.csv") as fh:
        summ = list(csv.DictReader(fh))
    assert [s["floor_from"] for s in summ] == ["measurement file", "measured here"]
    assert abs(float(summ[1]["floor_power"]) - 1.0) < 0.05
    for name in names:
        with open(out / f"{name}_own_bursts.csv") as fh:
            t = list(csv.DictReader(fh))
        assert len(t) >= 5
        lv = [float(b["level_db"]) for b in t]
        assert all(abs(a - b) < 0.15 for a, b in zip(lv, [l for _, l in PLAN]))
    assert (out / "summary.md").exists()

"""Whole-dataset shortcut checks v2 (scripts/check_whole_dataset_v2.py) on made-up data.

Rules (written before running):
  - v1's rules are unchanged (same fingerprint as v1's committed report); v2's config is v1's with
    only traffic_mode simulated
  - empty_mask counts what code_features counts; plain_round puts values on the grid, can land on an
    empty code and clips at the limits
  - far_windows_from_gaps: quiet, inside the gap list, at least FAR_MS from every message
  - G: noise features add nothing (inside delta_G); a planted level leak is caught
  - end to end: a clean made-up build passes W1, G, W2a, W3 and catches V1 (W1 and G), V4a, V4b and
    gives the reported rows; a background leak fails W1 and G
  - the pipeline with traffic_mode simulated gives the hook what v2 needs (messages, gap list, far windows)
  - rules first: no run without the rules file
"""
import importlib.util
import os
import sys

import numpy as np
import pytest

from swarmrf.config import Config

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)
_spec = importlib.util.spec_from_file_location("check_whole_dataset_v2",
                                               os.path.join(ROOT, "scripts", "check_whole_dataset_v2.py"))
v2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2)
import test_check_whole_dataset as t1                                    # noqa: E402

V1_FINGERPRINT = "sha256:142206d54a18d88c3365a10c7e26301e558ec89418f288c0ff2c3447ab8320e7"


class _Ch:
    def __init__(self, empty, rails=(-2048, 2047)):
        self.empty = set(empty)
        self.rails = rails


class _Conv:
    """Codes = value x 100 on both channels; code 7 never used; limits +-2000."""
    ch = {"i": _Ch([7], (-2000, 2000)), "q": _Ch([7], (-2000, 2000))}

    def to_codes(self, x):
        x = np.asarray(x)
        return x.real.astype(np.float64) * 100, x.imag.astype(np.float64) * 100

    def from_codes(self, ki, kq):
        return ((np.asarray(ki, np.float64) + 1j * np.asarray(kq, np.float64)) / 100).astype(np.complex64)


def test_v1_rules_unchanged_and_v2_config_differs_only_in_traffic():
    from swarmrf.realism import gates
    assert gates.rules_fingerprint(v2.cw.RULES) == V1_FINGERPRINT
    a = Config.from_yaml(os.path.join(ROOT, "configs", "whole_dataset_check.yaml"))
    b = Config.from_yaml(os.path.join(ROOT, "configs", "whole_dataset_check_v2.yaml"))
    da, db = vars(a), vars(b)
    assert {k for k in da if da[k] != db[k]} == {"traffic_mode"}
    assert (a.traffic_mode, b.traffic_mode) == ("per_gap", "simulated")


def test_empty_mask_and_plain_round():
    c = _Conv()
    x = (np.array([7.004, 2.0, 6.6, 3.2, 2500]) + 1j * np.array([1, 1, 1, 1, 1])) / 100
    p = v2.plain_round(x, c)
    ci, cq = c.to_codes(p)
    assert np.allclose(ci, [7, 2, 7, 3, 2000]) and np.allclose(cq, 1)
    em = v2.empty_mask(p, c)
    assert list(em) == [True, False, True, False, False]
    assert v2.cw.code_features(p, c)[1] == pytest.approx(em.mean())


def test_far_windows_from_gaps():
    fs = 1e6
    n = 20000
    act = np.zeros(n, bool)
    act[:300] = act[10000:10300] = True
    gaps = [{"start_sample": 300, "end_sample": 10000}, {"start_sample": 10300, "end_sample": 20000}]
    ins = [{"inserted": True, "pkt_start": 5000, "pkt_end": 5300}, {"inserted": False, "skip_reason": "expired"}]
    far = v2.far_windows_from_gaps(n, act, ins, gaps, fs)
    assert far
    keep = int(v2.FAR_MS * 1e-3 * fs)
    for w0, d in far:
        assert not act[w0:w0 + 100].any()
        assert w0 + 100 <= 5000 - keep or w0 >= 5300 + keep
        assert any(g["start_sample"] <= w0 and w0 + 100 <= g["end_sample"] for g in gaps)
        assert d >= 1


def test_g_noise_inside_and_leak_caught():
    rng = np.random.default_rng(3)
    n = 3000
    g = np.repeat(np.arange(15), n // 15)
    C = rng.normal(size=(n, 3))
    y = rng.random(n) < 1 / (1 + np.exp(-1.5 * C[:, 0]))          # placement: the label follows C
    X = rng.normal(size=(n, 4))
    r = v2.g_with_delta(C, X, y, g, seed=1, n_perm=5, n_boot=200)
    assert v2.g_within(r, r["delta"])
    X2 = X.copy()
    X2[:, 0] += 1.0 * y
    r2 = v2.g_with_delta(C, X2, y, g, seed=1, n_perm=0, n_boot=200)
    assert v2.g_caught(r2, r["delta"])


def _fake_pair_v2(pid, rng, leak_db=0.0):
    p = t1._fake_pair(pid, rng, leak_db)
    n = len(p["final"])
    act = p["mask_a"] | p["mask_b"]
    d = np.diff(np.concatenate(([0], (~act).astype(int), [0])))
    p["gap_list"] = [{"start_sample": int(a), "end_sample": int(b)}
                     for a, b in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if b - a >= 600]
    p["name_a"] = "A"
    p["insertions"] = [r for r in p["insertions"] if r["inserted"]]     # the simulated log: messages only
    _ = n
    return p


def _collect(leak_db=0.0, n_pairs=12):
    col = v2.Collector2(Config(), seed=1, floors={"A": 0.09}, converters={"A": _Conv()}, log=lambda m: None)
    rng = np.random.default_rng(11)
    for k in range(n_pairs):
        col(f"P{k}", _fake_pair_v2(f"P{k}", rng, leak_db))
    return col


def _by(rows):
    out = {}
    for r in rows:
        out.setdefault(r["check"], []).append(r)
    return out


def test_end_to_end_clean_build():
    rows, ev = v2.judge(_collect(), seed=1, n_perm=10, n_perm_g=5, n_boot=200)
    by = _by(rows)
    assert all(r["result"] == "PASS" for r in by["W2a untouched"])
    for k in ("W3 12-bit grid", "V4a visible messages found", "V4b rounding off found", "G beyond the gap structure"):
        assert by[k][0]["result"] == "PASS", k
    assert by["W2b around messages"][0]["value"] == by["W2b around messages"][0]["value"]     # not nan
    assert ev["empty_codes_by_region"]["messages"]["samples"] > 0
    for k in ("W1 plain", "V4c rounded without the code table", "Gap structure alone", "By recording A: G"):
        assert by[k][0]["result"] == "reported"
    assert ev["n_recordings_a"] == 1


def test_end_to_end_leak_fails_w1_and_g():
    rows, _ = v2.judge(_collect(leak_db=3.0), seed=1, n_perm=10, n_perm_g=5, n_boot=200)
    by = _by(rows)
    assert by["W1 quiet-matched"][0]["result"] == "FAIL"
    assert by["G beyond the gap structure"][0]["result"] == "FAIL"


def test_simulated_traffic_gives_the_hook_what_v2_needs(tmp_path):
    import make_demo_corpus
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, traffic_mode="simulated")
    got = []
    run_batch(catalog, cfg, None, max_pairs=1, on_pair=lambda pid, p: got.append(p))
    p = got[0]
    n = len(p["final"])
    act = np.asarray(p["mask_a"][:n], bool) | np.asarray(p["mask_b"][:n], bool)
    assert any(r.get("inserted") for r in p["insertions"]) and p["gap_list"]
    near, far = v2.near_far_windows_v2(n, act, p["insertions"], p["gap_list"], float(p["fs"]),
                                       np.random.default_rng(0))
    assert len(near) == len(far) > 0


def test_rules_first(tmp_path):
    out = str(tmp_path / "report.md")
    with pytest.raises(SystemExit):
        v2.main(["--out", out])
    v2.main(["--write-rules", "--out", out])
    assert os.path.isfile(out)
    assert gates_fp(out) != V1_FINGERPRINT


def gates_fp(path):
    from swarmrf.realism import gates
    return gates._read_rules_file(path)[0]

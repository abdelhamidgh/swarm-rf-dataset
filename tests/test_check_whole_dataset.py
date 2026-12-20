"""The whole-dataset shortcut checks (scripts/check_whole_dataset.py) and the run_batch hook, on
made-up data with a known answer.

Rules (written before running):
  - auc equals scikit-learn's (ties count half); within strata, a between-strata confound is gone
  - assess: pure-noise features -> the interval inside 0.5 +- delta; a real difference -> caught
  - iq_features: a 2x amplitude moves the level features by exactly +6.02 dB and leaves the shape
    features as they are; an I/Q imbalance raises the mirror feature
  - code_features: on the grid -> 0 off; 0.3 code off -> all off; values on an empty code counted
  - untouched_differences: a change inside B's region or a message is allowed, anywhere else counted
  - near_far_windows: windows quiet, free of messages, near ones touching a message, far ones in
    gaps without one, distances matched within MATCH
  - run_batch's on_pair hook changes nothing (same labels), iq_dir None writes no file, the parts
    are given; with adc_bits 0 the final stream is the unrounded one
  - end to end on made-up pairs: a clean build passes W1, W2a, W3 and catches V4a/V4b; a planted
    level leak in the background fails W1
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
_spec = importlib.util.spec_from_file_location("check_whole_dataset",
                                               os.path.join(ROOT, "scripts", "check_whole_dataset.py"))
w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w)


def test_auc_matches_sklearn_with_ties():
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(0)
    y = rng.random(500) < 0.3
    s = np.round(rng.random(500) + 0.3 * y, 1)                 # many ties
    assert w.auc(y, s) == pytest.approx(roc_auc_score(y, s), abs=1e-12)


def test_strata_remove_a_between_group_confound():
    rng = np.random.default_rng(1)
    strata = np.repeat([0, 1], 1000)
    y = rng.random(2000) < np.where(strata == 1, 0.8, 0.2)    # the label rate differs by group
    s = strata + 0.01 * rng.random(2000)                      # the score knows only the group
    assert w.auc(y, s) > 0.75
    assert w.auc(y, s, strata) == pytest.approx(0.5, abs=0.05)


def _groups(n_groups=20, per=300, shift=0.0, seed=2):
    rng = np.random.default_rng(seed)
    g = np.repeat(np.arange(n_groups), per)
    y = rng.random(len(g)) < 0.4
    X = rng.normal(size=(len(g), 4))
    X[:, 0] += shift * y
    return X, y, g


def test_assess_noise_is_chance_and_a_difference_is_caught():
    X, y, g = _groups()
    r = w.assess(X, y, g, seed=3, n_perm=20, n_boot=200)
    assert w.within(r, r["delta"])
    X2, y2, g2 = _groups(shift=0.5)
    r2 = w.assess(X2, y2, g2, seed=3, n_perm=0, n_boot=200)
    assert w.caught(r2, r["delta"])


def test_iq_features_level_and_shape():
    rng = np.random.default_rng(4)
    x = ((rng.normal(size=60000) + 1j * rng.normal(size=60000)) * 0.1).astype(np.complex64)
    f1, f2 = w.iq_features(x, 60e6, floor=0.02), w.iq_features(2 * x, 60e6, floor=0.02)
    lvl = [w.IQ_NAMES.index(k) for k in ("power_db", "block_p10_db", "block_p50_db", "block_p90_db",
                                         "p10_over_floor_db", "p50_over_floor_db", "power_over_floor_db")]
    assert np.allclose(f2[lvl] - f1[lvl], 20 * np.log10(2), atol=1e-4)
    rest = [k for k in range(len(w.IQ_NAMES)) if k not in lvl]
    assert np.allclose(f2[rest], f1[rest], atol=1e-4)
    i, q = x.real, x.imag
    y = (i + 1j * 1.1 * (q * np.cos(0.1) + i * np.sin(0.1))).astype(np.complex64)   # I/Q imbalance
    m = w.IQ_NAMES.index("mirror")
    assert w.iq_features(y, 60e6)[m] > 3 * w.iq_features(x, 60e6)[m]


class _Ch:
    def __init__(self, empty):
        self.empty = set(empty)


class _Conv:
    """Codes = value x 100 on both channels; code 7 never used."""
    ch = {"i": _Ch([7]), "q": _Ch([7])}

    def to_codes(self, x):
        x = np.asarray(x)
        return x.real.astype(np.float64) * 100, x.imag.astype(np.float64) * 100


def test_code_features():
    c = _Conv()
    k = np.array([1, 2, 3, -4, 5], float)
    on = (k + 1j * k) / 100
    assert list(w.code_features(on, c)) == [0.0, 0.0]
    assert w.code_features(on + 0.003, c)[0] == 1.0
    e = np.array([7, 2, 3, 2]) / 100 + 0j
    assert w.code_features(e, c)[1] == pytest.approx(0.25)


def test_untouched_differences():
    a = (np.arange(100) * (1 + 1j)).astype(np.complex64)
    mb = np.zeros(100, bool)
    mb[10:20] = True
    ins = [{"inserted": True, "pkt_start": 50, "pkt_end": 60}, {"inserted": False}]
    f = a.copy()
    f[15] += 1                     # inside B's region
    f[55] += 1                     # inside a message
    assert w.untouched_differences(f, a, mb, ins) == (0, 80)
    f[90] += 1
    assert w.untouched_differences(f, a, mb, ins)[0] == 1


def test_near_far_windows_are_clean_and_matched():
    fs = 1e6                                        # 0.1 ms = 100 samples
    n = 20000
    act = np.zeros(n, bool)
    for s in range(0, n, 2000):
        act[s:s + 300] = True                       # a burst every 2 ms
    ins, rng = [], np.random.default_rng(5)
    for k, s in enumerate(range(0, n, 2000)):
        g0, g1 = s + 300, min(n, s + 2000)
        rec = {"gap_start": g0, "gap_end": g1, "inserted": k % 2 == 0}
        if rec["inserted"]:
            p = int(rng.integers(g0 + 150, g1 - 450))
            rec.update(pkt_start=p, pkt_end=p + 230)
        ins.append(rec)
    near, far = w.near_far_windows(n, act, ins, fs, np.random.default_rng(6))
    assert len(near) == len(far) > 0 and len(set(far)) == len(far)
    msg = w.message_mask(n, ins)
    act_idx = np.flatnonzero(act)
    for a0, b0 in zip(near, far):
        for w0 in (a0, b0):
            assert not act[w0:w0 + 100].any() and not msg[w0:w0 + 100].any()
        assert msg[max(0, a0 - 1)] or msg[min(n - 1, a0 + 100)]            # touches a message
        da, db = w._distance(a0, a0 + 100, act_idx), w._distance(b0, b0 + 100, act_idx)
        assert max(da, db) / min(da, db) <= w.MATCH + 1e-9


def test_run_batch_hook_changes_nothing(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    lab1, ins1, _ = run_batch(catalog, cfg, str(tmp_path / "iq"))
    got = []
    lab2, ins2, _ = run_batch(catalog, cfg, None, on_pair=lambda pid, p: got.append((pid, p)))
    assert lab1.equals(lab2) and ins1.equals(ins2)
    assert not (tmp_path / "iq2").exists()
    assert len(got) == lab1["source_pair"].nunique()
    pid, p = got[0]
    for k in ("rec_a", "rec_b", "name_a", "name_b", "a", "b", "mask_a", "mask_b", "gap_list", "fs",
              "background", "unrounded", "final", "insertions", "rows"):
        assert k in p
    assert p["final"] is p["unrounded"]                       # adc_bits 0: nothing rounded
    assert len(p["rows"]) == int((lab1["source_pair"] == pid).sum())


def _fake_pair(pid, rng, leak_db=0.0, fs=1e6, n=60000, ex=1500):
    """A made-up one_real pair on a grid of 1/100: A's noise everywhere, B in its region, messages
    in quiet gaps, the final stream rounded to the grid (rounding on)."""
    a = (np.rint(rng.normal(size=n) * 300) + 1j * np.rint(rng.normal(size=n) * 300)) / 100
    a = a.astype(np.complex64)
    ma, mb = np.zeros(n, bool), np.zeros(n, bool)
    for s in range(0, n, 3000):
        ma[s:s + 400] = True
    for s in range(1500, n, 6000):
        mb[s:s + 300] = True
    bg = a.copy()
    bg[mb] = (np.rint(rng.normal(size=mb.sum()) * 900) + 1j * np.rint(rng.normal(size=mb.sum()) * 900)) / 100
    act = ma | mb
    ins, rows = [], []
    idx = np.flatnonzero(~act)
    unr = bg.copy()
    d = np.diff(np.concatenate(([0], (~act).astype(int), [0])))
    for g0, g1 in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
        if g1 - g0 < 600:
            continue
        rec = {"gap_start": int(g0), "gap_end": int(g1), "inserted": bool(rng.random() < 0.4)}
        if rec["inserted"]:
            p = int(rng.integers(g0 + 100, g1 - 330))
            rec.update(pkt_start=p, pkt_end=p + 230)
            t = np.arange(230)
            unr[p:p + 230] += (3 * np.exp(1j * (0.3 * t + rng.random() * 6))).astype(np.complex64)
        ins.append(rec)
    fin = ((np.rint(unr.real * 100) + 1j * np.rint(unr.imag * 100)) / 100).astype(np.complex64)
    fin[~w.message_mask(n, ins)] = bg[~w.message_mask(n, ins)]
    msg = w.message_mask(n, ins)
    for k, s in enumerate(range(0, n - ex + 1, ex)):
        lab = bool(msg[s:s + ex].any())
        rows.append({"start_sample": s, "end_sample": s + ex, "interdrone_present": lab})
        if lab and leak_db:                          # a side effect: the background is louder
            g = np.float32(10 ** (leak_db / 20))
            bg[s:s + ex] *= g
    _ = idx
    return {"rec_a": pid + "a", "rec_b": pid + "b", "name_a": "A", "name_b": "B", "a": a, "b": a,
            "mask_a": ma, "mask_b": mb, "gap_list": [], "fs": fs, "background": bg, "unrounded": unr,
            "final": fin, "insertions": ins, "rows": rows}


def _collect(leak_db=0.0, n_pairs=12):
    col = w.Collector(Config(), seed=1, floors={"A": 0.09}, converters={"A": _Conv()}, log=lambda m: None)
    rng = np.random.default_rng(11)
    for k in range(n_pairs):
        col(f"P{k}", _fake_pair(f"P{k}", rng, leak_db))
    return col


def test_end_to_end_clean_build():
    rows, ev = w.judge(_collect(), seed=1, n_perm=10, n_boot=200)
    by = {}
    for r in rows:
        by.setdefault(r["check"], []).append(r)
    assert all(r["result"] == "PASS" for r in by["W2a untouched"])
    assert by["W3 12-bit grid"][0]["result"] == "PASS"
    assert by["V4a visible messages found"][0]["result"] == "PASS"
    assert by["V4b rounding off found"][0]["result"] == "PASS"
    assert ev["code_share_means"]["final"][0] == 0.0           # everything on the grid
    assert ev["n_pairs"] == 12


def test_end_to_end_leak_fails_w1():
    rows, _ = w.judge(_collect(leak_db=3.0), seed=1, n_perm=10, n_boot=200)
    w1 = next(r for r in rows if r["check"] == "W1 quiet-matched")
    assert w1["result"] == "FAIL" and w1["value"] > 0.6


def test_rules_first(tmp_path):
    out = str(tmp_path / "report.md")
    with pytest.raises(SystemExit):
        w.main(["--out", out, "--config", os.path.join(ROOT, "configs", "default.yaml")])
    w.main(["--write-rules", "--out", out])
    assert os.path.isfile(out)

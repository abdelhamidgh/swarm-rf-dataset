"""The W1 diagnosis (scripts/diagnose_w1.py): gap structure and the analysis on made-up data."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import diagnose_w1 as d                                                  # noqa: E402

FS = 60e6


def test_context_features():
    act = np.zeros(1000, bool)
    act[100:200] = True
    act[600:650] = True
    gaps = [(0, 100), (200, 600), (650, 1000)]
    c = d.context_features(50, 700, act, gaps, FS)
    assert abs(c[0] - np.mean(~act[50:700])) < 1e-12
    assert c[1] == 3
    assert c[2] == (50 + 400 + 50) / FS * 1e3
    assert c[3] == 400 / FS * 1e3
    assert c[4] == 2


def _data(side_effect, seed=0, n_pairs=28, per=400):
    rng = np.random.default_rng(seed)
    X, C, y, g = [], [], [], []
    for p in range(n_pairs):
        for _ in range(per):
            longest = rng.uniform(0, 5)
            q = min(1.0, longest / 5 + rng.uniform(0, 0.3))
            lab = rng.random() < 0.15 + 0.15 * longest        # placement: longer gaps hold more messages
            c = np.array([q, rng.integers(0, 4), longest + rng.uniform(0, 1), longest, rng.integers(0, 3)])
            x = rng.standard_normal(len(d.cw.IQ_NAMES))
            x[5] = 1 - q + 0.05 * rng.standard_normal()       # busy share follows the quiet share
            x[13] = longest + 0.3 * rng.standard_normal()     # a band feature that sees the gaps
            if side_effect and lab:
                x[0] += 1.0                                    # a real level side effect
            X.append(x)
            C.append(c)
            y.append(lab)
            g.append(f"p{p}")
    return X, C, y, g


def test_placement_only_is_explained_by_the_gap_structure():
    r = d.analyse(*_data(False))
    assert r["D_context_only_plain"]["auc"] > 0.65
    g = r["G_added_by_background"]
    assert abs(g["auc"]) < 0.01 and g["interval"][1] < 0.015


def test_a_side_effect_survives_placement_matching():
    r = d.analyse(*_data(True))
    assert r["G_added_by_background"]["interval"][0] > 0.05
    assert r["C_single_features"][0]["feature"] == "power_db"


def test_report_written(tmp_path):
    r = d.analyse(*_data(False, n_pairs=6, per=80))
    p = tmp_path / "x.md"
    d.write_md(str(p), r)
    t = p.read_text()
    assert "exploratory" in t and "| A W1" in t

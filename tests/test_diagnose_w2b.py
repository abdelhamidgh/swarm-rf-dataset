"""The W2b diagnosis (scripts/diagnose_w2b.py): side of a burst, matching, and the analysis on made-up data."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import diagnose_w2b as d                                                 # noqa: E402


def test_side_and_distance():
    act = np.zeros(1000, bool)
    act[100:200] = True
    act[800:900] = True
    idx = np.flatnonzero(act)
    assert d.side_and_distance(210, 310, idx) == ("after", 11.0)        # 199 is the last active sample
    assert d.side_and_distance(650, 750, idx) == ("before", 51.0)
    assert d.side_and_distance(0, 50, np.array([], int))[0] == "none"


def test_match_keeps_the_side():
    near = [(0, "before_msg", "after", 100.0), (1, "after_msg", "before", 100.0)]
    far = [(10, "before", 100.0), (11, "after", 105.0), (12, "after", 400.0)]
    m = dict(d.match(near, far, np.random.default_rng(0), use_side=True))
    assert m == {0: 1, 1: 0}
    m2 = d.match(near, far[2:], np.random.default_rng(0), use_side=True)
    assert m2 == []                                                     # 400 is too far, no 'before' left


def _sets(seed=0, n_pairs=20, per=60):
    """Near windows before messages sit after a burst (a tail: feature 0 raised); far windows are matched on
    distance only in A (half after, half before a burst), on side and distance in C."""
    rng = np.random.default_rng(seed)
    k = len(d.cw.IQ_NAMES)

    def feat(side):
        x = rng.normal(size=k)
        if side == "after":
            x[0] += 2.0                                                   # the real burst's tail
        return x
    A, C = [], []
    for p in range(n_pairs):
        near = [("before_msg" if j % 2 == 0 else "after_msg") for j in range(per)]
        nside = ["after" if kd == "before_msg" else rng.choice(["after", "before"]) for kd in near]
        A += [(feat(s), True, f"p{p}", f"r{p % 4}", kd, s) for kd, s in zip(near, nside)]
        fside = [rng.choice(["after", "before"], p=[0.25, 0.75]) for _ in near]
        A += [(feat(s), False, f"p{p}", f"r{p % 4}", "far", s) for s in fside]
        for kd, s in zip(near, nside):
            C.append((feat(s), True, f"p{p}", f"r{p % 4}", kd, s))
            C.append((feat(s), False, f"p{p}", f"r{p % 4}", "far", s))
    return {"A": A, "C": C}


def test_analysis_finds_the_side_effect():
    r = d.analyse(_sets())
    assert r["A_v2_matching"]["auc"] > 0.55
    assert abs(r["C_side_and_distance"]["auc"] - 0.5) < 0.04
    assert r["B_before_msg"]["auc"] > r["B_after_msg"]["auc"]
    e = r["E_share_after_a_burst"]
    assert e["A_near_before_msg"] == 1.0 and e["C_near"] == e["C_far"]
    assert r["F_single_features"][0]["feature"] == d.cw.IQ_NAMES[0]


def test_report_written(tmp_path):
    r = d.analyse(_sets(n_pairs=8, per=30))
    p = tmp_path / "x.md"
    d.write_md(str(p), r)
    t = p.read_text()
    assert "exploratory" in t and "| C matched on side AND distance" in t

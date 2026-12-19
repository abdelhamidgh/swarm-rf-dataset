"""The A4 held-out check (scripts/gate_a4_heldout.py) on made-up measurement files.

Pass rules (written before running):
  - ratio_bootstrap: the ratio of sums, and its spread close to the true spread of the ratio
    over repeated draws (within 30%); too few groups: no spread
  - blind mirror of random-bit messages through apply_receiver_flaws comes back within 1.73 x
    its spread of the applied value (and of 0 without flaws)
  - on files where each drone's two recordings are close: V2 and V2e PASS, V4a and V4b FAIL as
    required, V5 > 1, verdict PASS; a recording without a near-centre value is left out of V2-V5
  - a drone whose two recordings are far apart still passes V2 (its own margin)
  - a broken step (no flaws applied) is caught: V2e FAILS
  - the weakest real mirror (Mavic 2: 0.99657, 0.581 deg; its two recordings 0.0011 apart) with
    the official 10,000 messages: "no flaws" and "phase flipped" FAIL as required, V2 passes
  - rules first: no report without the rules file; changed rules refused
"""
import importlib.util
import json
import os

import numpy as np
import pytest

from swarmrf.realism import gates
from swarmrf.realism.receiver import apply_receiver_flaws

FS = 60e6
HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "gate_a4_heldout", os.path.join(os.path.dirname(HERE), "scripts", "gate_a4_heldout.py"))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

FLAT = {"filter_shape_mhz": list(np.linspace(-29.6, 29.4, 64)), "filter_shape_db": [0.0] * 64}


def _file(name, q_gain, phase, err=0.1):
    m = {"recording": name, "fs_hz": FS, "q_gain": q_gain, "iq_phase_deg": phase,
         "near_centre_error_est": err if q_gain is not None else None}
    m.update(FLAT)
    return m


def test_ratio_bootstrap():
    rng = np.random.default_rng(1)
    est = []
    for _ in range(200):
        den = rng.uniform(1, 2, 400)
        num = 0.01 * den + 0.05 * (rng.standard_normal(400) + 1j * rng.standard_normal(400))
        est.append(num.sum() / den.sum())
    true_spread = np.sqrt(np.mean(np.abs(np.array(est) - np.mean(est)) ** 2))
    den = rng.uniform(1, 2, 400)
    num = 0.01 * den + 0.05 * (rng.standard_normal(400) + 1j * rng.standard_normal(400))
    r = gates.ratio_bootstrap(num, den, rng=rng)
    assert r["estimate"] == pytest.approx(num.sum() / den.sum())
    assert r["rms_spread"] == pytest.approx(true_spread, rel=0.3)
    assert gates.ratio_bootstrap(num[:5], den[:5])["rms_spread"] is None
    with pytest.raises(ValueError):
        gates.ratio_bootstrap(num, den[:-1])


def test_blind_mirror_of_messages_comes_back():
    rng = np.random.default_rng(2)
    f = _file("X_00", 1.01, 1.5)
    msgs = g.make_messages(600, 3, FS)
    ours, s = g.measure_mirror([apply_receiver_flaws(m, f, FS) for m in msgs], FS, rng)
    assert abs(ours - g.rho_of(1.01, 1.5)) <= g.K95 * s
    none, s0 = g.measure_mirror(msgs, FS, rng)
    assert abs(none) <= g.K95 * s0


def _files(far=False):
    out = {}
    # mirrors larger than the real ones (0.02-0.03), so a few hundred messages are enough here;
    # the real-sized case (the weakest real mirror, 10,000 messages) has its own test below
    for d, (q, p) in {"AAA": (1.04, 2.5), "BBB": (0.97, 2.0), "CCC": (1.03, 3.0)}.items():
        dq, dp = (0.01, 0.6) if (far and d == "CCC") else (0.001, 0.05)
        out[f"{d}_00"] = _file(f"{d}_00", q, p)
        out[f"{d}_01"] = _file(f"{d}_01", q + dq, p + dp)
    out["ZZZ_00"] = _file("ZZZ_00", None, None)                    # no near-centre value
    out["ZZZ_01"] = _file("ZZZ_01", 1.03, 2.0)
    return out


def test_checks_pass_and_the_controls_fail():
    rows, ev = g.run_checks(_files(), FS, n=600, seed=5, log=lambda *a: None)
    by = {}
    for r in rows:
        by.setdefault(r["check"], []).append(r)
    assert len(by["V2"]) == 6 and len(by["V3"]) == 3 and ev["left_out"] == ["ZZZ"]
    assert all(r["result"] == "PASS" for r in by["V2"] + by["V2e"] + by["V5"])
    assert all(r["result"] == "FAIL" and r["expected"] == "FAIL" for r in by["V4a"] + by["V4b"])
    assert {r["recording"] for r in by["V4a"]} == {"AAA_00", "AAA_01", "BBB_00", "BBB_01", "CCC_00",
                                                   "CCC_01", "ZZZ_01"}            # not ZZZ_00
    assert all(gates.row_ok(r) for r in rows)


def test_a_drone_with_far_apart_recordings_uses_its_own_margin():
    rows, _ = g.run_checks(_files(far=True), FS, n=600, seed=6, log=lambda *a: None)
    v2 = [r for r in rows if r["check"] == "V2" and r["recording"].startswith("CCC")]
    assert len(v2) == 2 and all(r["result"] == "PASS" for r in v2)


def test_a_broken_step_is_caught(monkeypatch):
    monkeypatch.setattr(g, "apply_receiver_flaws", lambda m, f, fs: m)   # flaws not applied
    rows, _ = g.run_checks(_files(), FS, n=600, seed=7, log=lambda *a: None)
    assert any(r["check"] == "V2e" and r["result"] == "FAIL" for r in rows)
    assert not all(gates.row_ok(r) for r in rows)


def test_rules_first(tmp_path):
    d = tmp_path / "measured"
    d.mkdir()
    for name, m in _files().items():
        (d / f"{name}.json").write_text(json.dumps(m), encoding="utf-8")
    out = str(tmp_path / "A4.md")
    args = ["--measured", str(d), "--n-messages", "300", "--seed", "8", "--out", out]
    with pytest.raises(ValueError, match="write_pass_rules first"):
        g.main(args)
    g.main(args + ["--write-rules"])
    res = g.main(args)
    assert res["verdict"] == "PASS"
    text = open(out, encoding="utf-8").read()
    assert "FAIL (as required)" in text and str(tmp_path) not in text
    ev = json.load(open(tmp_path / "A4_receiver_flaws_heldout_evidence.json", encoding="utf-8"))
    assert ev["n_messages"] == 300 and len(ev["cases"]) == 6
    g.RULES = g.RULES[:-1]
    with pytest.raises(ValueError, match="cannot change"):
        g.main(args)


def test_the_weakest_real_mirror_is_detected_with_10000_messages():
    files = {"MAV_00": _file("MAV_00", 0.99657, 0.581, err=0.11),
             "MAV_01": _file("MAV_01", 0.99437, 0.593, err=0.11)}
    rows, ev = g.run_checks(files, FS, n=g.N_MESSAGES, seed=9, log=lambda *a: None)
    assert g.N_MESSAGES == 10000
    assert all(gates.row_ok(r) for r in rows), [r for r in rows if not gates.row_ok(r)]
    v4 = [r for r in rows if r["check"] == "V4a"]
    assert all(r["interval"][0] > r["margin"] for r in v4)            # clearly beyond, not just

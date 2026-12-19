"""The validation toolkit (realism.gates), Member 1.

Pass rules (written before running):
  - block bootstrap: on series with no / moderate / very strong relation between neighbours
    (AR(1), 0 / 0.5 / 0.9), its 95% interval holds the true mean in 90-99% / 90-99% / 88-99% of
    300 repeats; resampling single values holds it in fewer than 80% (0.5) and 50% (0.9) of them
  - fewer than 10 blocks: no interval, with the reason
  - margin: on 200 groups with a known spread between runs, within 10% of the true 95% margin;
    recordings without a value are skipped and listed
  - equivalence: inside passes, touching or crossing an edge fails
  - leave-one-out: no recording is ever in its own training set
  - reports: rules first, then the report (PASS); changed rules or no rules file: refused; a
    negative control that does not FAIL makes the verdict FAIL; no folder paths in the report
  - calibration on fake recordings: real vs real PASS, AWGN FAIL, a known-shifted copy FAIL
"""
import os

import numpy as np
import pytest

from swarmrf.realism import gates
from swarmrf.realism import testsignals as ts


def _ar1(n, phi, rng):
    e = rng.standard_normal(n)
    x = np.empty(n)
    x[0] = e[0] / np.sqrt(1 - phi ** 2)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


@pytest.mark.parametrize("phi,low_block,low_single", [(0.0, 0.90, 0.90), (0.5, 0.90, None), (0.9, 0.88, None)])
def test_block_bootstrap_holds_its_95_percent(phi, low_block, low_single):
    hit_b = hit_1 = 0
    reps = 300
    for r in range(reps):
        rng = np.random.default_rng(r)
        x = _ar1(2000, phi, rng)
        b = gates.block_bootstrap(x, None, n_boot=500, rng=rng)
        hit_b += b["low"] < 0 < b["high"]
        s = gates.block_bootstrap(x, 1, n_boot=500, rng=rng)
        hit_1 += s["low"] < 0 < s["high"]
    assert low_block <= hit_b / reps <= 0.99
    if phi == 0.5:
        assert hit_1 / reps < 0.80                                   # single values: too narrow
    if phi == 0.9:
        assert hit_1 / reps < 0.50
    if low_single is not None:
        assert hit_1 / reps >= low_single                            # unrelated values: both fine


def test_block_bootstrap_too_few_blocks_and_bad_input():
    b = gates.block_bootstrap(np.arange(50.0), 10)
    assert b["low"] is None and "only 5 blocks" in b["reason"]
    assert b["estimate"] == pytest.approx(24.5)
    with pytest.raises(ValueError):
        gates.block_bootstrap([1.0, np.nan, 2.0], 1)
    with pytest.raises(ValueError):
        gates.block_bootstrap([1.0, 2.0], 0)


def test_block_bootstrap_other_statistic():
    rng = np.random.default_rng(1)
    x = rng.standard_normal(5000)
    b = gates.block_bootstrap(x, 1, rng=rng, stat=np.median)
    assert b["estimate"] == pytest.approx(np.median(x))
    assert b["low"] < 0 < b["high"]


def test_suggest_block():
    rng = np.random.default_rng(2)
    assert gates.suggest_block(rng.standard_normal(5000)) == 1
    b = gates.suggest_block(_ar1(5000, 0.9, rng))
    assert 30 <= b <= 120                                           # 0.9^k < 0.05 at k = 29
    assert gates.suggest_block(np.ones(100)) == 1


def test_margin_matches_a_known_spread():
    # 200 groups; each run = the group's value + its own error of spread s; so one run minus
    # another has spread s * sqrt(2), and 95% of such differences are within 1.96 s sqrt(2)
    rng = np.random.default_rng(3)
    s = 0.5
    recs = {g: [float(mu + s * rng.standard_normal()) for _ in range(2)]
            for g, mu in enumerate(rng.uniform(-10, 10, 200))}
    m = gates.real_vs_real_margin(lambda v: v, recs)
    assert m["margin"] == pytest.approx(1.96 * s * np.sqrt(2), rel=0.10)
    assert m["low"] == -m["margin"] and m["high"] == m["margin"]
    assert m["n_groups"] == 200 and m["n_differences"] == 200


def test_margin_skips_recordings_without_a_value_and_loads_lazily():
    loaded = []

    def lazy(v):
        def load():
            loaded.append(v)
            return (v,)
        return load

    recs = {"A": [lazy(1.0), lazy(1.4)], "B": [lazy(5.0), lazy(None)], "C": [lazy(2.0), lazy(1.8), lazy(2.3)]}
    m = gates.real_vs_real_margin(lambda v: v, recs)
    assert m["skipped"] == ["B[1]"]
    assert m["n_groups"] == 2 and set(m["differences"]) == {"A", "C"}
    rms = np.sqrt(np.mean([0.4 ** 2, np.mean([0.2 ** 2, 0.3 ** 2, 0.5 ** 2])]))
    assert m["margin"] == pytest.approx(gates.Z95 * rms)
    assert m["largest_difference"] == pytest.approx(0.5)
    assert len(loaded) == 7
    with pytest.raises(ValueError):
        gates.real_vs_real_margin(lambda v: v, {"A": [1.0], "B": [None, 2.0]})


def test_held_out_check():
    rng = np.random.default_rng(4)
    ours = 1.0 + _ar1(3000, 0.5, rng)
    real = _ar1(3000, 0.5, rng)
    r = gates.held_out_check(lambda x: x, (ours,), (real,), rng=rng)
    assert r["difference"] == pytest.approx(ours.mean() - real.mean())
    lo, hi = r["interval"]
    assert lo < r["difference"] < hi and lo < 1.0 < hi
    one = gates.held_out_check(lambda x: float(np.mean(x)), (ours,), (real,))
    assert one["interval"] is None and "one number" in one["reason"]
    with pytest.raises(ValueError):
        gates.held_out_check(lambda x: None, (ours,), (real,))


def test_equivalence():
    assert gates.equivalent({"difference": 0.1, "interval": [-0.2, 0.4]}, 0.5)["pass"] is True
    assert gates.equivalent({"difference": 0.1, "interval": [-0.2, 0.5]}, 0.5)["pass"] is False
    assert gates.equivalent({"difference": 0.9, "interval": [0.6, 1.2]}, 0.5)["pass"] is False
    e = gates.equivalent({"difference": -0.2, "interval": None}, {"margin": 0.5})
    assert e["pass"] is True and e["basis"] == "point only"
    assert e["share_of_margin"] == pytest.approx(0.4)
    with pytest.raises(ValueError):
        gates.equivalent({"difference": 0.0, "interval": None}, 0.0)


def test_leave_one_out_never_trains_on_the_held_out_recording():
    rng = np.random.default_rng(5)
    recs = {f"R{i}": (rng.standard_normal(500) + i,) for i in range(4)}
    seen = []

    def build(training, held_out):
        seen.append((tuple(training), held_out))
        assert held_out not in training
        return (np.mean([recs[t][0].mean() for t in training]) + rng.standard_normal(500),)

    out = gates.leave_one_out(build, lambda x: x, recs, rng=rng)
    assert set(out) == set(recs) and len(seen) == 4
    for name, res in out.items():
        assert name not in res["trained_on"] and len(res["trained_on"]) == 3


RULES = [{"check": "V1 known truth", "metric": "q_gain error", "rule": "within 0.005"},
         {"check": "V4 negative control", "metric": "no flaw applied", "rule": "must FAIL"}]


def test_report_rules_first_then_report(tmp_path):
    path = str(tmp_path / "A9_test.md")
    with pytest.raises(ValueError, match="write_pass_rules first"):
        gates.write_gate_report("A9_test", {"rules": RULES, "rows": []}, path)
    gates.write_pass_rules("A9_test", RULES, path, owner="M1", title="A9 test step")
    text = open(path, encoding="utf-8").read()
    assert "Rules fingerprint: sha256:" in text and "within 0.005" in text
    rows = [{"check": "V1", "recording": "X", "value": 0.001, "margin": 0.005, "result": "PASS"},
            {"check": "V4", "recording": "X", "value": 0.03, "result": "FAIL", "expected": "FAIL"}]
    res = gates.write_gate_report("A9_test", {"rules": RULES, "rows": rows, "seed": 7,
                                              "measured": ["q_gain"], "assumed": ["none"]}, path)
    assert res["verdict"] == "PASS"
    text = open(path, encoding="utf-8").read()
    assert "**PASS**" in text and "FAIL (as required)" in text and "Rules written:" in text
    assert str(tmp_path) not in text and os.path.basename(str(tmp_path)) not in text


def test_report_refuses_changed_rules(tmp_path):
    path = str(tmp_path / "A9.md")
    gates.write_pass_rules("A9", RULES, path)
    changed = [dict(RULES[0], rule="within 0.01"), RULES[1]]
    with pytest.raises(ValueError, match="cannot change"):
        gates.write_gate_report("A9", {"rules": changed, "rows": []}, path)
    with pytest.raises(ValueError, match="missing"):
        gates.write_gate_report("A9", {"rows": []}, path)


def test_a_negative_control_that_passes_fails_the_verdict(tmp_path):
    path = str(tmp_path / "A9.md")
    gates.write_pass_rules("A9", RULES, path)
    rows = [{"check": "V1", "result": "PASS"},
            {"check": "V4", "result": "PASS", "expected": "FAIL"}]
    res = gates.write_gate_report("A9", {"rules": RULES, "rows": rows, "fix": "a stronger metric"}, path)
    assert res["verdict"] == "FAIL"
    text = open(path, encoding="utf-8").read()
    assert "PASS (should FAIL)" in text and "a stronger metric" in text
    assert gates.write_gate_report("A9", {"rules": RULES, "rows": []}, path)["verdict"] == "FAIL"


def test_fingerprint_changes_with_any_rule():
    a = gates.rules_fingerprint(RULES)
    assert a == gates.rules_fingerprint([dict(r) for r in RULES])
    assert a != gates.rules_fingerprint([RULES[1], RULES[0]])
    assert a != gates.rules_fingerprint([dict(RULES[0], metric="q_gain"), RULES[1]])


# calibration on fake recordings: each drone has a band at 1-5 MHz at its own level, the two
# runs 0.4 dB apart; the metric: per window, the band's share of the power (dB)
FS = 60e6


def _band_share_db(iq):
    w = 4096
    x = np.asarray(iq[:len(iq) // w * w]).reshape(-1, w)
    p = np.abs(np.fft.fft(x, axis=1)) ** 2
    f = np.fft.fftfreq(w, 1 / FS) / 1e6
    band = (f >= 1) & (f < 5)
    return 10 * np.log10(p[:, band].sum(axis=1) / p.sum(axis=1))


def _drone(level_db, seed):
    rng = np.random.default_rng(seed)
    n = int(0.05 * FS)
    noise = ts.receiver_noise(n, FS, rng)
    return (noise + ts.band_signal(n, FS, 1, 5, level_db, 1 / FS, rng),)


def test_calibration_real_passes_awgn_and_shifted_fail():
    recs = {"D1": [_drone(6.0, 1), _drone(6.4, 2)], "D2": [_drone(9.0, 3), _drone(9.4, 4)],
            "D3": [_drone(12.0, 5), _drone(12.4, 6)]}

    def louder_band(iq):                                             # the band 3 dB stronger
        return ts.apply_filter(iq, FS, [-30, 0.99, 1, 5, 5.01, 30], [0, 0, 3, 3, 0, 0])

    cal = gates.calibrate(_band_share_db, recs, louder_band, rng=np.random.default_rng(7), n_boot=300)
    assert cal["calibrated"] is True and cal["as_expected"] == 1.0
    assert len(cal["rows"]) == 9
    # each drone judged with the margin of the OTHER two drones
    vals = {g: [float(np.mean(np.asarray(_band_share_db(*r), np.float64))) for r in items]
            for g, items in recs.items()}
    for g in recs:
        d = [v[1] - v[0] for h, v in vals.items() if h != g]
        assert cal["margins"][g] == pytest.approx(gates.Z95 * np.sqrt(np.mean(np.square(d))))
    assert all(r["margin"] == cal["margins"][r["group"]] for r in cal["rows"])
    for r in cal["rows"]:
        if r["case"] == "real vs real":
            assert r["share_of_margin"] < 1
        else:
            assert r["share_of_margin"] > 1


# the A0 gate script on small made-up check outputs
def _gate_a0():
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location(
        "gate_a0", os.path.join(os.path.dirname(here), "scripts", "gate_a0.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _fake_checks(root, broken=False):
    import json
    import pandas as pd
    b, fl, fw, ms = (os.path.join(root, d) for d in ("band", "floor", "flaws", "measured"))
    for d in (b, fl, fw, ms):
        os.makedirs(d)
    pd.DataFrame([{"case": "nothing added", "found": "-", "on_frac": 0.0, "truth_on_frac": 0.0, "result": "PASS"},
                  {"case": "+2 to +12 MHz", "found": "+2.0 to +12.0", "on_frac": 0.5, "truth_on_frac": 0.5,
                   "result": "FAIL" if broken else "PASS"}]).to_csv(os.path.join(b, "band_check_known_truth.csv"), index=False)
    pd.DataFrame([{"case": "nothing added", "floor_vs_alone_db": 0.0, "density_vs_alone_db": 0.0},
                  {"case": "a band", "floor_vs_alone_db": 0.05, "density_vs_alone_db": 0.06}]).to_csv(
        os.path.join(fl, "floor_check_known_truth.csv"), index=False)
    recs = [f"{d}_00{i}" for d in ("AAA", "BBB", "CCC", "DDD") for i in (0, 1)]
    pd.DataFrame([{"recording": r, "no_band_mask_vs_floor_db": 1.5 if i == 0 else 0.0}
                  for i, r in enumerate(recs)]).to_csv(os.path.join(fl, "floor_check.csv"), index=False)
    kt, before, held = [], [], []
    for k, r in enumerate(recs):
        q0, p0 = 1.0 + 0.001 * k, 1.0
        before.append({"recording": r, "q_gain": q0, "iq_phase_deg": p0, "q_gain_wide": q0,
                       "iq_phase_deg_wide": p0, "q_gain_noise": 1.1, "iq_phase_deg_noise": -0.8})
        for method in ("bursts", "bursts, wide", "noise"):
            pq = (1.1 if method == "noise" else q0) * 1.03
            kt.append({"recording": r, "method": method, "predicted_q_gain": pq, "measured_q_gain": pq + 0.001,
                       "predicted_iq_phase_deg": 3.0, "measured_iq_phase_deg": 3.01, "result": "PASS"})
        held.append({"recording": r, "measurable": True, "0.6-2.2 MHz": 0.27, "0.6-3 MHz": 0.26,
                     "0.6-5 MHz": 0.25, "0.6-27 MHz": 0.8})
    pd.DataFrame(kt).to_csv(os.path.join(fw, "flaws_check_known_truth.csv"), index=False)
    pd.DataFrame(before).to_csv(os.path.join(fw, "flaws_check.csv"), index=False)
    pd.DataFrame(held).to_csv(os.path.join(fw, "flaws_held_out.csv"), index=False)
    for k, r in enumerate(recs):
        m = {"recording": r, "fs_hz": 60e6, "duration_s": 2.0, "floor_power": 0.01 * (1 + k % 2 * 0.1),
             "floor_density": 0.001, "dc_offset_db": -20.0 + k % 2, "band_on_frac": 0.5, "q_gain": 1.0 + 0.001 * k,
             "iq_phase_deg": 1.0, "image_rejection_db": 40.0, "filter_edge_db": 1.0, "burst_db_above_floor_p50": 30.0}
        with open(os.path.join(ms, f"{r}.json"), "w", encoding="utf-8") as fh:
            json.dump(m, fh)
    return ["--band-check", b, "--floor-check", fl, "--flaws-check", fw, "--measured", ms]


def test_gate_a0_rules_first_then_pass(tmp_path):
    g = _gate_a0()
    args = _fake_checks(str(tmp_path)) + ["--out", str(tmp_path / "A0.md")]
    with pytest.raises(ValueError, match="write_pass_rules first"):
        g.main(args)
    g.main(args + ["--write-rules"])
    res = g.main(args)
    assert res["verdict"] == "PASS"
    text = open(tmp_path / "A0.md", encoding="utf-8").read()
    assert "V3 margin: q_gain (near centre)" in text and "FAIL (as required)" in text
    assert str(tmp_path) not in text
    import json
    margins = json.load(open(tmp_path / "A0_margins.json", encoding="utf-8"))["margins"]
    assert margins["q_gain (near centre)"]["n_drones"] == 4
    assert margins["q_gain (near centre)"]["margin"] == pytest.approx(gates.Z95 * 0.001)


def test_gate_a0_fails_on_a_failed_check_and_refuses_new_rules(tmp_path):
    g = _gate_a0()
    args = _fake_checks(str(tmp_path), broken=True) + ["--out", str(tmp_path / "A0.md")]
    g.main(args + ["--write-rules"])
    assert g.main(args)["verdict"] == "FAIL"
    g.RULES = g.RULES[:-1]                                           # a rule dropped after the run
    with pytest.raises(ValueError, match="cannot change"):
        g.main(args)


def test_calibration_needs_two_groups_and_takes_a_fixed_margin():
    one = {"D1": [_drone(6.0, 1), _drone(6.4, 2)]}
    with pytest.raises(ValueError, match="two groups"):
        gates.calibrate(_band_share_db, one, lambda x: x)
    def louder_band(iq):
        return ts.apply_filter(iq, FS, [-30, 0.99, 1, 5, 5.01, 30], [0, 0, 3, 3, 0, 0])

    cal = gates.calibrate(_band_share_db, one, louder_band, margin=0.5, n_boot=200)
    assert cal["margins"] == {"D1": 0.5}
    assert [r["result"] for r in cal["rows"]] == ["PASS", "FAIL", "FAIL"]

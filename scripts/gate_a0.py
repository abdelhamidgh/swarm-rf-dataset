#!/usr/bin/env python3
"""The A0 gate report: the measurements (find_band, measure_floor, measure_receiver_flaws).

Two steps, so the rules are fixed before the run:
  1. python ../scripts/gate_a0.py --write-rules      writes docs/validation/A0_measurements.md
                                                      (the rules only): commit it
  2. python ../scripts/gate_a0.py                     writes the whole report (refused if the
                                                      rules differ from step 1's) and
                                                      docs/validation/A0_margins.json

Step 2 reads what the checks already wrote (run from src, as they were):
  band_check/   (check_find_band.py)    V1 and V4 of find_band
  floor_check/  (check_floor.py)        V1 and V5 of measure_floor
  flaws_check/  (check_flaws.py)        V1, V2, V4 and V5 of measure_receiver_flaws
  ../configs/realism/measured/          V3: the real-vs-real margins of the measured values,
                                        for the later steps (also in A0_margins.json)
Most of A0's checks ran before this toolkit existed; their rules were written before those
runs (in the check scripts and tests/test_measure.py) and are quoted here. V3 is new.

Usage (from the src folder):
    python ../scripts/gate_a0.py --write-rules
    python ../scripts/gate_a0.py
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.realism import gates                                     # noqa: E402

STEP = "A0_measurements"
TITLE = "A0 measurements (find_band, measure_floor, measure_receiver_flaws)"
MIN_DRONES = 4                       # V3: a margin needs at least this many drones' pairs

RULES = [
    {"check": "V1 known truth: find_band",
     "metric": "fake bands in the real noise of DIS_0010_00 (11 cases) and nothing added "
               "(check_find_band part A)",
     "rule": "edges within 0.5 MHz, on-time within 0.05, moments right >= 95% at >= 6 dB "
             "(>= 90% below), strength within 0.5 dB, timing_reliable never true below 95% "
             "right; nothing added: no band (written before the run: tests/test_measure.py)"},
    {"check": "V1 known truth: measure_floor",
     "metric": "the floor with fake bands vs the floor alone, DIS_0010_00 (6 cases; check_floor part A)",
     "rule": "every floor and floor_density within 0.2 dB of the floor alone (written before the run)"},
    {"check": "V1 known truth: measure_receiver_flaws",
     "metric": "a known extra flaw (q_gain 1.03, 2.0 deg) on each real recording, measured back "
               "(check_flaws part A; near centre, wide band and noise)",
     "rule": "q_gain within 0.005 and iq_phase within 0.2 deg of the exact stacked prediction "
             "(written before the run)"},
    {"check": "V2 held-out real: measure_receiver_flaws",
     "metric": "the near-centre mirror (0.6-2.2 MHz) of half the bursts predicted from the other "
               "half, 200 random splits (check_flaws part D); median over the measurable recordings "
               "of each recording's RMS error / RMS mirror size",
     "rule": "as written before the run: 0.6-3 and 0.6-5 MHz clearly better than 0.6-27 MHz; "
             "read here as: the median share of 0.6-5 MHz at most half that of 0.6-27 MHz"},
    {"check": "V3 real-vs-real margin",
     "metric": "two runs of the same drone (configs/realism/measured): floor (dB), floor density "
               "(dB per MHz), DC offset (dB), band on-time, q_gain, iq_phase_deg, "
               "image_rejection_db, filter_edge_db, the bursts' median loudness above the floor (dB)",
     "rule": f"margin = 1.96 x RMS of the differences (gates.real_vs_real_margin); each from >= "
             f"{MIN_DRONES} drones, else marked too few (FAIL). The margins are A0's output for the "
             "later steps: no pass rule on their size"},
    {"check": "V4 negative control: find_band",
     "metric": "find_band on the real noise with nothing added (check_find_band part A)",
     "rule": "'a band is found' must FAIL"},
    {"check": "V4 negative control: measure_receiver_flaws",
     "metric": "the V1 flaws check WITHOUT the extra flaw: the measured flaw vs the prediction "
               "with it (check_flaws parts A and B)",
     "rule": "must FAIL (outside 0.005 / 0.2 deg) for every recording and method"},
    {"check": "V5 ablation: measure_floor",
     "metric": "the floor without find_band's band mask vs the floor (check_floor part B)",
     "rule": "higher by more than 0.2 dB (the floor's tolerance) in at least one recording "
             "(set after check_floor had run: see the notes)"},
    {"check": "V5 ablation: measure_receiver_flaws",
     "metric": "the mirror measured over 0.6-27 MHz instead of near the centre, in the V2 test",
     "rule": "median share larger than near the centre's (set after check_flaws had run: see the notes)"},
]

V3_METRICS = {   # name: (value from a measurement file, unit)
    "floor (dB)": (lambda m: _db(m.get("floor_power")), "dB"),
    "floor density (dB per MHz)": (lambda m: _db(m.get("floor_density")), "dB"),
    "DC offset (dB)": (lambda m: m.get("dc_offset_db"), "dB"),
    "band on-time": (lambda m: m.get("band_on_frac"), "share"),
    "q_gain (near centre)": (lambda m: m.get("q_gain"), ""),
    "iq_phase_deg (near centre)": (lambda m: m.get("iq_phase_deg"), "deg"),
    "image_rejection_db (near centre)": (lambda m: m.get("image_rejection_db"), "dB"),
    "filter_edge_db": (lambda m: m.get("filter_edge_db"), "dB"),
    "bursts' median loudness above the floor (dB)": (lambda m: m.get("burst_db_above_floor_p50"), "dB"),
}


def _db(v):
    return 10 * np.log10(v) if v is not None and v > 0 else None


def _csv(folder, name):
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"{name} not found in the folder {os.path.basename(os.path.abspath(folder))}: "
                                "run the check script first")
    return pd.read_csv(path)


def v1_find_band(folder):
    t = _csv(folder, "band_check_known_truth.csv")
    rows = []
    for _, r in t.iterrows():
        rows.append({"check": "V1 find_band", "recording": f"DIS_0010_00 + {r['case']}",
                     "value": (f"found {r['found']}, on {r['on_frac']} (truth {r['truth_on_frac']})"
                               if r["case"] != "nothing added" else "no band"),
                     "margin": "see rule", "result": r["result"]})
    return rows, t


def v4_find_band(t):
    r = t[t["case"] == "nothing added"]
    found = len(r) == 1 and str(r.iloc[0]["found"]).strip() not in ("-", "", "nan")
    return [{"check": "V4 find_band", "recording": "DIS_0010_00, nothing added",
             "value": "a band found" if found else "no band found", "result": "PASS" if found else "FAIL",
             "expected": "FAIL", "note": "the check 'a band is found'"}]


def v1_floor(folder):
    t = _csv(folder, "floor_check_known_truth.csv")
    rows = []
    for _, r in t[t["case"] != "nothing added"].iterrows():
        e = max(abs(r["floor_vs_alone_db"]), abs(r["density_vs_alone_db"]))
        rows.append({"check": "V1 measure_floor", "recording": f"DIS_0010_00 + {r['case']}",
                     "value": f"floor {r['floor_vs_alone_db']:+.3f} dB, density {r['density_vs_alone_db']:+.3f} dB",
                     "margin": "0.2 dB", "result": "PASS" if e <= 0.2 else "FAIL"})
    return rows


def v5_floor(folder):
    t = _csv(folder, "floor_check.csv")
    d = t.set_index("recording")["no_band_mask_vs_floor_db"]
    worst = d.idxmax()
    return [{"check": "V5 measure_floor", "recording": "all 12",
             "value": f"up to {d.max():+.2f} dB ({worst})", "margin": "0.2 dB",
             "result": "PASS" if (d > 0.2).any() else "FAIL",
             "note": "without the band mask: " + ", ".join(f"{k} {v:+.2f}" for k, v in d.items())}]


TAGS = {"bursts": "", "bursts, wide": "_wide", "noise": "_noise"}


def v1_v4_flaws(folder):
    kt = _csv(folder, "flaws_check_known_truth.csv")
    before = _csv(folder, "flaws_check.csv").set_index("recording")
    v1, v4 = [], []
    for rec, g in kt.groupby("recording", sort=True):
        eg = (g["measured_q_gain"] - g["predicted_q_gain"]).abs()
        ep = (g["measured_iq_phase_deg"] - g["predicted_iq_phase_deg"]).abs()
        ok = (g["result"] == "PASS").all()
        v1.append({"check": "V1 measure_receiver_flaws", "recording": rec,
                   "value": f"worst error q_gain {eg.max():.4f}, phase {ep.max():.3f} deg",
                   "margin": "0.005 / 0.2 deg", "result": "PASS" if ok else "FAIL",
                   "note": "methods: " + "; ".join(g["method"])})
        fails = []
        for _, r in g.iterrows():
            tag = TAGS[r["method"]]
            qg, ph = before.loc[rec, "q_gain" + tag], before.loc[rec, "iq_phase_deg" + tag]
            fails.append(abs(qg - r["predicted_q_gain"]) > 0.005 or abs(ph - r["predicted_iq_phase_deg"]) > 0.2)
        v4.append({"check": "V4 measure_receiver_flaws", "recording": rec,
                   "value": f"{sum(fails)} of {len(fails)} methods outside", "margin": "0.005 / 0.2 deg",
                   "result": "FAIL" if all(fails) else "PASS", "expected": "FAIL",
                   "note": "without the extra flaw"})
    return v1, v4


def v2_v5_flaws(folder):
    t = _csv(folder, "flaws_held_out.csv")
    use = t[t["measurable"].astype(bool)]
    left = list(t.loc[~t["measurable"].astype(bool), "recording"])
    near, wide = float(use["0.6-5 MHz"].median()), float(use["0.6-27 MHz"].median())
    three = float(use["0.6-3 MHz"].median())
    note = f"{len(use)} recordings" + (f"; left out (not measurable): {', '.join(left)}" if left else "")
    v2 = [{"check": "V2 measure_receiver_flaws", "recording": "median of the measurable",
           "value": f"0.6-5 MHz {near:.1%}, 0.6-3 MHz {three:.1%}", "margin": f"half of 0.6-27 MHz ({wide / 2:.1%})",
           "result": "PASS" if near <= wide / 2 and three <= wide / 2 else "FAIL", "note": note}]
    v5 = [{"check": "V5 measure_receiver_flaws", "recording": "median of the measurable",
           "value": f"0.6-27 MHz {wide:.1%} vs 0.6-5 MHz {near:.1%}", "margin": "larger",
           "result": "PASS" if wide > near else "FAIL", "note": note}]
    per = {r["recording"]: (r["0.6-5 MHz"], r["0.6-27 MHz"]) for _, r in use.iterrows()}
    return v2, v5, near, wide, per


def v3_margins(measured):
    files = sorted(f for f in glob.glob(os.path.join(measured, "*.json")))
    recs = {}
    for f in files:
        with open(f, encoding="utf-8") as fh:
            m = json.load(fh)
        if "recording" not in m:
            continue
        drone = m["recording"].split("_")[0]
        recs.setdefault(drone, []).append(m)
    if not recs:
        raise FileNotFoundError("no measurement files: run measure_recordings.py first")
    rows, margins = [], {}
    for name, (fn, unit) in V3_METRICS.items():
        mg = gates.real_vs_real_margin(fn, {d: [(m,) for m in ms] for d, ms in recs.items()})
        ok = mg["n_groups"] >= MIN_DRONES
        margins[name] = {"margin": mg["margin"], "unit": unit, "n_drones": mg["n_groups"],
                         "largest_difference": mg["largest_difference"],
                         "differences": {d: v[0] for d, v in mg["differences"].items()},
                         "skipped": [s.split("[")[0] for s in mg["skipped"]]}
        rows.append({"check": f"V3 margin: {name}", "recording": f"{mg['n_groups']} drones",
                     "value": f"+-{mg['margin']:.4g} {unit}".strip(), "margin": "-",
                     "result": "PASS" if ok else "FAIL",
                     "note": f"largest difference {mg['largest_difference']:.4g}"
                             + (f"; no value: {', '.join(margins[name]['skipped'])}" if mg["skipped"] else "")
                             + ("" if ok else f"; too few (need {MIN_DRONES})")})
    names = {d: [m["recording"] for m in ms] for d, ms in recs.items()}
    info = {"fs_mhz": sorted({m.get("fs_hz", 0) / 1e6 for ms in recs.values() for m in ms}),
            "seconds": sorted({m.get("duration_s") for ms in recs.values() for m in ms
                               if m.get("duration_s") is not None})}
    return rows, margins, names, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--band-check", default="band_check")
    ap.add_argument("--floor-check", default="floor_check")
    ap.add_argument("--flaws-check", default="flaws_check")
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"))
    ap.add_argument("--out", default=None, help="report file (default docs/validation/A0_measurements.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run this script again "
              "without --write-rules to write the report.")
        return None

    b1, bt = v1_find_band(a.band_check)
    f1 = v1_floor(a.floor_check)
    w1, w4 = v1_v4_flaws(a.flaws_check)
    w2, w5, near, wide, per = v2_v5_flaws(a.flaws_check)
    m3, margins, names, info = v3_margins(a.measured)
    rows = b1 + f1 + w1 + w2 + m3 + v4_find_band(bt) + w4 + v5_floor(a.floor_check) + w5
    recs = sorted(r for v in names.values() for r in v)
    fs = "/".join(f"{v:g}" for v in info["fs_mhz"])
    lo_s, hi_s = (f"{min(info['seconds']):.2f}", f"{max(info['seconds']):.2f}") if info["seconds"] else ("?", "?")
    dur = f"{lo_s} s" if lo_s == hi_s else f"{lo_s}-{hi_s} s"
    runs = sorted({len(v) for v in names.values()})
    data = (f"{len(recs)} recordings ({', '.join(recs)}), {fs} MS/s, {dur} each; "
            f"{'/'.join(map(str, runs))} runs of each of {len(names)} drones. Known truth (V1) on the real noise of DIS_0010_00 (find_band, floor) "
            "and on every recording (flaws). Held out (V2): half of each recording's bursts, 200 random "
            "splits. Margins (V3) from the measurement files of configs/realism/measured.")
    effect = (f"V2: the near-centre mirror predicted with a median error of {near:.1%} of its size "
              f"(0.6-5 MHz) vs {wide:.1%} over 0.6-27 MHz (100% = no better than assuming no mirror); "
              "per recording (0.6-5 / 0.6-27 MHz): "
              + ", ".join(f"{k} {v[0]:.0%} / {v[1]:.0%}" for k, v in per.items()) + ".")
    notes = ("Two rules were set after their numbers were known, and are marked so: V5 of the floor "
             "(check_floor printed the floor without the band mask, with no pass rule) and V5 of the "
             "flaws (the reviewer's held-out test was known before the near-centre range was chosen). "
             "The V2 rule's 'clearly better' was written before the run; its reading (at most half) "
             "is written with this report. All other rules were written before their runs. "
             f"The V3 margins rest on {sum(len(v) * (len(v) - 1) // 2 for v in names.values())} pairs of runs "
             f"({len(names)} drones; the near-centre flaws on one drone fewer where a recording has no "
             "near-centre value, AIR_0010_00 now): with more recordings per drone they get "
             "firmer; rerun this script then. The floor differs between runs mostly with the drone's "
             "bursts (each recording is normalised to an average power of 1), so its margin is not a "
             "receiver difference.")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect,
        "seed": "check_flaws: 0 (bootstrap), 2026 (splits)", "config": "default.yaml (measurement scripts' defaults)",
        "measured": ["noise floor, bands and their on-times, I/Q flaws and filter shape of every recording",
                     "the real-vs-real margins (V3)"],
        "assumed": ["the receivers' flat part (+-14 MHz) has the same shape in every recording (seen: "
                    "within about 0.5 dB), used by the always-on check",
                    "between two runs, differences are spread normally around 0 (for the margin from "
                    "6 differences)"],
        "notes": notes, "fix": "fix the measurement that failed, then rerun its check and this script"},
        a.out)
    margins_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), "A0_margins.json")
    with open(margins_path, "w", encoding="utf-8") as fh:
        json.dump({"step": STEP, "method": "1.96 x RMS of the differences between the two runs of "
                   "each drone (gates.real_vs_real_margin)", "margins": margins}, fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(margins_path)}")
    return res


if __name__ == "__main__":
    main()

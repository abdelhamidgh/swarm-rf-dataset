#!/usr/bin/env python3
"""A4 receiver flaws: V2-V5, the held-out checks (Member 1; V1 is Member 2's,
docs/validation/A4_receiver_flaws.md, section 1c lists what was agreed).

The question: after apply_receiver_flaws, does our messages' mirror (I/Q imbalance) look like
a real drone's? Our messages get recording X's measured flaws; their mirror, measured blind
(the same mirror ratio as on real bursts: realism.measure), is compared with the OTHER real
recording Y of the same drone, and back (5 drones x 2 = 10 cases; AIR is left out: AIR_0010_00
has no near-centre value). The distance is the complex distance between mirror ratios.

  V2   distance(ours with X's flaws, real Y) <= distance(real X, real Y) + the 95% noise of our
       measurement (a bootstrap over messages): "as close as the two real recordings are"
  V2e  end to end: ours with X's flaws, measured blind, within its own 95% noise of X's value
  V3   each drone's real-vs-real distance, reported
  V4a  messages WITHOUT flaws (11 recordings with a near-centre value): the whole 95% range of
       their distance to real Y lies above that case's V2 threshold (must FAIL)
  V4b  X's flaws with the phase sign flipped (a convention mistake) must FAIL V2 the same way
  V5   the distance without flaws over the distance with flaws: larger in every V2 case

Messages: 10,000 per case, random-bit QPSK of the pipeline's own length and shape
(generate_packet with use_real_messages off). The real protocol messages carry a mirror of
their own (|rho| about 0.016 without any flaws, more than the receivers' 0.005-0.011), which
would hide the step's effect; the step is the same linear operation on any message. Messages
are measured on their own (no background), over 0.6-2.2 MHz where they have their power; the
real values are the measurement files' near-centre values.

Two steps, so the rules are fixed before the run (like gate_a0.py):
  python ../scripts/gate_a4_heldout.py --write-rules     rules only: commit the file
  python ../scripts/gate_a4_heldout.py                   the run and the report
It needs only the measurement files (configs/realism/measured), no recordings: a few minutes.
"""
import argparse
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402
from swarmrf.realism.measure import NFFT, _group_sums                   # noqa: E402
from swarmrf.realism.receiver import apply_receiver_flaws               # noqa: E402
from swarmrf.synthesis import generate_packet                           # noqa: E402

STEP = "A4_receiver_flaws_heldout"
TITLE = "A4 receiver flaws: V2-V5 (held out, Member 1)"
N_MESSAGES = 10000                # per case (enough for the weakest real mirror, Mavic 2, with K)
BAND_MHZ = (0.6, 2.2)              # where our messages have their power
K95 = float(np.sqrt(np.log(20)))  # 95% radius of a complex (2-D) normal error, per RMS distance
K = 3.0                            # the noise factor used: errors beyond K spreads, measured on 300
#                                    simulated repeats (16 Dec, before the rules): 1 in 300. The
#                                    tails are heavier than a 2-D normal's (beyond 2.30 spreads: 1.7%,
#                                    not 0.5%), so the textbook sqrt(ln(20 x 20)) = 2.45 for the 20
#                                    rows that can fail by chance (V2, V2e) would fail a correct step
#                                    too often; with K = 3.0 about 6% for all 20 together
BATCH = 1000                       # messages made and measured at a time (memory)
SEED = 20261217                    # new random numbers for the official run

RULES = [
    {"check": "V2 held out (other recording of the same drone)",
     "metric": "complex distance between mirror ratios: ours (10,000 random-bit messages with X's "
               "flaws, measured blind, 0.6-2.2 MHz) vs real Y's near-centre value; 5 drones x 2 ways",
     "rule": "distance(ours X, real Y) <= distance(real X, real Y) + K x the RMS spread of our "
             "measurement (bootstrap over messages); K = 3.0, measured on 300 simulated repeats so that "
             "the 20 rows of V2 and V2e together fail a correct step about 6% of the time"},
    {"check": "V2e end to end",
     "metric": "ours with X's flaws (apply_receiver_flaws with X's file, filter included), measured "
               "blind, vs X's own near-centre value",
     "rule": "within K x the RMS spread of our measurement (the same K)"},
    {"check": "V3 real-vs-real",
     "metric": "each drone's distance between its two recordings' near-centre mirror ratios",
     "rule": "reported, used as the V2 margin of that drone (no pass rule of its own)"},
    {"check": "V4a negative control: no flaws",
     "metric": "10,000 random-bit messages WITHOUT apply_receiver_flaws vs each real recording with a "
               "near-centre value (11; AIR_0010_00 has none)",
     "rule": "must FAIL: distance - K x its spread > that recording's V2 threshold (for a "
             "recording without a partner, AIR_0010_01: the largest real-vs-real distance + K x "
             "the spread)"},
    {"check": "V4b negative control: phase sign flipped",
     "metric": "X's flaws with iq_phase_deg of the opposite sign (a convention mistake), same V2 cases",
     "rule": "must FAIL: distance - K x its spread > the case's V2 threshold"},
    {"check": "V5 ablation",
     "metric": "distance without flaws / distance with flaws, per V2 case",
     "rule": "larger than 1 in every case"},
]


def rho_of(q_gain, iq_phase_deg):
    """The mirror ratio of the receiver step's convention (realism.measure.imbalance_from_rho)."""
    b = q_gain * np.exp(-1j * np.radians(iq_phase_deg))
    return (1 - b) / (1 + b)


def load_files(folder):
    """{recording: measurement dict} of the measurement files in `folder`."""
    out = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
        if "recording" in m:
            out[m["recording"]] = m
    if not out:
        raise FileNotFoundError("no measurement files: run measure_recordings.py first")
    return out


def real_value(m):
    """(near-centre mirror ratio, its RMS uncertainty) of a measurement file, or None."""
    if m.get("q_gain") is None or m.get("iq_phase_deg") is None:
        return None
    r = rho_of(m["q_gain"], m["iq_phase_deg"])
    err = m.get("near_centre_error_est")
    return r, (abs(r) * err if err is not None else 0.0)


def make_messages(n, seed, fs):
    """n random-bit QPSK messages of the pipeline's own length and shape."""
    cfg = Config()
    cfg.use_real_messages = False
    rng = np.random.default_rng(seed)
    return [generate_packet(cfg, rng, fs)[0] for _ in range(n)]


def _mirror_sums(msgs, fs):
    """Per message: the mirror sums (numerator, denominator) over 0.6-2.2 MHz."""
    starts, groups, off = [], [], 0
    for i, m in enumerate(msgs):
        k = len(m) // NFFT
        starts.append(off + NFFT * np.arange(k))
        groups.append(np.full(k, i))
        off += len(m)
    x = np.concatenate([np.asarray(m, np.complex64) for m in msgs])
    num, den, _, f = _group_sums(x, np.concatenate(starts), np.concatenate(groups), fs)
    sel = (f >= BAND_MHZ[0] - 1e-9) & (f <= BAND_MHZ[1])
    return num[:, sel].sum(axis=1), den[:, sel].sum(axis=1)


def measure_mirror(msgs, fs, rng):
    """The mirror ratio of a set of messages, measured blind (realism.measure's mirror sums on
    256-sample Hann pieces, 0.6-2.2 MHz), with its RMS spread from a bootstrap over messages."""
    num, den = _mirror_sums(msgs, fs)
    res = gates.ratio_bootstrap(num, den, rng=rng)
    return complex(res["estimate"]), res["rms_spread"]


def measure_set(n, seed, fs, flaws, rng, batch=BATCH):
    """Make n messages (seed), pass them through apply_receiver_flaws(flaws) (None: no flaws) and
    measure their mirror, a batch at a time. The same messages as make_messages(n, seed)."""
    cfg = Config()
    cfg.use_real_messages = False
    mrng = np.random.default_rng(seed)
    nums, dens = [], []
    for start in range(0, n, batch):
        msgs = [generate_packet(cfg, mrng, fs)[0] for _ in range(min(batch, n - start))]
        if flaws is not None:
            msgs = [apply_receiver_flaws(m, flaws, fs) for m in msgs]
        a, b = _mirror_sums(msgs, fs)
        nums.append(a)
        dens.append(b)
    res = gates.ratio_bootstrap(np.concatenate(nums), np.concatenate(dens), rng=rng)
    return complex(res["estimate"]), res["rms_spread"]


def run_checks(files, fs, n=N_MESSAGES, seed=SEED, log=print):
    """Every number of V2-V5. Returns (rows for the report, evidence dict)."""
    values = {name: real_value(m) for name, m in files.items()}
    drones = {}
    for name in sorted(files):
        drones.setdefault(name.split("_")[0], []).append(name)
    pairs = [(d, sorted(v)) for d, v in sorted(drones.items())
             if len(v) == 2 and all(values[r] is not None for r in v)]
    left_out = sorted(d for d, v in drones.items() if d not in dict(pairs))
    rng = np.random.default_rng(seed)
    k = K
    case_seed = iter(range(seed + 1, seed + 10_000))
    cases, rows = [], []
    for drone, (r1, r2) in pairs:
        d_real = abs(values[r1][0] - values[r2][0])
        rows.append({"check": "V3", "recording": f"{drone} ({r1} vs {r2})", "value": d_real,
                     "interval": None, "margin": "-", "result": "PASS",
                     "note": f"real uncertainty about {np.hypot(values[r1][1], values[r2][1]):.5f} (RMS)"})
        for x_name, y_name in ((r1, r2), (r2, r1)):
            fx = files[x_name]
            ours, s_ours = measure_set(n, next(case_seed), fs, fx, rng)
            flip = dict(fx, iq_phase_deg=-fx["iq_phase_deg"])
            flipped, s_flip = measure_set(n, next(case_seed), fs, flip, rng)
            rx, ry = values[x_name][0], values[y_name][0]
            c = {"drone": drone, "x": x_name, "y": y_name, "d_real": d_real,
                 "ours": ours, "s_ours": s_ours, "d_ours": abs(ours - ry), "d_end": abs(ours - rx),
                 "threshold": d_real + k * s_ours,
                 "flipped": flipped, "s_flip": s_flip, "d_flip": abs(flipped - ry)}
            cases.append(c)
            log(f"{x_name} -> {y_name}: ours {abs(ours - ry):.5f} vs threshold {c['threshold']:.5f}; "
                f"end to end {c['d_end']:.5f} (noise {k * s_ours:.5f}); flipped {c['d_flip']:.5f}")
    none, s_none = measure_set(n, next(case_seed), fs, None, rng)
    largest = max(c["d_real"] for c in cases) if cases else 0.0
    by_y = {c["y"]: c for c in cases}
    v4 = []
    for name in sorted(files):
        if values[name] is None:
            continue
        ry = values[name][0]
        d_none = abs(none - ry)
        thr = by_y[name]["threshold"] if name in by_y else largest + k * s_none
        v4.append({"recording": name, "d_none": d_none, "low": d_none - k * s_none, "threshold": thr,
                   "partner": name in by_y})
    for c in cases:
        c["d_none"] = abs(none - values[c["y"]][0])
    # the report's rows
    for c in cases:
        case = f"{c['x']} -> {c['y']}"
        rows.append({"check": "V2", "recording": case, "value": c["d_ours"],
                     "interval": [max(c["d_ours"] - k * c["s_ours"], 0.0), c["d_ours"] + k * c["s_ours"]],
                     "margin": c["threshold"], "result": "PASS" if c["d_ours"] <= c["threshold"] else "FAIL",
                     "note": f"real X-Y {c['d_real']:.5f} + noise {k * c['s_ours']:.5f}"})
        rows.append({"check": "V2e", "recording": c["x"], "value": c["d_end"], "interval": None,
                     "margin": k * c["s_ours"],
                     "result": "PASS" if c["d_end"] <= k * c["s_ours"] else "FAIL", "note": "blind vs file value"})
        rows.append({"check": "V4b", "recording": case, "value": c["d_flip"],
                     "interval": [max(c["d_flip"] - k * c["s_flip"], 0.0), c["d_flip"] + k * c["s_flip"]],
                     "margin": c["threshold"], "expected": "FAIL",
                     "result": "PASS" if c["d_flip"] - k * c["s_flip"] <= c["threshold"] else "FAIL",
                     "note": "phase sign flipped"})
        ratio = c["d_none"] / c["d_ours"] if c["d_ours"] > 0 else np.inf
        rows.append({"check": "V5", "recording": case, "value": ratio, "interval": None, "margin": "> 1",
                     "result": "PASS" if ratio > 1 else "FAIL", "note": "without / with flaws"})
    for r in v4:
        rows.append({"check": "V4a", "recording": r["recording"], "value": r["d_none"],
                     "interval": [max(r["low"], 0.0), r["d_none"] + k * s_none], "margin": r["threshold"],
                     "expected": "FAIL", "result": "PASS" if r["low"] <= r["threshold"] else "FAIL",
                     "note": "no flaws" + ("" if r["partner"] else "; no partner: largest real distance + noise")})
    order = {"V2": 0, "V2e": 1, "V3": 2, "V4a": 3, "V4b": 4, "V5": 5}
    rows.sort(key=lambda r: order[r["check"]])
    evidence = {"n_messages": n, "seed": seed, "band_mhz": list(BAND_MHZ), "k": k,
                "drones": [d for d, _ in pairs], "left_out": left_out,
                "no_flaws": {"rho": [none.real, none.imag], "rms_spread": s_none},
                "cases": [{k: ([v.real, v.imag] if isinstance(v, complex) else v) for k, v in c.items()}
                          for c in cases],
                "v4a": v4}
    return rows, evidence


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"))
    ap.add_argument("--n-messages", type=int, default=N_MESSAGES)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=None, help="report file (default docs/validation/<step>.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run this script again "
              "without --write-rules to write the report.")
        return None
    files = load_files(a.measured)
    fs = float(next(iter(files.values()))["fs_hz"])
    rows, ev = run_checks(files, fs, a.n_messages, a.seed)
    v2 = [r for r in rows if r["check"] == "V2"]
    shares = [r["value"] / r["margin"] for r in v2 if r["margin"]]
    v4 = [r for r in rows if r["check"] == "V4a"]
    data = (f"{len(files)} measurement files (configs/realism/measured); drones compared: "
            f"{', '.join(ev['drones'])} ({len(v2)} V2 cases); left out of V2: {', '.join(ev['left_out']) or 'none'} "
            f"(a recording without a near-centre value). Per case {a.n_messages} random-bit QPSK messages of the "
            f"pipeline's length and shape (generate_packet, use_real_messages off), new random numbers (seed "
            f"{a.seed}), passed through apply_receiver_flaws with X's file, measured on their own over "
            f"{BAND_MHZ[0]}-{BAND_MHZ[1]} MHz.")
    effect = (f"V2: our distance to real Y is {min(shares):.0%}-{max(shares):.0%} of each case's threshold. "
              f"V4a: without flaws the distance is {min(r['value'] for r in v4):.4f}-{max(r['value'] for r in v4):.4f}, "
              f"{min(r['value'] / r['margin'] for r in v4):.1f}-{max(r['value'] / r['margin'] for r in v4):.1f} x "
              "the thresholds.") if v2 and v4 else "-"
    notes = ("The V2 match is partly automatic: the messages copy X's measured values, so they sit near X by "
             "construction (Member 2's report, section 5). V4 is the real evidence: messages without flaws, or "
             "with the phase sign flipped, are clearly further from real recordings. Numbers seen before these "
             "rules were written (exploratory): Member 2's run on 14 Dec, and on 16 Dec the real-vs-real "
             "distances (MIN 0.00032, INS 0.00054, MA1 0.00056, MAV 0.00111, DIS 0.00202), the blind error with "
             "300 / 1,000 / 3,000 messages (38 / 26 / 15% of Mavic 2's mirror) and the real protocol messages' "
             "own mirror (0.0157, random-bit 0.0008). The noise factor K = 3.0 and the 10,000 messages were "
             "set on simulated data only (300 repeats, no real recording), before these rules: a factor of "
             "1.73 per case would fail a correct step in at least one of 10 cases about 40% of the time, "
             "and this measurement's errors have heavier tails than a 2-D normal. The real values are the measurement files' near-centre "
             "values (0.6-5 MHz); ours are measured over 0.6-2.2 MHz, where the messages have their power "
             "(the held-out test of measure_receiver_flaws found 0.6-3 and 0.6-5 MHz equally good near the "
             "centre).")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect,
        "seed": a.seed, "config": "default.yaml (use_real_messages off for these messages)",
        "measured": ["the real mirror ratios of every recording (measurement files, A0)",
                     "our messages' mirror, measured blind after apply_receiver_flaws"],
        "assumed": ["the mirror the step adds does not depend on the message's content (it is linear in "
                    "the message and its conjugate), so random-bit messages stand for the protocol messages",
                    "the noise factor K = 3.0, measured on 300 simulated repeats of this measurement"],
        "notes": notes, "fix": "find which part failed (the step, the measurement or the files) before changing anything"},
        a.out)
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), f"{STEP}_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(gates_json(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


def gates_json(obj):
    """Plain JSON (numpy numbers to Python, NaN to null)."""
    from swarmrf.realism.measure import json_ready
    return json_ready(obj)


if __name__ == "__main__":
    main()

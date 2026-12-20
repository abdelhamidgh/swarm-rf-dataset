#!/usr/bin/env python3
"""A4 receiver flaws with the REAL protocol messages: a known-message fit (Member 1; team
decision P4.1, Phase A).

The held-out check (gate_a4_heldout.py) measured the mirror blind and had to use random-bit
messages: our protocol messages carry a mirror of their own (|rho| about 0.016 with no flaws),
which hides the receiver's. Here the clean message x is known, so the applied flaws are SOLVED
for, not measured blind. apply_receiver_flaws does (1) the I/Q imbalance, I stays and Q becomes
q_gain (Q cos phi + I sin phi), which is  mu x + nu conj(x)  with
    mu = (1 + g e^{j phi}) / 2,   nu = (1 - g e^{-j phi}) / 2,
then (2) the filter H (filter_shape_db, centre at 0 dB). So the output is exactly
    y = mu H(x) + nu H(conj x),
whatever the message holds. H is computed here, independently of the step's code, from the
measurement file; a least-squares fit gives mu and nu, and q_gain and the phase come back from
each of them (g e^{j phi} = 2 mu - 1 = conj(1 - 2 nu)). A leftover near zero shows the filter
was applied as the file says.

  V1   every protocol message type, 11 recordings with flaw values: recovered q_gain and phase
       (both ways) equal the file's, fit leftover tiny
  V4a  no flaws, V4b phase sign flipped, V4c imbalance without the filter: must FAIL V1
  Reported: the blind mirror measurement (A4's old method) on the same real messages, with and
       without the flaws, against the file's value: why random-bit messages were needed

Two steps, so the rules are fixed before the run:
  python ../scripts/gate_a4_known_message.py --write-rules     rules only: commit the file
  python ../scripts/gate_a4_known_message.py                   the run and the report
It needs only the measurement files (configs/realism/measured): a few minutes.
"""
import argparse
import glob
import json
import os
import random
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.protocol.messages import MsgType, make_random_message      # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402
from swarmrf.realism.measure import NFFT, _group_sums, json_ready       # noqa: E402
from swarmrf.realism.receiver import apply_receiver_flaws               # noqa: E402
from swarmrf.synthesis import _qpsk_shape                               # noqa: E402

STEP = "A4_receiver_flaws_known_message"
TITLE = "A4 receiver flaws: known-message fit with the real protocol messages (Member 1)"
N_PER_TYPE = 40            # messages per protocol type per recording (each one fitted on its own)
TOL_GAIN = 1e-4            # |recovered q_gain - file's|   (set on made-up flaws, before the rules:
TOL_PHASE_DEG = 0.01       # |recovered phase - file's|     the float32 output gave about 1e-9 and
TOL_LEFTOVER = 1e-6        # leftover power / message power  5e-8 deg, leftover about 1e-15; the
#                            controls break them by far: phase 1.4 deg off, leftover about 1e-2)
BLIND_BAND_MHZ = (0.6, 2.2)  # the held-out check's band for the reported blind measurement
SEED = 20261219

RULES = [
    {"check": "V1 known message (real protocol messages)",
     "metric": f"every protocol message type, {N_PER_TYPE} messages each, through apply_receiver_flaws with "
               "the recording's file (11 recordings with flaw values); per message a least-squares fit "
               "y = mu H(x) + nu H(conj x), H from the file's filter shape (computed independently of the step); "
               "q_gain and phase recovered from mu and from nu; worst message reported",
     "rule": f"every message: |q_gain - file| <= {TOL_GAIN:g} and |phase - file| <= {TOL_PHASE_DEG:g} deg (both "
             f"ways), fit leftover <= {TOL_LEFTOVER:g} of the message power"},
    {"check": "V4a negative control: no flaws",
     "metric": "the same messages without apply_receiver_flaws, the same fit with the file's H",
     "rule": "must FAIL V1 on every recording (any of the three limits broken)"},
    {"check": "V4b negative control: phase sign flipped",
     "metric": "the file's flaws with iq_phase_deg of the opposite sign (a convention mistake)",
     "rule": "must FAIL V1 on every recording"},
    {"check": "V4c negative control: imbalance without the filter",
     "metric": "q_gain and phase applied, the filter left out",
     "rule": "must FAIL V1 on every recording"},
    {"check": "Blind measurement (reported)",
     "metric": "the mirror ratio measured blind (A4's method, 0.6-2.2 MHz) on all the real messages, without "
               "and with the recording's flaws, vs the file's mirror ratio",
     "rule": "reported, no pass rule (shows the messages' own mirror)"},
]


def load_files(folder):
    out = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
        if "recording" in m:
            out[m["recording"]] = m
    if not out:
        raise FileNotFoundError("no measurement files: run measure_recordings.py first")
    return out


def usable(m):
    return (m.get("q_gain") is not None and m.get("iq_phase_deg") is not None
            and bool(m.get("filter_shape_db")) and bool(m.get("filter_shape_mhz")))


def make_messages(cfg, seed, n_per_type=N_PER_TYPE):
    """[(type name, clean message)] with n_per_type random messages of every protocol type."""
    out = []
    for k, mt in enumerate(MsgType):
        rr = random.Random(seed * 100 + k)
        for i in range(n_per_type):
            msg = make_random_message(mt, rr, src_id=1, dst_id=2, seq_no=i)
            bits = np.array([int(b) for b in msg.build_on_air_bits()])
            out.append((mt.value, _qpsk_shape(bits, cfg.sps, cfg.rrc_beta)))
    return out


def filter_response(m, n, fs):
    """The file's filter on a 2n-point FFT grid (centre at 0 dB), written here on its own."""
    f_mhz = np.asarray(m["filter_shape_mhz"], float)
    db = np.asarray(m["filter_shape_db"], float)
    db = db - np.interp(0.0, f_mhz, db)
    f = np.fft.fftfreq(2 * n, 1 / fs) / 1e6
    return 10 ** (np.interp(f, f_mhz, db) / 20)


def apply_h(x, h):
    n = len(x)
    return np.fft.ifft(np.fft.fft(x, 2 * n) * h)[:n]


def fit(x, y, h):
    """Least squares y = mu H(x) + nu H(conj x). Returns (mu, nu, leftover power share)."""
    x = np.asarray(x, np.complex128)
    y = np.asarray(y, np.complex128)
    a = np.column_stack([apply_h(x, h), apply_h(np.conj(x), h)])
    (mu, nu), *_ = np.linalg.lstsq(a, y, rcond=None)
    left = y - a @ np.array([mu, nu])
    return complex(mu), complex(nu), float(np.sum(np.abs(left) ** 2) / np.sum(np.abs(y) ** 2))


def recover(mu, nu):
    """(q_gain, phase deg) from mu and from nu."""
    z1, z2 = 2 * mu - 1, np.conj(1 - 2 * nu)
    return (abs(z1), float(np.degrees(np.angle(z1)))), (abs(z2), float(np.degrees(np.angle(z2))))


def check_set(msgs, m, fs, flaws):
    """Fit every message (after apply_receiver_flaws(flaws), None = no flaws) against the file m.
    Returns the worst |gain error|, |phase error|, leftover, and whether V1 holds."""
    g0, p0 = float(m["q_gain"]), float(m["iq_phase_deg"])
    worst_g = worst_p = worst_left = 0.0
    hs = {}
    for _, x in msgs:
        n = len(x)
        if n not in hs:
            hs[n] = filter_response(m, n, fs)
        y = x if flaws is None else apply_receiver_flaws(x, flaws, fs)
        mu, nu, left = fit(x, y, hs[n])
        for g, p in recover(mu, nu):
            worst_g = max(worst_g, abs(g - g0))
            worst_p = max(worst_p, abs(p - p0))
        worst_left = max(worst_left, left)
    ok = worst_g <= TOL_GAIN and worst_p <= TOL_PHASE_DEG and worst_left <= TOL_LEFTOVER
    return {"gain_err": worst_g, "phase_err_deg": worst_p, "leftover": worst_left, "v1": ok}


def blind_rho(msgs, fs):
    """The mirror ratio measured blind (realism.measure's mirror sums, 256-sample Hann pieces,
    over BLIND_BAND_MHZ), pooled over the messages."""
    starts, groups, off = [], [], 0
    for i, x in enumerate(msgs):
        k = len(x) // NFFT
        starts.append(off + NFFT * np.arange(k))
        groups.append(np.full(k, i))
        off += len(x)
    allx = np.concatenate([np.asarray(x, np.complex64) for x in msgs])
    num, den, _, f = _group_sums(allx, np.concatenate(starts), np.concatenate(groups), fs)
    sel = (f >= BLIND_BAND_MHZ[0] - 1e-9) & (f <= BLIND_BAND_MHZ[1])
    return complex(num[:, sel].sum() / den[:, sel].sum())


def rho_of(q_gain, iq_phase_deg):
    b = q_gain * np.exp(-1j * np.radians(iq_phase_deg))
    return complex((1 - b) / (1 + b))


def run_checks(files, fs, seed=SEED, n_per_type=N_PER_TYPE, log=print):
    cfg = Config()
    msgs = make_messages(cfg, seed, n_per_type)
    clean = [x for _, x in msgs]
    rho_clean = blind_rho(clean, fs)
    rows, ev = [], {"seed": seed, "n_per_type": n_per_type, "types": sorted({t for t, _ in msgs}),
                    "n_messages": len(msgs), "blind_rho_no_flaws": [rho_clean.real, rho_clean.imag],
                    "recordings": {}, "left_out": []}
    for name, m in sorted(files.items()):
        if not usable(m):
            ev["left_out"].append(name)
            continue
        ok = check_set(msgs, m, fs, m)
        none = check_set(msgs, m, fs, None)
        flip = check_set(msgs, m, fs, dict(m, iq_phase_deg=-float(m["iq_phase_deg"])))
        nofilt = check_set(msgs, m, fs, {"q_gain": m["q_gain"], "iq_phase_deg": m["iq_phase_deg"], "dummy": True})
        rho_with = blind_rho([apply_receiver_flaws(x, m, fs) for x in clean], fs)
        rho_file = rho_of(m["q_gain"], m["iq_phase_deg"])
        ev["recordings"][name] = {"v1": ok, "v4a": none, "v4b": flip, "v4c": nofilt,
                                  "blind_rho_with": [rho_with.real, rho_with.imag],
                                  "rho_file": [rho_file.real, rho_file.imag]}
        log(f"{name}: gain err {ok['gain_err']:.2e}, phase err {ok['phase_err_deg']:.2e} deg, leftover "
            f"{ok['leftover']:.1e} -> {'PASS' if ok['v1'] else 'FAIL'}; controls "
            f"{'caught' if not (none['v1'] or flip['v1'] or nofilt['v1']) else 'NOT caught'}")
        lim = f"gain {TOL_GAIN:g}, phase {TOL_PHASE_DEG:g} deg, leftover {TOL_LEFTOVER:g}"
        rows.append({"check": "V1", "recording": name, "value": ok["gain_err"], "interval": None, "margin": lim,
                     "result": "PASS" if ok["v1"] else "FAIL",
                     "note": f"worst of {len(msgs)} messages: gain err {ok['gain_err']:.1e}, phase err "
                             f"{ok['phase_err_deg']:.1e} deg, leftover {ok['leftover']:.1e}"})
        for chk, res, what in (("V4a", none, "no flaws"), ("V4b", flip, "phase sign flipped"),
                               ("V4c", nofilt, "imbalance without the filter")):
            rows.append({"check": chk, "recording": name, "value": res["gain_err"], "interval": None, "margin": lim,
                         "expected": "FAIL", "result": "PASS" if res["v1"] else "FAIL",
                         "note": f"{what}: gain err {res['gain_err']:.1e}, phase err {res['phase_err_deg']:.2f} deg, "
                                 f"leftover {res['leftover']:.1e}"})
        rows.append({"check": "Blind", "recording": name, "value": abs(rho_with - rho_file), "interval": None,
                     "margin": "-", "result": "reported", "expected": "reported",
                     "note": f"|blind with flaws - file| (file |rho| {abs(rho_file):.4f}); messages alone "
                             f"|rho| {abs(rho_clean):.4f}"})
    order = {"V1": 0, "V4a": 1, "V4b": 2, "V4c": 3, "Blind": 4}
    rows.sort(key=lambda r: order[r["check"]])
    return rows, ev


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"))
    ap.add_argument("--n-per-type", type=int, default=N_PER_TYPE)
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
    rows, ev = run_checks(files, fs, a.seed, a.n_per_type)
    v1 = [r for r in rows if r["check"] == "V1"]
    blind = [r for r in rows if r["check"] == "Blind"]
    data = (f"{len(files)} measurement files (configs/realism/measured); {len(v1)} recordings with flaw values"
            f"{'; left out: ' + ', '.join(ev['left_out']) + ' (no near-centre flaw value)' if ev['left_out'] else ''}. "
            f"Messages: {a.n_per_type} random messages of each protocol type ({', '.join(ev['types'])}), "
            f"{ev['n_messages']} in all, the pipeline's own modulator (QPSK, RRC), new random numbers (seed {a.seed}).")
    rc = abs(complex(*ev["blind_rho_no_flaws"]))
    effect = (f"V1: worst gain error {max(r['value'] for r in v1):.1e} (limit {TOL_GAIN:g}). Blind measurement on the "
              f"real messages: the messages alone show |rho| {rc:.4f}; with the flaws the blind value is "
              f"{min(r['value'] for r in blind):.4f}-{max(r['value'] for r in blind):.4f} away from the file's "
              "value, so a blind check with these messages cannot see the step.") if v1 else "-"
    notes = ("This replaces nothing in the held-out check (A4_receiver_flaws_heldout.md); it adds that the step applies "
             "exactly the file's values to the real protocol messages, whatever they hold. It is an algebra check: "
             "the step is linear in the message and its conjugate, so there is no real-vs-real spread (V2, V3, V5 do "
             "not apply). The tolerances were set on made-up flaws before these rules (float32 output). Exploratory "
             "numbers seen before: the messages' own blind mirror 0.0157 (16 Dec).")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect, "seed": a.seed,
        "config": "default.yaml (use_real_messages on: the protocol messages)",
        "measured": ["the flaw values and filter shape of every recording (measurement files, A0)"],
        "assumed": ["the filter's value between the file's 64 steps is the linear interpolation in dB (as the "
                    "step itself does)"],
        "notes": notes, "fix": "find which part failed (imbalance, filter or the convention) before changing anything"},
        a.out)
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), f"{STEP}_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


if __name__ == "__main__":
    main()

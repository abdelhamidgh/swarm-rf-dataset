"""A2 message loudness: run the real-data checks of docs/validation/A2_loudness.md (V2, V4, V5).

    python scripts/validate_loudness.py --catalog CATALOG.csv --measurements FOLDER \
        [--held-out second] [--snr 20] [--out docs/validation/A2_loudness_evidence.json]

--catalog       a pipeline catalog (conditioned .npz files) of the recordings to check
--measurements  Member 1's measurement files (realism.params: one JSON per recording)
--held-out      which half of each recording is checked: the half NOT used to measure
                floor_power ("second" if the floors came from the first half; "all" only
                for a practice run)

For every recording on its own, messages are put into its real quiet gaps at the target
SNR (snr_mode floor, floor_power from the measurement file), then the SNR is estimated
BLIND from the data, without the measurement file:
    local floor   = mean power of the gap's quiet samples outside the message
    message power = mean power in the message window - local floor
V2 passes if >= 95% of the messages are within +-0.5 dB of the target on every recording.
V4 runs the same check on broken versions (floor x2, floors swapped between recordings,
fixed power) which must fail. V5 compares the spread of the achieved SNR across recordings
with and without the step. The pass rules were committed before the first run.
Exit code 0 only when every check passes.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from swarmrf.config import Config  # noqa: E402
from swarmrf.io import load_conditioned, read_catalog  # noqa: E402
from swarmrf.noise_model import recording_model_names  # noqa: E402
from swarmrf.overlay import find_joint_gaps  # noqa: E402
from swarmrf.realism import MessageChain  # noqa: E402
from swarmrf.realism.params import load_measurements  # noqa: E402
from swarmrf.synthesis import synthesize_and_insert  # noqa: E402

TOL_DB = 0.5          # V2 tolerance (plan)
MIN_SHARE = 0.95      # V2: share of messages within the tolerance, on every recording
MIN_QUIET_MS = 0.2    # V2: quiet samples needed in the gap outside the message
V4C_MIN_SPREAD = 3.0  # V4 (c) / V5: spread without the step must exceed this
V5_MAX_SPREAD = 0.5   # V5: spread with the step must stay below this


def blind_snr(iq, log, gap_of, fs):
    """Blind SNR estimate per inserted message (dB), from the data only."""
    need = int(MIN_QUIET_MS * 1e-3 * fs)
    out = []
    for r in log:
        s, e = r["pkt_start"], r["pkt_end"]
        g0, g1 = gap_of[r["gap_id"]]
        quiet = np.concatenate([iq[g0:s], iq[e:g1]])
        if len(quiet) < need:
            out.append(np.nan)
            continue
        floor = float(np.mean(np.abs(quiet.astype(np.complex128)) ** 2))
        total = float(np.mean(np.abs(iq[s:e].astype(np.complex128)) ** 2))
        out.append(10 * np.log10(max(total - floor, 1e-30) / floor) if floor > 0 else np.nan)
    return np.array(out)


def block_bootstrap_share(ok, block=10, n_boot=2000, seed=0):
    """95% interval of the share of True in `ok` (messages in time order), resampling
    blocks of `block` consecutive messages (messages close in time share their noise).
    Member 1's realism.gates.block_bootstrap replaces this once it is built."""
    ok = np.asarray(ok, float)
    if len(ok) == 0:
        return (np.nan, np.nan)
    nb = max(1, int(np.ceil(len(ok) / block)))
    starts = np.arange(0, max(1, len(ok) - block + 1))
    rng = np.random.default_rng(seed)
    shares = [np.mean(np.concatenate([ok[s:s + block] for s in rng.choice(starts, nb)]))
              for _ in range(n_boot)]
    return (float(np.percentile(shares, 2.5)), float(np.percentile(shares, 97.5)))


def band_on_mask(iq, mask, fs):
    """Where the band signal is on, from Member 1's find_band (None while it is not built:
    then V2 cannot leave out band-on messages and says so)."""
    from swarmrf.realism.measure import find_band
    try:
        return np.asarray(find_band(iq, mask, fs)["band_on_mask"], bool)
    except NotImplementedError:
        return None


def run_recording(iq, mask, fs, floor, snr_db, snr_mode, held_out, seed, band=None):
    """Insert messages into one recording's real gaps; return blind SNRs of the checked ones
    (band-off messages only when the band times are known)."""
    cfg = Config(fs_hz=fs, snr_mode=snr_mode, msg_snr_db=snr_db, insert_prob=1.0,
                 receiver_flaws_dir="x" if snr_mode == "floor" else "")
    gaps = find_joint_gaps(mask, mask, fs, cfg.min_gap_ms)
    chain = MessageChain(cfg, fs, rng=np.random.default_rng([seed, 2]), floor_power=floor)
    after, log = synthesize_and_insert(iq.astype(np.complex64), gaps, cfg,
                                       np.random.default_rng(seed), fs, chain=chain)
    sent = [r for r in log if r["inserted"]]
    half = len(iq) // 2
    if held_out == "second":
        sent = [r for r in sent if r["pkt_start"] >= half]
    elif held_out == "first":
        sent = [r for r in sent if r["pkt_end"] <= half]
    if band is not None:                     # V2 judges band-off messages only
        sent = [r for r in sent                # the whole gap: its quiet samples give the local floor
                if not band[gaps[r["gap_id"]]["start_sample"]:gaps[r["gap_id"]]["end_sample"]].any()]
    gap_of = {i: (g["start_sample"], g["end_sample"]) for i, g in enumerate(gaps)}
    est = blind_snr(after, sent, gap_of, fs)
    return est[np.isfinite(est)]


def v2_rule(est, snr_db):
    ok = np.abs(est - snr_db) <= TOL_DB
    share = float(np.mean(ok)) if len(ok) else 0.0
    lo, hi = block_bootstrap_share(ok)
    return {"n": int(len(est)), "share_within": share, "share_ci95": [lo, hi],
            "median_db": float(np.median(est)) if len(est) else None,
            "p05_db": float(np.percentile(est, 5)) if len(est) else None,
            "p95_db": float(np.percentile(est, 95)) if len(est) else None,
            "pass": bool(len(est) > 0 and share >= MIN_SHARE)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--measurements", required=True)
    ap.add_argument("--held-out", choices=["first", "second", "all"], default="second")
    ap.add_argument("--snr", type=float, default=20.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A2_loudness_evidence.json"))
    ap.add_argument("--practice", action="store_true",
                    help="label the run as a practice run (not the gate result)")
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(cat)
    recs = []
    for k, row in cat.iterrows():
        iq, mask, meta = load_conditioned(row["conditioned_npz_path"])
        m = load_measurements(a.measurements, names[k])
        fs_k = int(meta.get("fs_hz", row["fs_hz"]))
        recs.append({"name": names[k], "iq": iq, "mask": np.asarray(mask, bool),
                     "band": band_on_mask(iq, np.asarray(mask, bool), fs_k),
                     "fs": int(meta.get("fs_hz", row["fs_hz"])), "floor": float(m["floor_power"]),
                     "dummy": bool(m.get("dummy", False))})
    if any(r["dummy"] for r in recs) and not a.practice:
        sys.exit("dummy measurement files: this can only be a --practice run")

    res = {"v2": {}, "v4a_floor_x2": {}, "v4b_swapped": {}, "v4c_fixed": {}, "v5": {}}
    for r in recs:
        est = run_recording(r["iq"], r["mask"], r["fs"], r["floor"], a.snr, "floor", a.held_out, a.seed,
                            band=r["band"])
        res["v2"][r["name"]] = {**v2_rule(est, a.snr), "band_times_known": r["band"] is not None}
        est = run_recording(r["iq"], r["mask"], r["fs"], 2 * r["floor"], a.snr, "floor", a.held_out, a.seed)
        res["v4a_floor_x2"][r["name"]] = v2_rule(est, a.snr)
        est = run_recording(r["iq"], r["mask"], r["fs"], r["floor"], a.snr, "fixed", a.held_out, a.seed)
        res["v4c_fixed"][r["name"]] = {"median_db": float(np.median(est)) if len(est) else None}
    for i, r in enumerate(recs):                 # V4 (b): the next recording's floor
        o = recs[(i + 1) % len(recs)]
        if len(recs) > 1 and abs(10 * np.log10(o["floor"] / r["floor"])) > 1.0:
            est = run_recording(r["iq"], r["mask"], r["fs"], o["floor"], a.snr, "floor", a.held_out, a.seed)
            res["v4b_swapped"][r["name"]] = {**v2_rule(est, a.snr), "floor_from": o["name"]}

    with_step = [v["median_db"] for v in res["v2"].values() if v["median_db"] is not None]
    without = [v["median_db"] for v in res["v4c_fixed"].values() if v["median_db"] is not None]
    spread_with = float(np.ptp(with_step)) if with_step else None
    spread_without = float(np.ptp(without)) if without else None
    res["v5"] = {"spread_with_db": spread_with, "spread_without_db": spread_without,
                 "pass": bool(spread_with is not None and spread_without is not None
                              and spread_with <= V5_MAX_SPREAD and spread_without >= V4C_MIN_SPREAD)}
    verdict = {
        "V2": all(v["pass"] for v in res["v2"].values()),
        "V4a_fails": all(not v["pass"] for v in res["v4a_floor_x2"].values()),
        "V4b_fails": all(not v["pass"] for v in res["v4b_swapped"].values()) if res["v4b_swapped"] else None,
        "V4c_spread": spread_without is not None and spread_without > V4C_MIN_SPREAD,
        "V5": res["v5"]["pass"],
    }
    commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    doc = {"step": "A2 loudness", "practice_run": a.practice, "commit": commit,
           "date": datetime.now(timezone.utc).isoformat(), "target_snr_db": a.snr,
           "held_out": a.held_out, "seed": a.seed, "tolerance_db": TOL_DB, "min_share": MIN_SHARE,
           "recordings": [r["name"] for r in recs],
           "floors": {r["name"]: r["floor"] for r in recs},
           "band_times_known": all(r["band"] is not None for r in recs), "results": res, "verdict": verdict}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    print(f"A2 loudness ({'PRACTICE run' if a.practice else 'gate run'}), target {a.snr} dB, "
          f"held out: {a.held_out}, band times "
          f"{'known (band-off messages only)' if doc['band_times_known'] else 'NOT known (all messages)'}")
    for name, v in res["v2"].items():
        print(f"  V2 {name:24s} n={v['n']:4d}  within +-{TOL_DB} dB: {100 * v['share_within']:5.1f}% "
              f"(CI {100 * v['share_ci95'][0]:.1f}-{100 * v['share_ci95'][1]:.1f})  median {v['median_db']:.2f} dB "
              f"-> {'PASS' if v['pass'] else 'FAIL'}")
    for name, v in res["v4a_floor_x2"].items():
        print(f"  V4a floor x2 {name:16s} within: {100 * v['share_within']:5.1f}%  "
              f"-> {'caught (FAIL as required)' if not v['pass'] else 'NOT caught'}")
    for name, v in res["v4b_swapped"].items():
        print(f"  V4b swapped  {name:16s} (floor of {v['floor_from']}) within: {100 * v['share_within']:5.1f}%  "
              f"-> {'caught' if not v['pass'] else 'NOT caught'}")
    print(f"  V5 spread across recordings: with step {spread_with:.2f} dB, without {spread_without:.2f} dB "
          f"-> {'PASS' if res['v5']['pass'] else 'FAIL'}")
    print("  verdict:", verdict, "\n  evidence:", a.out)
    ok = all(v for v in verdict.values() if v is not None)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

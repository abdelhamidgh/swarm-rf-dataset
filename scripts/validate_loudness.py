"""A2 message loudness: run the real-data checks of docs/validation/A2_loudness.md (V2, V4, V5).

    python scripts/validate_loudness.py --catalog CATALOG.csv --measurements FOLDER \
        [--held-out second] [--snr 20] [--out docs/validation/A2_loudness_evidence.json]

--catalog       a pipeline catalog (conditioned .npz files) of the recordings to check
--measurements  Member 1's measurement files (realism.params: one JSON per recording)
--held-out      which half of each recording is checked: the half NOT used to measure
                floor_power ("second" if the floors came from the first half; "all" only
                for a practice run)

For every recording on its own, messages are put into its real quiet gaps at the target
SNR (snr_mode floor, loudness from the OTHER half's floor), then measured from the data
(rules V2'/V5', section 6 of docs/validation/A2_loudness.md; team decision P1 = A):
    message power = mean power in the message window - the gap's quiet power outside it
    SNR           = message power / the held-out half's receiver noise (Member 1's measure_floor)
    SINR          = message power / the gap's quiet power (reported: other radios included)
V2' passes if >= 95% of the messages are within +-0.5 dB of the target on every recording.
V4 runs the same check on broken versions (floor x2, floors swapped between recordings,
fixed power) which must fail. V5' compares the spread of the achieved SNR across recordings
with and without the step. Band-off gaps only (find_band).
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


def blind_snr(iq, log, gap_of, fs, floor_hiss):
    """Per inserted message, from the data: (SNR vs the receiver noise, SINR), both in dB.

    message power = mean power in the message window - mean power of the gap's quiet samples
                    outside it (other radios' packets are in both, so they cancel);
    SNR  (V2', team decision P1 = A) = message power / `floor_hiss`, the held-out half's receiver
         noise measured with Member 1's measure_floor;
    SINR (reported)                  = message power / the gap's quiet power (everything there)."""
    need = int(MIN_QUIET_MS * 1e-3 * fs)
    snr, sinr = [], []
    for r in log:
        s, e = r["pkt_start"], r["pkt_end"]
        g0, g1 = gap_of[r["gap_id"]]
        quiet = np.concatenate([iq[g0:s], iq[e:g1]])
        if len(quiet) < need:
            snr.append(np.nan)
            sinr.append(np.nan)
            continue
        local = float(np.mean(np.abs(quiet.astype(np.complex128)) ** 2))
        total = float(np.mean(np.abs(iq[s:e].astype(np.complex128)) ** 2))
        msg = max(total - local, 1e-30)
        snr.append(10 * np.log10(msg / floor_hiss))
        sinr.append(10 * np.log10(msg / local) if local > 0 else np.nan)
    return np.array(snr), np.array(sinr)


def held_out_floor(iq, mask, fs, band, checked, held_out):
    """The held-out half's receiver noise floor, with Member 1's measure_floor and find_band's
    masks: the other half is treated as busy, so only the held-out half's quiet time counts."""
    from swarmrf.realism.measure import measure_floor
    n, half = len(iq), len(iq) // 2
    keep = np.zeros(n, bool)
    if held_out == "second":
        keep[half:] = True
    elif held_out == "first":
        keep[:half] = True
    else:
        keep[:] = True
    busy = np.asarray(mask, bool) | ~keep
    chk = None if checked is None else (np.asarray(checked, bool) & keep)
    return float(measure_floor(iq, busy, band, fs, chk))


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


def band_masks(iq, mask, fs):
    """Member 1's find_band masks: (band_on_mask, band_checked_mask)."""
    from swarmrf.realism.measure import find_band
    fb = find_band(iq, mask, fs)
    return np.asarray(fb["band_on_mask"], bool), np.asarray(fb["band_checked_mask"], bool)


def run_recording(iq, mask, fs, floor, snr_db, snr_mode, held_out, seed, band, floor_hiss):
    """Insert messages into one recording's real gaps (loudness from `floor`); return the blind
    (SNR, SINR) of the held-out, band-off messages."""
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
    sent = [r for r in sent                  # band-off gaps only (the whole gap: its quiet samples
            if not band[gaps[r["gap_id"]]["start_sample"]:gaps[r["gap_id"]]["end_sample"]].any()]
    gap_of = {i: (g["start_sample"], g["end_sample"]) for i, g in enumerate(gaps)}
    snr, sinr = blind_snr(after, sent, gap_of, fs, floor_hiss)
    ok = np.isfinite(snr)
    return snr[ok], sinr[ok]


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
    key = {"second": "floor_first_half", "first": "floor_second_half", "all": "floor_power"}[a.held_out]
    for k, row in cat.iterrows():
        iq, mask, meta = load_conditioned(row["conditioned_npz_path"])
        mask = np.asarray(mask, bool)
        m = load_measurements(a.measurements, names[k])
        fs_k = int(meta.get("fs_hz", row["fs_hz"]))
        band, checked = band_masks(iq, mask, fs_k)
        if m.get(key) is None:
            sys.exit(f"{names[k]}: the measurement file has no {key} (needed for --held-out {a.held_out})")
        recs.append({"name": names[k], "iq": iq, "mask": mask, "band": band, "fs": fs_k,
                     "floor": float(m[key]),
                     "floor_hiss": held_out_floor(iq, mask, fs_k, band, checked, a.held_out),
                     "dummy": bool(m.get("dummy", False))})
    if any(r["dummy"] for r in recs) and not a.practice:
        sys.exit("dummy measurement files: this can only be a --practice run")

    res = {"v2": {}, "v4a_floor_x2": {}, "v4b_swapped": {}, "v4c_fixed": {}, "v5": {}}
    for r in recs:
        args = (r["iq"], r["mask"], r["fs"])
        kw = dict(held_out=a.held_out, seed=a.seed, band=r["band"], floor_hiss=r["floor_hiss"])
        est, sinr = run_recording(*args, r["floor"], a.snr, "floor", **kw)
        res["v2"][r["name"]] = {**v2_rule(est, a.snr),
                                "sinr_median_db": float(np.median(sinr)) if len(sinr) else None,
                                "sinr_offset_db": (float(np.median(est) - np.median(sinr)) if len(est) else None),
                                "loudness_floor": r["floor"], "held_out_floor": r["floor_hiss"],
                                "floor_halves_diff_db": float(10 * np.log10(r["floor_hiss"] / r["floor"]))}
        est, _ = run_recording(*args, 2 * r["floor"], a.snr, "floor", **kw)
        res["v4a_floor_x2"][r["name"]] = v2_rule(est, a.snr)
        est, _ = run_recording(*args, r["floor"], a.snr, "fixed", **kw)
        res["v4c_fixed"][r["name"]] = {"median_db": float(np.median(est)) if len(est) else None}
    for i, r in enumerate(recs):                 # V4 (b): the next recording's floor
        o = recs[(i + 1) % len(recs)]
        if len(recs) > 1 and abs(10 * np.log10(o["floor"] / r["floor"])) > 1.0:
            est, _ = run_recording(r["iq"], r["mask"], r["fs"], o["floor"], a.snr, "floor", held_out=a.held_out,
                                   seed=a.seed, band=r["band"], floor_hiss=r["floor_hiss"])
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
    doc = {"step": "A2 loudness", "rules": "V2'/V5' (section 6 of A2_loudness.md: SNR vs receiver noise)",
           "practice_run": a.practice, "commit": commit, "loudness_floor_key": key,
           "date": datetime.now(timezone.utc).isoformat(), "target_snr_db": a.snr,
           "held_out": a.held_out, "seed": a.seed, "tolerance_db": TOL_DB, "min_share": MIN_SHARE,
           "recordings": [r["name"] for r in recs],
           "floors": {r["name"]: r["floor"] for r in recs},
           "band_times_known": True, "results": res, "verdict": verdict}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    print(f"A2 loudness ({'PRACTICE run' if a.practice else 'gate run'}), target {a.snr} dB, "
          f"held out: {a.held_out}, band times "
          f"{'known (band-off messages only)' if doc['band_times_known'] else 'NOT known (all messages)'}")
    for name, v in res["v2"].items():
        print(f"  V2 {name:24s} n={v['n']:4d}  within +-{TOL_DB} dB: {100 * v['share_within']:5.1f}% "
              f"(CI {100 * v['share_ci95'][0]:.1f}-{100 * v['share_ci95'][1]:.1f})  median {v['median_db']:.2f} dB "
              f"-> {'PASS' if v['pass'] else 'FAIL'}   | SINR median {v['sinr_median_db']:.2f} dB "
              f"(offset {v['sinr_offset_db']:.2f}) | floor halves differ {v['floor_halves_diff_db']:+.3f} dB")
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

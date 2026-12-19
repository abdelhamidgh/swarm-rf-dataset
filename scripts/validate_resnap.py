"""A6 re-snap of recording B in one_real: the real-data checks R1-R7 of
docs/validation/A6_rounding.md, section 6 (R8 is synthetic: tests/test_resnap.py).

    python scripts/validate_resnap.py --recordings FOLDER --work FOLDER [--out FILE]

--recordings  folder searched (with subfolders) for the 12 DroneDetect .dat files
--work        a NEW folder for the conditioned recordings (about 1 GB each); deleted at the end
--out         evidence JSON (default docs/validation/A6_resnap_evidence.json)

Needs PR 40 (A1 one_real background) merged: it uses build_background(mode="one_real") as built
there. The pairs are the 6 pairs of PR 40's A1 validation. Floors: the measurement files in
configs/realism/measured (Member 1's values, the ones PR 40 used); converter files in
configs/realism/converter. Exit code 0 only when every rule passes on every pair.
"""
import argparse
import gc
import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np
from scipy.stats import beta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from swarmrf import assembly  # noqa: E402
from swarmrf.conditioning import condition_file  # noqa: E402
from swarmrf.config import Config  # noqa: E402
from swarmrf.io import load_conditioned, save_conditioned, write_catalog  # noqa: E402
from swarmrf.overlay import overlap_overlay  # noqa: E402
from swarmrf.realism import MessageChain  # noqa: E402
from swarmrf.realism.background import build_background  # noqa: E402
from swarmrf.realism.converter import (GRID_TOL, GRID_SHARE, load_converter,  # noqa: E402
                                       predicted_noise_terms, snap_other_recording)
from swarmrf.realism.measure import find_band, floor_details  # noqa: E402
from swarmrf.realism.params import load_measurements, pair_floor_power  # noqa: E402
from swarmrf.realism.receiver import quantize  # noqa: E402
from swarmrf.synthesis import synthesize_and_insert  # noqa: E402

MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
CONVERTER = os.path.join(ROOT, "configs", "realism", "converter")
SEED = 7
R3A_DB, R3B_DB, A1_DB = 0.03, 0.1, 0.5
RECORDINGS = {"AIR_0010_00": "DJI_Air_2S", "AIR_0010_01": "DJI_Air_2S",
              "DIS_0010_00": "Parrot_Disco", "DIS_0010_01": "Parrot_Disco",
              "INS_0010_02": "DJI_Inspire_2", "INS_0010_03": "DJI_Inspire_2",
              "MIN_0010_00": "DJI_Mavic_Mini", "MIN_0010_01": "DJI_Mavic_Mini",
              "MA1_0010_00": "DJI_Mavic_Pro", "MA1_0010_01": "DJI_Mavic_Pro",
              "MAV_0010_00": "DJI_Mavic_2", "MAV_0010_01": "DJI_Mavic_2"}
PAIRS = [("AIR_0010_00", "DIS_0010_00"), ("DIS_0010_01", "INS_0010_02"),
         ("INS_0010_03", "MA1_0010_00"), ("MA1_0010_01", "MAV_0010_00"),
         ("MAV_0010_01", "MIN_0010_00"), ("MIN_0010_01", "AIR_0010_01")]


def db(a, b):
    return float(10 * np.log10(a / b))


def floor_of(iq, mask, fs, bands=None):
    if bands is None:
        bands = find_band(iq, mask, fs)
    d = floor_details(iq, mask, band_mask=bands["band_on_mask"], fs=fs,
                      checked_mask=bands["band_checked_mask"])
    if not np.isfinite(d["floor_power"]) or d["floor_power"] <= 0:
        raise RuntimeError("invalid floor measurement")
    return d


def on_grid(conv, iq):
    off, empty = 0, 0
    for s in range(0, len(iq), 4_000_000):
        ci, cq = conv.to_codes(iq[s:s + 4_000_000])
        ki, kq = np.round(ci), np.round(cq)
        off += int(np.sum((np.abs(ci - ki) > GRID_TOL) | (np.abs(cq - kq) > GRID_TOL)))
        for c, k in (("i", ki), ("q", kq)):
            if conv.ch[c].empty:
                empty += int(np.isin(k, list(conv.ch[c].empty)).sum())
    return 1 - off / max(len(iq), 1), empty


def selection_check(bg, x, y, mx, my, scale):
    """PR 40's sample-selection check (scripts/validate_background.py), on the pre-re-snap output."""
    n, ok = len(bg), True
    for s in range(0, n, 1_000_000):
        e = min(s + 1_000_000, n)
        ma, mb = mx[s:e], my[s:e]
        exp = x[s:e].copy()
        exp[~ma & mb] = y[s:e][~ma & mb] * scale
        exp[ma & mb] += y[s:e][ma & mb] * scale
        ok &= bool(np.allclose(bg[s:e], exp, rtol=1e-6, atol=1e-7))
    return ok and bg.dtype == np.complex64


def clip_share_values(conv, iq):
    """Clipped I and Q values (at conv's limits) and all values."""
    k = 0
    for c, part in (("i", "real"), ("q", "imag")):
        lo, hi = conv.ch[c].rails
        for s in range(0, len(iq), 4_000_000):
            ci, cq = conv.to_codes(iq[s:s + 4_000_000])
            v = np.round(ci if c == "i" else cq)
            k += int(np.sum((v <= lo) | (v >= hi)))
    return k, 2 * len(iq)


def cp_upper(k, n):
    return 1.0 if n == 0 else (1.0 if k >= n else float(beta.ppf(0.975, k + 1, n - k)))


def message_build(a, b, paths, cfg, conv_a, conv_b, meas_a, meas_b):
    """The pair built exactly as run_batch builds it (overlay, one_real, re-snap, messages,
    quantize), with quantize's counts. Returns (quantize stats, re-snap stats)."""
    x, mx, ma = load_conditioned(paths[a])
    y, my, mb = load_conditioned(paths[b])
    ma["drone"], mb["drone"] = a, b
    pair_id = f"{a}__{b}"
    combined, gaps, meta = overlap_overlay(x, mx, ma, y, my, mb, cfg)
    combined = build_background(x, y, mx, my, "one_real", zeroed=combined,
                                floor_x=meas_a["floor_power"], floor_y=meas_b["floor_power"])
    combined, snap_st = snap_other_recording(
        combined, x, y, mx, my, conv_a, conv_b,
        rng=np.random.default_rng([assembly.pair_seed(pair_id, cfg.seed), 4]),
        floor_x=meas_a["floor_power"], floor_y=meas_b["floor_power"])
    fs = meta["fs_hz"]
    chain = MessageChain(cfg, fs, rng=np.random.default_rng([assembly.pair_seed(pair_id, cfg.seed), 2]),
                         floor_power=pair_floor_power("one_real", meas_a, meas_b), flaws=meas_a)
    injected, ins = synthesize_and_insert(combined, gaps, cfg,
                                          np.random.default_rng(assembly.pair_seed(pair_id, cfg.seed)),
                                          fs, chain=chain)
    q_st = {}
    quantize(injected, cfg.adc_bits, conv_a, before=combined,
             rng=np.random.default_rng([assembly.pair_seed(pair_id, cfg.seed), 3]), stats=q_st)
    q_st["n_messages"] = sum(1 for r in ins if r["inserted"])
    return q_st, snap_st


def check_pair(a, b, paths, cfg):
    t0 = time.time()
    meas_a, meas_b = load_measurements(MEASURED, a), load_measurements(MEASURED, b)
    fx, fy = float(meas_a["floor_power"]), float(meas_b["floor_power"])
    conv_a, conv_b = load_converter(CONVERTER, a), load_converter(CONVERTER, b)
    x, mx, meta = load_conditioned(paths[a])
    y, my, meta_y = load_conditioned(paths[b])
    fs = meta["fs_hz"]
    n = min(len(x), len(y))
    x, mx, y, my = x[:n], mx[:n].astype(bool), y[:n], my[:n].astype(bool)
    pair_id = f"{a}__{b}"
    row = {"recording_a": a, "recording_b": b, "samples": n, "floor_a": fx, "floor_b": fy}

    bg = build_background(x, y, mx, my, mode="one_real", floor_x=fx, floor_y=fy)
    row["a1_selection_pre_resnap"] = selection_check(bg, x, y, mx, my, np.sqrt(fx / fy))
    out, st = snap_other_recording(bg, x, y, mx, my, conv_a, conv_b,
                                   np.random.default_rng([assembly.pair_seed(pair_id, SEED), 4]),
                                   floor_x=fx, floor_y=fy)
    f = st["factor_analog"]
    row.update({k: st[k] for k in ("n_region", "n_only_b", "n_both", "n_runs_b", "n_runs_both",
                                   "factor_analog", "factor_pr40", "factor_codes")})
    # R1, R2 (recomputed here, not taken from the function's own stats)
    region = np.flatnonzero(my)
    share, empty = on_grid(conv_a, out[region])
    row.update(r1_on_grid_share=share, r2_on_empty_codes=empty)
    # R5
    keep = ~my
    row["r5_untouched_identical"] = bool(np.array_equal(out[keep].view(np.float32),
                                                        bg[keep].view(np.float32)))
    # R6 (outside messages): B region clipped at A's limits; B already at its own limits
    row.update(r6_b_region_clipped_samples=st["clipped"], r6_b_region_clipped_i=st["clipped_i"],
               r6_b_region_clipped_q=st["clipped_q"], r6_b_at_own_limits_values=st["b_at_own_limits"])
    k_a, n_a = clip_share_values(conv_a, x[mx])
    row.update(r6_a_burst_clipped_values=k_a, r6_a_burst_values=n_a,
               r6_a_burst_clip_share=k_a / n_a, r6_a_burst_cp_upper=cp_upper(k_a, n_a))
    del bg
    gc.collect()
    # R4: A1's gap check on the re-snapped output
    print("  gap floor (re-snapped output)...", flush=True)
    row["r4_gap_db"] = db(floor_of(out, mx | my, fs)["floor_power"], fx)
    del out
    gc.collect()
    print("  both_real control...", flush=True)
    both = build_background(x, y, mx, my, mode="both_real")
    bf = floor_of(both, mx | my, fs)["floor_power"]
    row.update(r4_v4b_rise_db=db(bf, fx), r4_v4b_error_db=db(bf, fx + fy))
    del both
    gc.collect()
    # R7: A's file given as B's must stop
    s = int(region[0])
    w = slice(s, min(n, s + 2_000_000))                 # a stretch that starts with B transmitting
    try:
        snap_other_recording(x[w].copy(), x[w], y[w], mx[w], my[w], conv_a, conv_a,
                             np.random.default_rng(0))
        row["r7_wrong_file_raises"] = False
    except ValueError:
        row["r7_wrong_file_raises"] = True
    # R3: function level, all of B's quiet time
    print("  B's noise before / after (all of B's quiet time)...", flush=True)
    del x
    gc.collect()
    bands = find_band(y, my, fs)
    before = (y * np.float32(f)).astype(np.complex64)
    d0 = floor_of(before, my, fs, bands)
    after, st3 = snap_other_recording(before, y, y, np.zeros(n, bool), ~my, conv_a, conv_b,
                                      np.random.default_rng([assembly.pair_seed(pair_id, SEED), 40]))
    del before
    gc.collect()
    d1 = floor_of(after, my, fs, bands)
    terms = predicted_noise_terms(conv_a, conv_b, f)
    r = terms["ratio"]
    dc0 = d0["floor_power"] - d0["floor_power_no_dc"]
    # section 8.1: the re-snap moves B's offset (DC) from B's noise centre to A's, so the DC part
    # is the measured one with the model's change (B's centre out, A's in); the literal 6.1
    # prediction (DC part held fixed) is reported next to it
    dc1 = max(dc0 - terms["dc_before"] + terms["dc_after"], 0.0)
    pred = db(d0["floor_power_no_dc"] * r + dc1, d0["floor_power"])
    pred_fixed = db(d0["floor_power_no_dc"] * r + dc0, d0["floor_power"])
    meas = db(d1["floor_power"], d0["floor_power"])
    row.update(r3_floor_before=d0["floor_power"], r3_floor_after=d1["floor_power"],
               r3_measured_change_db=meas, r3_predicted_change_db=pred,
               r3a_diff_db=meas - pred, r3b_b_vs_a_db=db(d1["floor_power"], fx),
               r3_predicted_change_db_dc_fixed=pred_fixed, r3a_diff_db_dc_fixed=meas - pred_fixed,
               r3_noise_ratio_db=db(r, 1.0), r3_dc_before=dc0, r3_dc_after=d1["floor_power"] - d1["floor_power_no_dc"],
               r3_dc_after_predicted=dc1, r3_noise_after=d1["floor_power_no_dc"],
               r3_noise_measured_change_db=db(d1["floor_power_no_dc"], d0["floor_power_no_dc"]),
               r3_pr40_scaled_b_vs_a_db=db(d0["floor_power"] * (fx / fy) / f ** 2, fx),
               r3_quiet_on_grid=st3["on_grid_share"], r3_quiet_runs=st3["n_runs_b"])
    del after, y
    gc.collect()
    # R6 (inside messages): the pair built as run_batch builds it, with messages
    print("  message build (run_batch path)...", flush=True)
    try:
        q_st, _ = message_build(a, b, paths, cfg, conv_a, conv_b, meas_a, meas_b)
        clipped_msg = q_st["clipped_i"] + q_st["clipped_q"]
        row.update(r6_msg_touched=q_st["touched"], r6_msg_clipped_values=clipped_msg,
                   r6_msg_clip_share=clipped_msg / max(2 * q_st["touched"], 1),
                   quantize_lock_passed=True, n_messages=q_st["n_messages"],
                   msg_background_on_empty_code=q_st["background_on_empty_code"])
    except ValueError as e:                             # quantize's lock refused the background
        row.update(quantize_lock_passed=False, quantize_error=str(e), r6_msg_clip_share=float("inf"))

    rules = {
        "R1": row["r1_on_grid_share"] >= GRID_SHARE,
        "R2": row["r2_on_empty_codes"] == 0,
        "R3a": abs(row["r3a_diff_db"]) <= R3A_DB,
        "R3b": abs(row["r3b_b_vs_a_db"]) <= R3B_DB,
        "R4": (row["a1_selection_pre_resnap"] and abs(row["r4_gap_db"]) <= A1_DB
               and abs(row["r3b_b_vs_a_db"]) <= A1_DB and row["r4_v4b_rise_db"] > A1_DB
               and abs(row["r4_v4b_error_db"]) <= A1_DB),
        "R5": row["r5_untouched_identical"],
        "R6": row["r6_msg_clip_share"] <= row["r6_a_burst_cp_upper"],
        "R7": row["r7_wrong_file_raises"],
    }
    row["rules"] = {k: "PASS" if v else "FAIL" for k, v in rules.items()}
    row["status"] = "PASS" if all(rules.values()) else "FAIL"
    row["seconds"] = round(time.time() - t0, 1)
    return row


def prepare(rec_dir, work):
    found = {os.path.splitext(f)[0]: os.path.join(d, f)
             for d, _, files in os.walk(rec_dir) for f in files if f.endswith(".dat")}
    missing = [r for r in RECORDINGS if r not in found]
    if missing:
        raise SystemExit(f"recordings not found: {missing}")
    cfg, rows, paths = Config(), [], {}
    for name, drone in RECORDINGS.items():
        out = os.path.join(work, f"{name}_conditioned.npz")
        iq, mask, meta = condition_file(found[name], cfg, drone)
        save_conditioned(out, iq, mask, meta)
        paths[name] = out
        rows.append({"drone_model": drone, "condition": "clean", "source_file": name + ".dat",
                     "conditioned_npz_path": out, "fs_hz": cfg.fs_hz, "fc_hz": cfg.fc_hz,
                     "duration_s": len(iq) / cfg.fs_hz, "activity_fraction": float(mask.mean())})
        print(f"  conditioned {name}", flush=True)
        del iq, mask
        gc.collect()
    cat = os.path.join(work, "catalog.csv")
    write_catalog(cat, rows)
    return paths, cat


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A6_resnap_evidence.json"))
    ap.add_argument("--keep-work", action="store_true")
    ap.add_argument("--seed", type=int, default=SEED, help="base seed (pair streams, message build)")
    args = ap.parse_args()
    globals()["SEED"] = args.seed
    if os.path.exists(args.work):
        raise SystemExit("--work must be a new folder")
    os.makedirs(args.work)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip())
    cfg = Config(background_mode="one_real", snr_mode="floor", msg_snr_db=20.0,
                 receiver_flaws_dir=MEASURED, adc_bits=12, adc_converter_dir=CONVERTER, seed=SEED)
    try:
        paths, cat = prepare(args.recordings, args.work)
        rows = []
        for i, (a, b) in enumerate(PAIRS, 1):
            print(f"=== pair {i}/6: {a} + {b} ===", flush=True)
            rows.append(check_pair(a, b, paths, cfg))
            r = rows[-1]
            print(f"  {r['rules']}  factor analog {r['factor_analog']:.6f} / PR 40 {r['factor_pr40']:.6f}; "
                  f"R3 measured {r['r3_measured_change_db']:+.4f} predicted {r['r3_predicted_change_db']:+.4f}; "
                  f"B vs A {r['r3b_b_vs_a_db']:+.4f} dB  ({r['seconds']} s)", flush=True)
            gc.collect()
        print("=== smoke build: run_batch, one_real + adc_bits 12, 1 pair ===", flush=True)
        try:
            labels, _, _ = assembly.run_batch(cat, cfg, os.path.join(args.work, "iq"), max_pairs=1)
            smoke = {"pairs": 1, "examples": 0 if labels is None else int(len(labels)),
                     "interdrone_present": 0 if labels is None else int(labels["interdrone_present"].sum()),
                     "pair": None if labels is None else f"{labels['rec_a'].iloc[0]}__{labels['rec_b'].iloc[0]}",
                     "status": "PASS" if labels is not None and len(labels) else "FAIL"}
        except ValueError as e:
            smoke = {"status": "FAIL", "error": str(e)}
    finally:
        if not args.keep_work:
            shutil.rmtree(args.work, ignore_errors=True)
    ok = all(r["status"] == "PASS" for r in rows) and smoke["status"] == "PASS"
    ev = {"commit": commit, "uncommitted_changes": dirty, "seed": SEED, "pairs": rows, "smoke_build": smoke,
          "verdict": "PASS" if ok else "FAIL"}
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(ev, fh, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    print(f"FINAL: {sum(r['status'] == 'PASS' for r in rows)}/6 pairs PASS; evidence {args.out}")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

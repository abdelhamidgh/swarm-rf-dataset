"""A6 re-snap on NEW recordings: rules N1-N8 of docs/validation/A6_rounding.md, section 9.

    python scripts/validate_resnap_new_recordings.py measure --new FY_new --used FY --work FOLDER
    python scripts/validate_resnap_new_recordings.py run     --new FY_new --work FOLDER

--new   folder searched (with subfolders) for the 18 .dat files Phase A did not use
--used  the same for the 12 used ones (only to find identical files)
--work  a NEW folder for the conditioned recordings (about 13 GB); deleted at the end

measure  checks which recordings are usable (9.2), makes their measurement and converter files in
         configs/realism/new_recordings/ with the committed scripts, and writes how much B is turned up and
         how much of B's quiet time holds a band signal, per pair (9.3). It never calls the re-snap.
run      the frozen run: validate_resnap.check_pair (round 3's code, not changed) on the 6 pairs, judged by
         N1-N8. Exit code 0 only when every pair passes.
"""
import argparse
import gc
import hashlib
import json
import os
import shutil
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

import measure_recordings  # noqa: E402
import validate_resnap as v  # noqa: E402
from swarmrf.conditioning import activity_mask, normalize  # noqa: E402
from swarmrf.config import Config  # noqa: E402
from swarmrf.io import load_conditioned, read_catalog, read_iq_dat  # noqa: E402
from swarmrf.realism.background import build_background  # noqa: E402
from swarmrf.realism.converter import (GRID_SHARE, analog_factor, clean_windows_of, load_converter,  # noqa: E402
                                       measure_converter, save_converter)
from swarmrf.realism.measure import find_band  # noqa: E402
from swarmrf.realism.params import load_measurements  # noqa: E402

FROZEN = "aaa71d1"                                       # round 3's code
FROZEN_FILES = ("src/swarmrf/realism/converter.py", "scripts/validate_resnap.py")
NEW = os.path.join(ROOT, "configs", "realism", "new_recordings")
MEASURED, CONVERTER = os.path.join(NEW, "measured"), os.path.join(NEW, "converter")
VALIDATION = os.path.join(ROOT, "docs", "validation")
FS = 60e6
SEED = 20261223
MODEL = {"AIR": "DJI_Air_2S", "DIS": "Parrot_Disco", "INS": "DJI_Inspire_2", "MIN": "DJI_Mavic_Mini",
         "MA1": "DJI_Mavic_Pro", "MAV": "DJI_Mavic_2"}
PAIRS = [("AIR_0010_03", "INS_0010_04"), ("MA1_0010_02", "AIR_0010_02"), ("MA1_0010_03", "MAV_0010_02"),
         ("MAV_0010_03", "MIN_0010_02"), ("MIN_0010_03", "MA1_0010_04"), ("MIN_0010_04", "MAV_0010_04")]
HARD = 0                                                 # index of the hard pair (9.2)
N3_DB, N4_DB = 0.25, 0.5
CLIP_SHARE, CLIP_MIN, GAIN_STEP_DB, BLOCK_S = 1e-3, 100, 3.0, 0.05
RISKY_FACTOR, RISKY_BAND = 2.0, 0.5


# --- which recordings are usable (9.2) ---------------------------------------------------
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def clipped_share(raw, mask):
    """Largest share of the samples inside the activity mask that sit on one extreme code (I or Q), when that
    code occurs at least CLIP_MIN times."""
    out = 0.0
    for part in (raw.real, raw.imag):
        for e in (part.min(), part.max()):
            at = part == e
            if int(at.sum()) >= CLIP_MIN and mask.any():
                out = max(out, float(at[mask].mean()))
    return out


def gain_step(raw, fs=FS):
    """Biggest step (dB) of the quiet level between two neighbouring BLOCK_S blocks, and when (s). Quiet level =
    10th percentile of the powers (offset removed) of 8 us windows. More than GAIN_STEP_DB: the gain changed."""
    w, block = int(round(8e-6 * fs)), int(round(BLOCK_S * fs))
    level = []
    for s in range(0, len(raw) - block + 1, block):
        x = raw[s:s + block]
        level.append(np.percentile(x[:len(x) // w * w].reshape(-1, w).var(axis=1), 10))
    step = np.abs(np.diff(10 * np.log10(np.maximum(level, 1e-30))))
    k = int(np.argmax(step))
    return float(step[k]), round((k + 1) * BLOCK_S, 3)


def check_usable(path, used_hashes, cfg):
    row = {"recording": os.path.splitext(os.path.basename(path))[0], "sha256": sha256(path)}
    if row["sha256"] in used_hashes:
        return {**row, "left_out": ["identical to a recording used in Phase A"]}
    raw = read_iq_dat(path)
    mask = np.asarray(activity_mask(normalize(raw), FS, cfg.activity_win_ms, cfg.activity_k), bool)
    row["clipped_share"] = clipped_share(raw, mask)
    row["gain_step_db"], row["gain_step_at_s"] = gain_step(raw)
    row["left_out"] = ((["clipped"] if row["clipped_share"] >= CLIP_SHARE else [])
                       + (["the receiver's gain changes"] if row["gain_step_db"] > GAIN_STEP_DB else []))
    return row


# --- the rules (9.1) ---------------------------------------------------------------------
def judge(row):
    """N1-N8 from the numbers of validate_resnap.check_pair (N5 is reported only)."""
    rules = {
        "N1": row["r1_on_grid_share"] >= GRID_SHARE,
        "N2": row["r2_on_empty_codes"] == 0,
        "N3": abs(row["r3b_b_vs_a_db"]) <= N3_DB,
        "N4": (row["a1_selection_pre_resnap"] and abs(row["r4_gap_db"]) <= N4_DB
               and row["r4_v4b_rise_db"] > N4_DB and abs(row["r4_v4b_error_db"]) <= N4_DB),
        "N6": row["r5_untouched_identical"],
        "N7": row["r6_msg_clip_share"] <= row["r6_a_burst_cp_upper"],
        "N8": row["r7_wrong_file_raises"],
    }
    return {k: "PASS" if ok else "FAIL" for k, ok in rules.items()}


def verdicts(statuses):
    """(overall, pairs 2-6 only): the overall verdict needs every pair."""
    ordinary = [s for i, s in enumerate(statuses) if i != HARD]
    return tuple("PASS" if all(s == "PASS" for s in g) else "FAIL" for g in (statuses, ordinary))


# --- the two stages ----------------------------------------------------------------------
def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def provenance():
    return {"commit": git("rev-parse", "--short", "HEAD"),
            "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
            "resnap_code_same_as_round_3": not git("diff", "--name-only", FROZEN, "--", *FROZEN_FILES),
            "seed": SEED}


def use_new_recordings():
    """Point the frozen script at the new recordings (its own values: the 12 of Phase A)."""
    v.RECORDINGS = {r: MODEL[r[:3]] for r in sorted(r for p in PAIRS for r in p)}
    v.PAIRS, v.SEED, v.MEASURED, v.CONVERTER = PAIRS, SEED, MEASURED, CONVERTER


def dat_files(folder):
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if f.endswith(".dat"))


def check_unique_names(paths):
    """Recordings are looked up by file name only, so two files of the same name (in two subfolders) would
    silently stand in for each other: stop and name them."""
    by_name = {}
    for p in paths:
        by_name.setdefault(os.path.splitext(os.path.basename(p))[0].lower(), []).append(p)
    double = [" and ".join(ps) for _, ps in sorted(by_name.items()) if len(ps) > 1]
    if double:
        raise SystemExit("recording file names must be unique: " + "; ".join(double))


def write_json(path, d):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))


def measure(a):
    ev, cfg = provenance(), Config()
    used = {sha256(p) for p in dat_files(a.used)}
    if len(used) != 12:
        raise SystemExit(f"--used must hold the 12 Phase A recordings, found {len(used)}")
    ev["recordings"] = []
    for p in dat_files(a.new):
        ev["recordings"].append(check_usable(p, used, cfg))
        print(" ", {k: x for k, x in ev["recordings"][-1].items() if k != "sha256"}, flush=True)
    usable = sorted(r["recording"] for r in ev["recordings"] if not r["left_out"])
    if usable != sorted(v.RECORDINGS):
        raise SystemExit(f"usable recordings differ from section 9.2: {usable}")
    paths, cat = v.prepare(a.new, a.work)
    measure_recordings.run(read_catalog(cat), MEASURED)
    raw_path = {os.path.splitext(os.path.basename(p))[0]: p for p in dat_files(a.new)}
    for name in usable:                                  # as scripts/measure_converter.py does by default
        raw = read_iq_dat(raw_path[name])
        save_converter(measure_converter(raw, name=name, source_file=raw_path[name], fs=FS,
                                         clean=clean_windows_of(raw, FS)), CONVERTER)
        print(f"  converter file: {name}", flush=True)
        del raw
        gc.collect()
    ev["pairs"] = []
    for i, (ra, rb) in enumerate(PAIRS, 1):
        ca, cb = load_converter(CONVERTER, ra), load_converter(CONVERTER, rb)
        f = analog_factor(ca, cb) * float(ca.std) * ca.scale / (float(cb.std) * cb.scale)
        y, my, _ = load_conditioned(paths[rb])
        my = np.asarray(my, bool)
        on = np.asarray(find_band(y, my, FS)["band_on_mask"], bool)
        share = float(np.mean(on[~my]))
        ev["pairs"].append({"pair": i, "recording_a": ra, "recording_b": rb, "b_turned_up_codes": f,
                            "band_share_of_b_quiet_time": share,
                            "risky": bool(f > RISKY_FACTOR or share > RISKY_BAND),
                            "floor_a": load_measurements(MEASURED, ra)["floor_power"],
                            "floor_b": load_measurements(MEASURED, rb)["floor_power"]})
        print(" ", ev["pairs"][-1], flush=True)
        del y, my, on
        gc.collect()
    write_json(a.out or os.path.join(VALIDATION, "A6_new_recordings_measured.json"), ev)
    return 0


def share_without_resnap(ra, rb, paths):
    """N1 on the same background without the re-snap ('off must fail')."""
    x, mx, _ = load_conditioned(paths[ra])
    y, my, _ = load_conditioned(paths[rb])
    n = min(len(x), len(y))
    x, y, mx, my = x[:n], y[:n], np.asarray(mx, bool)[:n], np.asarray(my, bool)[:n]
    bg = build_background(x, y, mx, my, mode="one_real",
                          floor_x=float(load_measurements(MEASURED, ra)["floor_power"]),
                          floor_y=float(load_measurements(MEASURED, rb)["floor_power"]))
    return v.on_grid(load_converter(CONVERTER, ra), bg[my])[0]


def run(a):
    ev = provenance()
    if not ev["resnap_code_same_as_round_3"]:
        raise SystemExit("the re-snap code differs from round 3 (section 9: it must not change)")
    cfg = Config(background_mode="one_real", snr_mode="floor", msg_snr_db=20.0, receiver_flaws_dir=MEASURED,
                 adc_bits=12, adc_converter_dir=CONVERTER, seed=SEED)
    paths, _ = v.prepare(a.new, a.work)
    ev["pairs"] = []
    for i, (ra, rb) in enumerate(PAIRS, 1):
        print(f"=== pair {i}/6: {ra} + {rb} ===", flush=True)
        row = v.check_pair(ra, rb, paths, cfg)
        row["round_3_rules"] = row.pop("rules")
        row.pop("status")
        row["n1_share_without_resnap"] = share_without_resnap(ra, rb, paths)
        row["n1_off_fails"] = row["n1_share_without_resnap"] < GRID_SHARE
        row["rules"] = judge(row)
        row["status"] = "PASS" if all(s == "PASS" for s in row["rules"].values()) else "FAIL"
        ev["pairs"].append(row)
        print(f"  {row['status']} {row['rules']}  B vs A {row['r3b_b_vs_a_db']:+.4f} dB, gap "
              f"{row['r4_gap_db']:+.4f} dB, R3a diff {row['r3a_diff_db']:+.4f} dB, on A's codes without the "
              f"re-snap {row['n1_share_without_resnap']:.4f}  ({row['seconds']} s)", flush=True)
        gc.collect()
    ev["verdict"], ev["verdict_pairs_2_to_6"] = verdicts([r["status"] for r in ev["pairs"]])
    write_json(a.out or os.path.join(VALIDATION, "A6_new_recordings_evidence.json"), ev)
    print(f"FINAL: {sum(r['status'] == 'PASS' for r in ev['pairs'])}/6 pairs pass; verdict {ev['verdict']}; "
          f"pairs 2-6: {ev['verdict_pairs_2_to_6']}")
    return 0 if ev["verdict"] == "PASS" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=("measure", "run"))
    ap.add_argument("--new", required=True)
    ap.add_argument("--used")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.stage == "measure" and not a.used:
        ap.error("measure needs --used")
    if os.path.exists(a.work):
        raise SystemExit("--work must be a new folder")
    check_unique_names(dat_files(a.new))                 # both stages
    os.makedirs(a.work)
    use_new_recordings()
    try:
        return measure(a) if a.stage == "measure" else run(a)
    finally:
        shutil.rmtree(a.work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

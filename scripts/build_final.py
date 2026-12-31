#!/usr/bin/env python3
"""Build the final dataset in one command (Member 3). Plan: docs/FINAL_DATASET_PLAN.md.

Finds the DroneDetect .dat files under --raw, leaves out the files the team's rules exclude, cleans each one up
(Stage 1), uses the committed measurement and converter files (or measures the ones that have none), builds every
version (base and the scenario presets) with one seed and the same pairs, validates each version (built-in check
model, audit replay, label checks) and writes a summary. Read-only on the raw files.

    python scripts/build_final.py --raw D:/CLEAN-FLY --out D:/swarm_final
    python scripts/build_final.py --raw ... --out ... --versions countryside --pairs-per-recording 2
    python scripts/build_final.py --raw D:/BLUE-FLY --out ... --condition blue        (B6: a crowded radio set)

The 12 extra CLEAN recordings (those with Member 2's files in configs/realism/new_recordings) are an extra test
set only (plan, section 4): they are paired only with each other, every example is in the test split, and they
are built into <version>_extra_test next to <version>. No model is trained on them.

Disk: one pair = 400 examples = about 0.96 GB per version, and the audit needs the same again for its replay
(temporary). The script stops before a version that does not fit.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

DRONE = {"AIR": "DJI_Air_2S", "DIS": "Parrot_Disco", "INS": "DJI_Inspire_2", "MA1": "DJI_Mavic_Pro",
         "MAV": "DJI_Mavic_2", "MIN": "DJI_Mavic_Mini"}
CONDITION = {"00": "clean", "01": "blue", "10": "wifi", "11": "both"}     # the first two digits of the code
# Left out by rules fixed before any build (docs/validation/A6_rounding.md 9.2, B3_fading.md):
# clipped (AIR_0010_04, DIS_0010_02, DIS_0010_04), receiver gain step (DIS_0010_03).
# INS_0010_02 / _03 of the new set are byte copies of used ones: caught by the SHA-256 check below.
EXCLUDE = {"AIR_0010_04", "DIS_0010_02", "DIS_0010_03", "DIS_0010_04"}
# Shorter than 2 s (INS_0010_00 / _01 of CLEAN-FLY): the team uses whole 2 s recordings only.
MIN_SECONDS = 2.0
BYTES_PER_SECOND = 60e6 * 8                   # 60 MS/s, interleaved float32 I and Q
NEW_MEASURED = os.path.join(ROOT, "configs", "realism", "new_recordings", "measured")
MEASURED = [os.path.join(ROOT, "configs", "realism", "measured"),
            os.path.join(ROOT, "configs", "realism", "new_recordings", "measured")]
CONVERTER = [os.path.join(ROOT, "configs", "realism", "converter"),
             os.path.join(ROOT, "configs", "realism", "new_recordings", "converter")]
VERSIONS = ("base", "countryside", "city", "open_field")
GB_PER_PAIR = 0.96
SEED = 20261229


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def find_raw(raw, condition):
    """{name: path} of the usable flying recordings of one condition; prints what is left out and why."""
    found, seen = {}, {}
    for p in sorted(glob.glob(os.path.join(raw, "**", "*.dat"), recursive=True)):
        name = os.path.basename(p)[:-4]
        parts = name.split("_")
        if len(parts) != 3 or parts[0] not in DRONE or len(parts[1]) != 4:
            print(f"  skip {name}: not a DroneDetect name"); continue
        if parts[1][2:] != "10":
            print(f"  skip {name}: not flying"); continue
        if CONDITION.get(parts[1][:2]) != condition:
            continue
        if name in EXCLUDE:
            print(f"  skip {name}: excluded by the team's rules (clipped or gain step)"); continue
        seconds = os.path.getsize(p) / BYTES_PER_SECOND
        if seconds < MIN_SECONDS:
            print(f"  skip {name}: only {seconds:.2f} s long (shorter than {MIN_SECONDS:g} s)"); continue
        h = sha256(p)
        if h in seen:
            print(f"  skip {name}: same bytes as {seen[h]}"); continue
        seen[h] = name
        found[name] = {"path": p, "sha256": h, "bytes": os.path.getsize(p)}
    return found


def _condition_one(path, npz, drone):
    """Clean up one recording; run in its own process (see condition_all)."""
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from swarmrf.conditioning import condition_file
    from swarmrf.config import Config
    from swarmrf.io import save_conditioned
    part = npz[:-4] + ".part.npz"                    # renamed when complete, so a crash leaves no half file
    save_conditioned(part, *condition_file(path, Config(), drone))
    os.replace(part, npz)


def condition_all(found, out):
    """Each recording is cleaned up in a fresh process, so its memory (several GB) is given back before the
    next one starts; in one process, 24 recordings ran a PC out of memory."""
    import multiprocessing
    os.makedirs(out, exist_ok=True)
    ctx = multiprocessing.get_context("spawn")
    for name, f in found.items():
        f["npz"] = os.path.join(out, name + "_conditioned.npz")
        if not os.path.exists(f["npz"]):
            proc = ctx.Process(target=_condition_one, args=(f["path"], f["npz"], DRONE[name[:3]]))
            proc.start(); proc.join()
            if proc.exitcode != 0:
                raise SystemExit(f"cleaning up {name} failed (exit code {proc.exitcode})")
        print(f"  cleaned up {name}", flush=True)


def split_core_extra(found):
    """(core, extra): extra = the new recordings whose committed measurement file is Member 2's
    (configs/realism/new_recordings); they form the extra test set. Every other recording is core."""
    extra = [n for n in found if os.path.exists(os.path.join(NEW_MEASURED, n + ".json"))]
    return [n for n in found if n not in extra], extra


def gather(found, out, condition):
    """One measurement folder and one converter folder for all recordings: committed files copied, the
    others measured with the committed scripts."""
    from swarmrf.io import write_catalog
    meas, conv = os.path.join(out, "measured"), os.path.join(out, "converter")
    os.makedirs(meas, exist_ok=True); os.makedirs(conv, exist_ok=True)
    missing_m, missing_c = [], []
    for name in found:
        src = next((d for d in MEASURED if os.path.exists(os.path.join(d, name + ".json"))), None)
        if src:
            for suffix in (".json", "_band_times.csv"):
                if os.path.exists(os.path.join(src, name + suffix)):
                    shutil.copy(os.path.join(src, name + suffix), meas)
        else:
            missing_m.append(name)
        src = next((d for d in CONVERTER if os.path.exists(os.path.join(d, name + ".json"))), None)
        if src:
            shutil.copy(os.path.join(src, name + ".json"), conv)
        else:
            missing_c.append(name)
    def write(path, names):
        write_catalog(path, [{"drone_model": DRONE[n[:3]], "condition": condition, "source_file": n + ".dat",
                              "conditioned_npz_path": found[n]["npz"], "fs_hz": 60e6, "fc_hz": 2.4375e9,
                              "duration_s": 2.0, "activity_fraction": 0.0} for n in names])
        return path
    core, extra = split_core_extra(found)
    catalogs = {"": write(os.path.join(out, "catalog.csv"), core)}
    if extra:
        catalogs["_extra_test"] = write(os.path.join(out, "catalog_extra_test.csv"), extra)
    if missing_m:
        print(f"  measuring {len(missing_m)} recording(s) with no committed measurement file", flush=True)
        everything = write(os.path.join(out, "catalog_all.csv"), list(found))
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "measure_recordings.py"), "--catalog", everything,
                        "--out", meas, "--only", *missing_m], cwd=os.path.join(ROOT, "src"), check=True)
    if missing_c:
        print(f"  making {len(missing_c)} converter file(s)", flush=True)
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "measure_converter.py"),
                        *[found[n]["path"] for n in missing_c], "--out", conv], check=True)
    return catalogs, meas, conv, {"measured_here": missing_m, "converter_here": missing_c,
                                  "core_recordings": core, "extra_test_recordings": extra}


def version_config(version, meas, conv, condition, per_recording=2, all_split=""):
    from swarmrf.config import Config
    from swarmrf.scenario.presets import apply_scenario
    cfg = Config(background_mode="one_real", snr_mode="floor", msg_snr_db=20.0, freq_shift_ppm=20.0,
                 receiver_flaws_dir=meas, apply_receiver_flaws=True, adc_bits=12, adc_converter_dir=conv,
                 traffic_mode="simulated", gap_start="random", background_condition=condition,
                 max_pairs_per_recording=per_recording, all_recordings_split=all_split, seed=SEED)
    return cfg if version == "base" else apply_scenario(cfg, version)


def label_checks(outdir):
    import pandas as pd
    L = pd.read_csv(os.path.join(outdir, "labels.csv"))
    I = pd.read_csv(os.path.join(outdir, "insertion_log.csv"))
    pos = L[L["interdrone_present"].astype(bool)]
    res = {"examples": int(len(L)), "with_message": int(len(pos)), "messages": int(len(I)),
           "splits": {k: int(v) for k, v in L["split"].value_counts().items()},
           "recordings_in_two_splits": int((L.groupby("rec_a")["split"].nunique() > 1).sum()
                                           + (L.groupby("rec_b")["split"].nunique() > 1).sum()),
           "missing_labels_with_message": int(pos[["msg_snr_db"]].isna().sum().sum())}
    res["pass"] = res["recordings_in_two_splits"] == 0 and res["missing_labels_with_message"] == 0 \
        and res["with_message"] > 0
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, help="folder searched (with subfolders) for the .dat files")
    ap.add_argument("--out", required=True, help="output folder (needs about 1 GB per pair per version)")
    ap.add_argument("--versions", default=",".join(VERSIONS))
    ap.add_argument("--condition", default="clean", choices=("clean", "blue", "wifi", "both"))
    ap.add_argument("--pairs-per-recording", type=int, default=2)
    ap.add_argument("--no-audit", action="store_true", help="skip the audit replay (saves about 1 min per pair)")
    args = ap.parse_args()
    # Full paths: the measuring step runs with src/ as its working folder, where relative paths break.
    args.raw, args.out = os.path.abspath(args.raw), os.path.abspath(args.out)
    from swarmrf.cli import _run_build
    os.makedirs(args.out, exist_ok=True)
    t0 = time.time()
    print("1. finding the recordings", flush=True)
    found = find_raw(args.raw, args.condition)
    print(f"   {len(found)} usable {args.condition} flying recording(s)")
    if len(found) < 3:
        raise SystemExit("need at least 3 recordings of different drones")
    core, extra = split_core_extra(found)
    print(f"   {len(core)} core (train / val / test), {len(extra)} extra test set", flush=True)
    print("2. cleaning them up (Stage 1)", flush=True)
    condition_all(found, os.path.join(args.out, "cond"))
    print("3. measurement and converter files", flush=True)
    catalogs, meas, conv, measured_note = gather(found, args.out, args.condition)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip())
    summary = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "commit": commit,
               "uncommitted_changes": dirty, "seed": SEED, "condition": args.condition,
               "pairs_per_recording": args.pairs_per_recording, **measured_note,
               "recordings": {n: {"sha256": f["sha256"], "bytes": f["bytes"]} for n, f in found.items()},
               "versions": {}}
    from swarmrf.assembly import recording_ids, recording_splits, select_pairs
    from swarmrf.scenario.background import select_background
    from swarmrf.io import read_catalog
    stop = False
    for version in args.versions.split(","):
        for part, catalog in catalogs.items():
            name = version + part
            cfg = version_config(version, meas, conv, args.condition, args.pairs_per_recording,
                                 all_split="test" if part else "")
            cat = select_background(read_catalog(catalog), cfg.background_condition).reset_index(drop=True)
            cat["recording_id"] = recording_ids(cat)
            model_of = None if cfg.allow_same_drone_pairs else dict(zip(cat["recording_id"], cat["drone_model"]))
            split_of, _note = recording_splits(cat["recording_id"], cfg, model_of=model_of)
            cat["split"] = cat["recording_id"].map(split_of)
            n_pairs = len(select_pairs(cat, cfg.allow_same_drone_pairs, cfg.max_pairs_per_recording))
            need = n_pairs * GB_PER_PAIR * 1.1 * (1 if args.no_audit else 2)   # the audit replays into a temp copy
            print(f"4. {name}: {n_pairs} pairs, about {need:.0f} GB ({free_gb(args.out):.0f} GB free)", flush=True)
            if free_gb(args.out) < need:
                print(f"   STOP: not enough space for {name}; free space and rerun with --versions {version}")
                summary["versions"][name] = {"skipped": "not enough disk space"}
                stop = True
                break
            outdir = os.path.join(args.out, name)
            t = time.time()
            _run_build(cfg, catalog, outdir)
            res = {"pairs": n_pairs, "build_s": round(time.time() - t), **label_checks(outdir)}
            if part:
                res["pass"] = res["pass"] and set(res["splits"]) == {"test"}
            if not args.no_audit:
                a = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_clean_dataset.py"),
                                    "--catalog", catalog, "--outdir", outdir], capture_output=True, text=True)
                res["audit"] = (a.stdout.strip().splitlines() or ["(no output)"])[-1]
                res["audit_pass"] = a.returncode == 0 and res["audit"].startswith("PASS")
            rep = open(os.path.join(outdir, "validation_report.md"), encoding="utf-8").read()
            res["check_model"] = next((ln.strip("- ") for ln in rep.splitlines()
                                       if "Mean balanced accuracy" in ln), "")
            summary["versions"][name] = res
            print(f"   {name}: {res['examples']} examples, {res['with_message']} with a message, labels "
                  f"{'PASS' if res['pass'] else 'FAIL'}, audit {res.get('audit', 'skipped')}, {res['check_model']}",
                  flush=True)
            with open(os.path.join(args.out, "build_summary.json"), "w") as f:
                json.dump(summary, f, indent=2)
        if stop:
            break
    summary["total_s"] = round(time.time() - t0)
    with open(os.path.join(args.out, "build_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    print(f"Done in {summary['total_s'] / 60:.0f} min. Summary: {os.path.join(args.out, 'build_summary.json')}")


if __name__ == "__main__":
    main()

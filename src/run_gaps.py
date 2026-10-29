"""
run_gaps.py  (Member 1)

One-command runner for the Level 0 timing work. For every pair of drone
recordings it finds the gaps where NEITHER drone transmits (overlap mode),
writes a gap file, runs the checks and saves a picture.

  1. Condition every .dat listed below  (skipped if its .npz already exists)
  2. For every pair of recordings: gaps.csv + checks + gaps_check.png
  3. Write one summary table for all pairs

Run with the virtual environment active (from any folder; the .dat files are
looked up in  src/data-sample/ ):

    python src/run_gaps.py          # from the repo root
    python run_gaps.py              # from the src folder
    python run_gaps.py --force      # redo the conditioning even if .npz exist
    python run_gaps.py --mode tdma  # old strict-turn method, for comparison

Results go to the  gaps_out  folder (inside src). No folder paths are printed or
written into any output file.
"""
import argparse
import csv
import itertools
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

from swarmrf.config import Config
from swarmrf.conditioning import condition_file
from swarmrf.io import save_conditioned
from gap_file import process_pair

# ---------------------------------------------------------------------------
# EDIT THIS: the .dat files you have, with a clear drone name for each.
# Files that are not found are skipped.
# ---------------------------------------------------------------------------
DAT_FILES = [
    ("data-sample/AIR_0001_00.dat", "DJI_Mavic_Air"),
    ("data-sample/MA1_0001_00.dat", "DJI_Mavic_Pro"),
    ("data-sample/PHA_0001_00.dat", "DJI_Phantom_4"),
    ("data-sample/INS_0001_00.dat", "DJI_Inspire_2"),
    ("data-sample/MAV_0001_00.dat", "DJI_Mavic_Pro_2"),
]

# Paths are resolved relative to THIS file (the src folder), so the script works
# no matter which folder you start it from.
DAT_FILES = [(os.path.join(HERE, path), name) for path, name in DAT_FILES]
CORPUS_DIR = os.path.join(HERE, "corpus")
OUT_DIR = os.path.join(HERE, "gaps_out")


def condition_all(cfg, force=False):
    """Step 1: make one conditioned .npz per available .dat. Returns [(name, npz_path)]."""
    os.makedirs(CORPUS_DIR, exist_ok=True)
    done = []
    for dat_path, name in DAT_FILES:
        npz = os.path.join(CORPUS_DIR, f"{name}_conditioned.npz")
        if os.path.exists(npz) and not force:
            # A file cut short (e.g. the run was stopped while writing) has no
            # zip directory at its end; is_zipfile() catches that.
            if zipfile.is_zipfile(npz):
                print(f"  {name:<18} already conditioned")
                done.append((name, npz))
                continue
            print(f"  {name:<18} existing file is damaged, redoing it")
        if not os.path.exists(dat_path):
            print(f"  [SKIP] {os.path.basename(dat_path)} not found")
            continue
        iq, mask, meta = condition_file(dat_path, cfg, name)
        meta["source_file"] = os.path.basename(dat_path)   # file name only, never a folder path
        tmp = npz[:-4] + ".tmp.npz"          # write to a temp name first, so a stopped
        save_conditioned(tmp, iq, mask, meta)  # run can never leave a half-written file
        os.replace(tmp, npz)
        print(f"  {name:<18} talking {100 * mask.mean():.1f}%")
        done.append((name, npz))
    return done


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--force", action="store_true", help="redo conditioning")
    p.add_argument("--mode", choices=["overlap", "tdma"], default="overlap")
    args = p.parse_args()
    cfg = Config()

    print("=== Step 1: conditioning ===")
    recs = condition_all(cfg, args.force)
    if len(recs) < 2:
        print("\nNeed at least 2 recordings. Check the paths in DAT_FILES. Stopping.")
        sys.exit(1)

    print(f"\n=== Step 2: gaps for every pair ({args.mode} mode) ===")
    summaries = []
    for (na, pa), (nb, pb) in itertools.combinations(recs, 2):
        print(f"\n--- {na} + {nb} ---")
        out = os.path.join(OUT_DIR, f"{na}__{nb}")
        summaries.append(process_pair(pa, pb, out, args.mode, cfg))

    print("\n=== Step 3: summary ===")
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "summary.csv")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summaries[0].keys()))
        w.writeheader()
        w.writerows(summaries)
    print(f"{'pair':<40}{'gaps':>6}{'gap %':>8}{'overlap %':>11}  checks")
    for s in summaries:
        pair = f"{s['drone_1']} + {s['drone_2']}"
        print(f"{pair:<40}{s['n_gaps']:>6}{s['gap_percent']:>8.1f}{s['overlap_percent']:>11.1f}  "
              f"{'ALL PASS' if s['all_checks_passed'] else 'SOME FAIL'}")
    print("\nWrote summary.csv")
    sys.exit(0 if all(s["all_checks_passed"] for s in summaries) else 1)


if __name__ == "__main__":
    main()

"""
run_all.py

One-command pipeline runner. Does all three steps automatically:
  1. Condition every .dat file listed below
  2. Build corpus_catalog.csv from the results
  3. Run the full build (Stages 4-6) to produce the final dataset

Edit DAT_FILES below to list your actual .dat files, then just run:
    python run_all.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from swarmrf.config import Config
from swarmrf.conditioning import condition_file
from swarmrf.io import save_conditioned, load_conditioned, write_catalog

# ---------------------------------------------------------------------------
# EDIT THIS: list every .dat file you have, with a clear drone name for each.
# ---------------------------------------------------------------------------
DAT_FILES = [
    ("data-sample/AIR_0001_00.dat", "DJI_Mavic_Air"),
    ("data-sample/MA1_0001_00.dat", "DJI_Mavic_Pro"),
    ("data-sample/PHA_0001_00.dat", "DJI_Phantom_4"),
    ("data-sample/INS_0001_00.dat", "DJI_Inspire_2"),
    ("data-sample/MAV_0001_00.dat", "DJI_Mavic_Pro_2"),
    #add every remaining .dat file here
]

CORPUS_DIR = "corpus"
CATALOG_PATH = "corpus_catalog.csv"
OUT_DIR = "dataset_final"


def main():
    cfg = Config()
    os.makedirs(CORPUS_DIR, exist_ok=True)
    #cfg.background = "recorded"            #if you want to keep the noise just remove the "#" at the biginning
    # --- Step 1: condition every file -------------------------------------
    print("=== Step 1: conditioning every drone recording ===")
    conditioned_paths = []
    for dat_path, drone_name in DAT_FILES:
        if not os.path.exists(dat_path):
            print(f"  [SKIP] {dat_path} not found")
            continue
        # one conditioned file per RECORDING (named after the .dat file), so two recordings
        # of the same drone model never overwrite each other
        stem = os.path.splitext(os.path.basename(dat_path))[0]
        out_path = os.path.join(CORPUS_DIR, f"{stem}_conditioned.npz")
        if out_path in conditioned_paths:
            raise SystemExit(f"Two entries in DAT_FILES map to the same output: {out_path}")
        iq, mask, meta = condition_file(dat_path, cfg, drone_name)
        save_conditioned(out_path, iq, mask, meta)
        print(f"  {drone_name:<20} talking {100*mask.mean():.1f}%  -> {out_path}")
        conditioned_paths.append(out_path)

    if not conditioned_paths:
        print("\nNo files were conditioned — check the paths in DAT_FILES. Stopping.")
        return

    # --- Step 2: build the catalog -----------------------------------------
    print("\n=== Step 2: building corpus_catalog.csv ===")
    rows = []
    for path in conditioned_paths:
        iq, mask, meta = load_conditioned(path)
        rows.append({
            "drone_model": meta["drone"], "condition": meta["condition"],
            "source_file": meta["source_file"], "conditioned_npz_path": path,
            "fs_hz": meta["fs_hz"], "fc_hz": meta["fc_hz"],
            "duration_s": len(iq) / meta["fs_hz"],
            "activity_fraction": float(mask.mean()),
        })
    write_catalog(CATALOG_PATH, rows)
    print(f"  {len(rows)} drone(s) catalogued -> {CATALOG_PATH}")
    if len(rows) < 6:
        print(f"  [NOTE] Only {len(rows)} drone(s); team's target is >= 6 for a "
              f"meaningful source-pair-held-out split.")

    # --- Step 3: run the full build -----------------------------------------
    print("\n=== Step 3: running the full pipeline (Stages 4-6) ===")
    from swarmrf.cli import _run_build
    _run_build(cfg, CATALOG_PATH, OUT_DIR)


if __name__ == "__main__":
    main()

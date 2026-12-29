from pathlib import Path
from swarmrf.config import Config
from swarmrf.conditioning import condition_file
from swarmrf.io import save_conditioned, write_catalog

import argparse
import shutil

parser = argparse.ArgumentParser(
    description="Prepare the original 12 A1 CLEAN recordings."
)
parser.add_argument("--data-root", required=True, type=Path)
args = parser.parse_args()
root = args.data_root.resolve()

repo = Path(__file__).resolve().parents[1]
measurement_source = repo / "configs" / "realism" / "measured"
measurement_target = root / "measurements"
measurement_target.mkdir(parents=True, exist_ok=True)

groups = {
    "AIR": ("AIR_FY", [0, 1]),
    "DIS": ("DIS_FY", [0, 1]),
    "INS": ("INS_FY", [2, 3]),
    "MA1": ("MP1_FY", [0, 1]),
    "MAV": ("MP2_FY", [0, 1]),
    "MIN": ("MIN_FY", [0, 1]),
}

out = root / "conditioned_a1"
out.mkdir(exist_ok=True)

cfg = Config()
rows = []

for code, (folder, runs) in groups.items():
    for run in runs:
        stem = f"{code}_0010_{run:02d}"
        source = root / "FY" / folder / f"{stem}.dat"
        target = out / f"{stem}_conditioned.npz"

        if not source.is_file():
            raise FileNotFoundError(source)

        print(f"[{len(rows)+1}/12] Conditioning {stem}", flush=True)

        measurement = measurement_source / f"{stem}.json"
        if not measurement.is_file():
            raise FileNotFoundError(measurement)

        shutil.copyfile(
            measurement,
            measurement_target / measurement.name
        )

        iq, mask, meta = condition_file(str(source), cfg, code)
        save_conditioned(str(target), iq, mask, meta)

        rows.append({
            "drone_model": meta["drone"],
            "condition": meta["condition"],
            "source_file": meta["source_file"],
            "conditioned_npz_path": str(target),
            "fs_hz": meta["fs_hz"],
            "fc_hz": meta["fc_hz"],
            "duration_s": len(iq) / meta["fs_hz"],
            "activity_fraction": float(mask.mean()),
        })

        print(f"Saved: {target.name}", flush=True)
        del iq, mask, meta

assert len(rows) == 12
write_catalog(str(out / "corpus_catalog.csv"), rows)
print("DONE: 12 recordings and catalog created.")

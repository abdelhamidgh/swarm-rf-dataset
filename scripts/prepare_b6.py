"""Prepare the selected DroneDetect B6 recordings."""

import argparse
import csv
import shutil
from pathlib import Path

from swarmrf.config import Config
from swarmrf.conditioning import condition_file
from swarmrf.io import save_conditioned, write_catalog, CATALOG_FIELDS


GROUPS = (
    ("AIR", "AIR_FY", (0, 1)),
    ("DIS", "DIS_FY", (0, 1)),
    ("INS", "INS_FY", (2, 3)),
    ("MA1", "MP1_FY", (0, 1)),
    ("MAV", "MP2_FY", (0, 1)),
    ("MIN", "MIN_FY", (0, 1)),
)

CONDITIONS = {
    "blue": "01",
    "wifi": "10",
    "both": "11",
}


def recording_specs(root):
    for condition, code in CONDITIONS.items():
        for drone, folder, runs in GROUPS:
            for run in runs:
                name = f"{drone}_{code}10_{run:02d}"
                source = (
                    root / "B6_raw" / condition.upper()
                    / folder / f"{name}.dat"
                )
                yield drone, condition, name, source


def load_clean_rows(root):
    clean_catalog = (
        root / "conditioned_a1" / "corpus_catalog.csv"
    )
    with clean_catalog.open(
        encoding="utf-8-sig", newline=""
    ) as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != CATALOG_FIELDS:
            raise ValueError("Unexpected CLEAN catalog schema")
        clean_rows = list(reader)

    expected = {
        f"{drone}_0010_{run:02d}"
        for drone, _, runs in GROUPS
        for run in runs
    }
    actual = {
        Path(r["source_file"]).stem for r in clean_rows
    }

    if len(clean_rows) != 12 or actual != expected:
        raise ValueError("Unexpected CLEAN recording set")

    for row in clean_rows:
        if row["condition"].lower() != "clean":
            raise ValueError("Invalid CLEAN condition")
        if not Path(row["conditioned_npz_path"]).is_file():
            raise FileNotFoundError(
                row["conditioned_npz_path"]
            )

    return clean_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--only", help="Prepare one recording ID")
    args = parser.parse_args()

    root = args.data_root.resolve()
    specs = list(recording_specs(root))

    for _, _, _, source in specs:
        if not source.is_file():
            raise FileNotFoundError(source)
        size = source.stat().st_size
        if size == 0 or size % 8:
            raise ValueError(f"Invalid IQ file size: {source}")

    if args.only:
        specs = [s for s in specs if s[2] == args.only]
        if not specs:
            parser.error("Unknown recording ID")

    out = root / (
        "B6_pilot" if args.only else "conditioned_b6"
    )
    out.mkdir(parents=True, exist_ok=True)

    required = sum(
        s[3].stat().st_size * 9 // 8 for s in specs
    )
    if shutil.disk_usage(out).free < required + 1024**3:
        raise OSError("Insufficient free disk space")

    clean_rows = load_clean_rows(root) if not args.only else []

    cfg = Config()
    rows = []

    for index, (drone, condition, name, source) in enumerate(specs, 1):
        target = out / f"{name}_conditioned.npz"
        print(f"[{index}/{len(specs)}] {name}", flush=True)

        iq, mask, meta = condition_file(
            str(source), cfg, drone, condition=condition
        )

        if len(iq) != len(mask):
            raise ValueError(f"IQ/mask length mismatch: {name}")
        if len(iq) != source.stat().st_size // 8:
            raise ValueError(f"Unexpected sample count: {name}")

        save_conditioned(str(target), iq, mask, meta)

        rows.append({
            "drone_model": drone,
            "condition": condition,
            "source_file": str(source),
            "conditioned_npz_path": str(target),
            "fs_hz": meta["fs_hz"],
            "fc_hz": meta["fc_hz"],
            "duration_s": len(iq) / meta["fs_hz"],
            "activity_fraction": float(mask.mean()),
        })

        del iq, mask, meta

    write_catalog(str(out / "corpus_catalog.csv"), rows)

    if not args.only:
        write_catalog(
            str(out / "corpus_catalog_all.csv"),
            clean_rows + rows,
        )

    print(f"FINAL: {len(rows)} recordings prepared")


if __name__ == "__main__":
    main()

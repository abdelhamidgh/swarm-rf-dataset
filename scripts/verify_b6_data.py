"""Verify the integrity of conditioned B6 recordings."""

import argparse
import csv
from pathlib import Path

import numpy as np


def historical_main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or args.out.is_symlink():
        parser.error("Output evidence already exists")

    root = args.data_root.resolve()
    catalog = root / "conditioned_b6" / "corpus_catalog.csv"

    with catalog.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    if len(rows) != 36:
        raise ValueError("Expected exactly 36 B6 recordings")

    results = []

    for index, row in enumerate(rows, 1):
        source = Path(row["source_file"])
        target = Path(row["conditioned_npz_path"])
        name = source.stem

        with np.load(target, allow_pickle=True) as data:
            iq = data["iq"]
            mask = data["mask"]
            meta = data["meta"].item()

        finite = all(
            np.isfinite(iq[i:i+1000000]).all()
            for i in range(0, len(iq), 1000000)
        )

        mean_abs = float(abs(iq.mean(dtype=np.complex128)))
        variance = float(iq.var(dtype=np.complex128).real)
        activity = float(mask.mean())

        checks = {
            "sample_count": len(iq) == source.stat().st_size // 8,
            "mask_length": len(mask) == len(iq),
            "iq_dtype": iq.dtype == np.complex64,
            "mask_dtype": mask.dtype == np.bool_,
            "finite_iq": finite,
            "normalized_mean": mean_abs < 1e-5,
            "normalized_variance": abs(variance - 1) < 1e-5,
            "fs_match": meta["fs_hz"] == float(row["fs_hz"]) == 60000000,
            "fc_match": meta["fc_hz"] == float(row["fc_hz"]) == 2437500000,
            "drone_match": meta["drone"] == row["drone_model"],
            "condition_match": meta["condition"] == row["condition"],
            "source_match": Path(meta["source_file"]) == source,
            "duration_match": abs(
                len(iq) / meta["fs_hz"] - float(row["duration_s"])
            ) < 1e-10,
            "activity_match": abs(
                activity - float(row["activity_fraction"])
            ) < 1e-10,
        }

        passed = all(checks.values())
        failed = ";".join(k for k, v in checks.items() if not v)

        results.append({
            "recording_id": name,
            "drone_model": row["drone_model"],
            "condition": row["condition"],
            "samples": len(iq),
            "mean_abs": mean_abs,
            "variance": variance,
            "activity_fraction": activity,
            **checks,
            "status": "PASS" if passed else "FAIL",
            "failed_checks": failed,
        })

        print(
            f"[{index}/{len(rows)}] {name}: "
            f"{'PASS' if passed else 'FAIL'} {failed}",
            flush=True,
        )

        del iq, mask, meta

    args.out.parent.mkdir(parents=True, exist_ok=True)

    with args.out.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)

    passed_count = sum(r["status"] == "PASS" for r in results)

    print("Evidence:", args.out)
    print(f"FINAL: {passed_count}/{len(results)} recordings passed")

    return 0 if passed_count == len(results) == 36 else 1


def main():
    """Use frozen-reference verification by default."""
    import sys
    from scripts.verify_b6_reference import main as reference_main

    if "--historical-integrity-only" in sys.argv:
        sys.argv.remove("--historical-integrity-only")
        return historical_main()

    return reference_main()


if __name__ == "__main__":
    raise SystemExit(main())

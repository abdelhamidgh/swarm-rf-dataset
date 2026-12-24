"""Validate B6 catalog selection and real pipeline integration."""
import argparse
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from swarmrf import assembly
from swarmrf.config import Config
from swarmrf.scenario.background import select_background


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    catalog = pd.read_csv(args.catalog)
    original = catalog.copy(deep=True)

    for condition in ("", "clean", "blue", "wifi", "both"):
        selected = select_background(catalog, condition)
        expected = 48 if condition == "" else 12
        assert len(selected) == expected

        if condition:
            assert selected["condition"].eq(condition).all()
            assert selected["drone_model"].nunique() == 6

        assert selected["conditioned_npz_path"].is_unique
        assert all(
            Path(p).is_file()
            for p in selected["conditioned_npz_path"]
        )

    pd.testing.assert_frame_equal(catalog, original)

    args.out.mkdir(parents=True, exist_ok=False)
    original_load = assembly.load_conditioned
    results = []

    for condition in ("clean", "blue", "wifi", "both"):
        print(f"START: {condition}", flush=True)

        allowed = {
            Path(p).resolve()
            for p in catalog.loc[
                catalog["condition"] == condition,
                "conditioned_npz_path"
            ]
        }

        loaded = []

        def tracked_load(path, *args, **kwargs):
            actual = Path(path).resolve()
            assert actual in allowed, f"Wrong recording: {actual}"
            loaded.append(actual)
            return original_load(path, *args, **kwargs)

        cfg = Config(
            seed=2027,
            background_condition=condition,
            background_mode="both_real",
            snr_mode="fixed",
            noise_type="none",
            adc_bits=0,
            apply_receiver_flaws=False,
        )

        target = args.out / condition

        with patch.object(
            assembly, "load_conditioned",
            side_effect=tracked_load
        ):
            labels, insertions, fs = assembly.run_batch(
                str(args.catalog), cfg,
                str(target / "iq"), max_pairs=1
            )

        assert len(loaded) == 2
        assert len(set(loaded)) == 2
        assert labels is not None and len(labels) > 0

        labels.to_csv(target / "labels.csv", index=False)
        insertions.to_csv(
            target / "insertion_log.csv", index=False
        )

        results.append({
            "condition": condition,
            "recording_a": loaded[0].name,
            "recording_b": loaded[1].name,
            "examples": len(labels),
            "fs_hz": fs,
            "status": "PASS",
        })

        pd.DataFrame(results).to_csv(
            args.out / "integration_results.csv", index=False
        )
        print(f"PASS: {condition} | {len(labels)} examples",
              flush=True)

    print(pd.DataFrame(results).to_string(index=False))
    print("FINAL: All four conditions passed")


if __name__ == "__main__":
    main()

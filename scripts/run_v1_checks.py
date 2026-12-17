"""Phase A V1 validation runner (Member 4)."""

import argparse
import json
from pathlib import Path

import numpy as np


def check_quantization(iq, bits=12, full_scale=1.0):
    """Check the ADC grid and report boundary occupancy."""
    if bits != 12:
        raise ValueError("Phase A requires 12-bit quantization")

    if not np.isfinite(full_scale) or full_scale <= 0:
        raise ValueError("Invalid full scale")

    iq = np.asarray(iq)

    if iq.size == 0 or not np.iscomplexobj(iq):
        raise ValueError("Expected non-empty complex IQ")

    step = full_scale / 2047
    low = -2048
    high = 2047

    total = 0
    invalid = 0
    off_grid = 0
    outside = 0
    boundary = 0

    for part in (iq.real, iq.imag):
        values = part.astype(np.float64)
        total += values.size

        finite = np.isfinite(values)
        invalid += int(np.count_nonzero(~finite))

        codes = values[finite] / step
        rounded = np.rint(codes)

        off_grid += int(np.count_nonzero(
            np.abs(codes - rounded) > 0.0002
        ))

        outside += int(np.count_nonzero(
            (rounded < low) | (rounded > high)
        ))

        boundary += int(np.count_nonzero(
            (rounded == low) | (rounded == high)
        ))

    passed = invalid == 0 and off_grid == 0 and outside == 0

    return {
        "status": "PASS" if passed else "FAIL",
        "bits": bits,
        "full_scale": full_scale,
        "grid_step": step,
        "scalar_values": total,
        "nonfinite_values": invalid,
        "off_grid_values": off_grid,
        "outside_range_values": outside,
        "boundary_values": boundary,
        "boundary_rate": boundary / total,
    }


def check_dataset_quantization(iq_dir, bits=12, full_scale=1.0):
    """Validate every saved IQ example in a build."""
    files = sorted(Path(iq_dir).rglob("*.npy"))

    if not files:
        return {
            "status": "BLOCKED",
            "reason": "No IQ files found",
            "files_checked": 0,
        }

    results = []

    for path in files:
        try:
            iq = np.load(path, mmap_mode="r", allow_pickle=False)
            result = check_quantization(iq, bits, full_scale)
        except (ValueError, OSError, EOFError) as exc:
            result = {
                "status": "FAIL",
                "reason": str(exc),
            }

        result["file"] = str(path)
        results.append(result)

    failed = [r for r in results if r["status"] != "PASS"]

    return {
        "status": "FAIL" if failed else "PASS",
        "files_checked": len(results),
        "files_passed": len(results) - len(failed),
        "files_failed": len(failed),
        "results": results,
    }


def run_unit_checks(root=None):
    """Run Phase A component tests and collect structured results."""
    import subprocess
    import sys
    import tempfile
    import xml.etree.ElementTree as ET

    root = Path(root) if root else Path(__file__).resolve().parents[1]

    components = {
        "A0_measurements": [
            "tests/test_measure.py",
            "tests/test_measure_recordings.py",
        ],
        "A1_background": ["tests/test_background.py"],
        "A2_loudness": ["tests/test_loudness.py"],
        "A3_frequency_shift": ["tests/test_freq_shift.py"],
        "A4_receiver_flaws": ["tests/test_receiver_flaws.py"],
        "A5_order_band": ["tests/test_a5_insertion.py"],
        "A6_quantization": ["tests/test_quantize.py"],
    }

    results = {}

    for name, paths in components.items():
        missing = [p for p in paths if not (root / p).is_file()]

        if not paths or missing:
            results[name] = {
                "status": "BLOCKED",
                "reason": "Required tests not available",
                "missing_files": missing,
            }
            continue

        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "pytest.xml"

            run = subprocess.run(
                [
                    sys.executable, "-m", "pytest",
                    *paths, "-q", "--tb=short", "-rs",
                    "--junitxml", str(report),
                ],
                cwd=root,
                capture_output=True,
                text=True,
            )

            counts = {
                "tests": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "skipped": 0,
            }

            if report.is_file():
                tree = ET.parse(report)
                for suite in tree.iter("testsuite"):
                    for key, attr in (
                        ("tests", "tests"),
                        ("failed", "failures"),
                        ("errors", "errors"),
                        ("skipped", "skipped"),
                    ):
                        counts[key] += int(suite.get(attr, 0))

                counts["passed"] = (
                    counts["tests"] - counts["failed"]
                    - counts["errors"] - counts["skipped"]
                )

            if run.returncode == 1 or counts["failed"]:
                status = "FAIL"
            elif (
                run.returncode != 0
                or counts["errors"]
                or counts["skipped"]
                or counts["passed"] == 0
            ):
                status = "BLOCKED"
            else:
                status = "PASS"

            results[name] = {
                "status": status,
                "scope": "component_tests",
                "exit_code": run.returncode,
                "test_files": paths,
                **counts,
                "output": run.stdout.splitlines()[-40:],
                "errors_output": run.stderr.splitlines()[-40:],
            }

    return results



def check_converter_grid(iq, converter):
    """Check IQ against recording-specific ADC codes."""
    iq = np.asarray(iq)

    if iq.ndim != 1 or iq.size == 0 or not np.iscomplexobj(iq):
        raise ValueError("Expected non-empty 1D complex IQ")

    if converter.bits != 12:
        raise ValueError("Expected a 12-bit converter")

    finite = np.isfinite(iq)
    invalid = int(np.count_nonzero(~finite))

    ci, cq = converter.to_codes(iq[finite])

    on_grid = (
        (np.abs(ci - np.rint(ci)) <= 0.01)
        & (np.abs(cq - np.rint(cq)) <= 0.01)
    )

    off_grid = int(np.count_nonzero(~on_grid))

    return {
        "status": "PASS" if invalid == 0 and off_grid == 0 else "FAIL",
        "recording": converter.recording,
        "samples": int(iq.size),
        "nonfinite_samples": invalid,
        "off_grid_samples": off_grid,
        "on_grid_fraction": float(np.count_nonzero(on_grid) / iq.size),
    }




def check_build_quantization(dataset_dir, catalog_path):
    """Validate saved IQ against recording A's measured ADC grid."""
    import pandas as pd
    from swarmrf.noise_model import recording_model_names
    from swarmrf.realism.converter import load_converter

    dataset = Path(dataset_dir)
    required = [
        dataset / "metadata.json",
        dataset / "labels.csv",
        Path(catalog_path),
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        return {"status": "BLOCKED", "missing_files": missing}

    metadata = json.loads(required[0].read_text(encoding="utf-8"))
    cfg = metadata.get("config", {})

    expected = {
        "adc_bits": 12,
        "background_mode": "one_real",
        "noise_type": "none",
    }
    mismatches = {
        k: {"expected": v, "actual": cfg.get(k)}
        for k, v in expected.items() if cfg.get(k) != v
    }
    if mismatches:
        return {"status": "FAIL", "config_mismatches": mismatches}

    converter_dir = cfg.get("adc_converter_dir")
    if not converter_dir or not Path(converter_dir).is_dir():
        return {"status": "BLOCKED",
                "reason": "Converter directory unavailable"}

    labels = pd.read_csv(required[1], dtype=str, keep_default_na=False)
    catalog = pd.read_csv(catalog_path, dtype=str, keep_default_na=False)

    if not {"id", "rec_a"}.issubset(labels.columns):
        return {"status": "FAIL", "reason": "Missing label columns"}
    if "recording_id" not in catalog.columns:
        return {"status": "FAIL", "reason": "Missing recording_id"}
    if labels.empty or labels["id"].duplicated().any():
        return {"status": "FAIL", "reason": "Empty or duplicate labels"}
    if catalog["recording_id"].duplicated().any():
        return {"status": "FAIL", "reason": "Duplicate recording IDs"}
    if metadata.get("n_examples") != len(labels):
        return {"status": "FAIL", "reason": "Example count mismatch"}

    names = dict(zip(catalog["recording_id"],
                     recording_model_names(catalog)))
    converters = {}
    results = []

    for row in labels.itertuples(index=False):
        path = dataset / "iq" / (row.id + ".npy")
        try:
            name = names[row.rec_a]
            if name not in converters:
                converters[name] = load_converter(str(converter_dir), name)
            iq = np.load(path, mmap_mode="r", allow_pickle=False)
            result = check_converter_grid(iq, converters[name])
        except (KeyError, ValueError, OSError, EOFError) as exc:
            result = {"status": "FAIL", "reason": str(exc)}

        result["id"] = row.id
        result["rec_a"] = row.rec_a
        results.append(result)

    expected_files = {row_id + ".npy" for row_id in labels["id"]}
    actual_files = {p.name for p in (dataset / "iq").glob("*.npy")}
    extra_files = sorted(actual_files - expected_files)
    failed = sum(r["status"] != "PASS" for r in results)

    return {
        "status": "FAIL" if failed or extra_files else "PASS",
        "files_checked": len(results),
        "files_passed": len(results) - failed,
        "files_failed": failed,
        "extra_files": extra_files,
        "results": results,
    }



def main():
    parser = argparse.ArgumentParser(
        description="Phase A V1 validation runner"
    )
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    checks = run_unit_checks()
    try:
        checks["build_adc_grid"] = check_build_quantization(
            args.dataset, args.catalog
        )
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        checks["build_adc_grid"] = {
            "status": "FAIL",
            "reason": str(exc),
            "error_type": type(exc).__name__,
        }

    statuses = [r["status"] for r in checks.values()]

    if "FAIL" in statuses:
        overall = "FAIL"
    elif "BLOCKED" in statuses:
        overall = "BLOCKED"
    else:
        overall = "PASS"

    report = {
        "scope": "Preliminary Phase A component tests and saved IQ grid",
        "v1_gate": {
            "status": "FAIL" if overall == "FAIL" else "BLOCKED",
            "reason": "Full V1 acceptance checks are not integrated yet",
        },
        "dataset": str(Path(args.dataset).resolve()),
        "catalog": str(Path(args.catalog).resolve()),
        "checks": checks,
        "status": overall,
    }

    for name, result in checks.items():
        print(f"{name}: {result['status']}")

    print("Overall:", overall)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("Report:", out)
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[overall]


if __name__ == "__main__":
    raise SystemExit(main())


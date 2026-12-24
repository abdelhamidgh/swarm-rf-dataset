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


def run_unit_checks(root=None, phase="A"):
    """Run component tests for the selected phase and collect results."""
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

    if phase == "B":
        components = {
            "B1_distance": ["tests/test_b1_distance.py"],
            "B2_shadowing": ["tests/test_b2_shadowing.py"],
            "B3_fading": ["tests/test_b3_fading.py"],
            "B4_echoes": ["tests/test_b4_echoes.py"],
            "B5_extra_noise": ["tests/test_b5_extra_noise.py"],
            "B6_data_preparation": ["tests/test_prepare_b6.py"],
            "B6_background_selection": ["tests/test_b6_background.py"],
            "B6_measurements": [
                "tests/test_burst_statistics.py",
                "tests/test_own_bursts.py",
            ],
            "B8_packet_loss": ["tests/test_b8_loss.py"],
            "B_scenario_integration": ["tests/test_scenario_skeleton.py"],
        }
    elif phase != "A":
        raise ValueError(f"Unsupported phase: {phase}")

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

            try:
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
            except (OSError, subprocess.SubprocessError) as exc:
                results[name] = {
                    "status": "BLOCKED",
                    "scope": "component_tests",
                    "reason": "Test execution could not complete",
                    "error_type": type(exc).__name__,
                    "detail": str(exc),
                    "test_files": paths,
                }
                continue

            counts = {
                "tests": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "skipped": 0,
            }

            if report.is_file():
                try:
                    tree = ET.parse(report)
                except (ET.ParseError, OSError) as exc:
                    results[name] = {
                        "status": "FAIL" if run.returncode == 1 else "BLOCKED",
                        "scope": "component_tests",
                        "reason": "Invalid or unreadable pytest report",
                        "error_type": type(exc).__name__,
                        "detail": str(exc),
                        "exit_code": run.returncode,
                        "test_files": paths,
                    }
                    continue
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
        (np.abs(ci - np.rint(ci)) <= 0.001)
        & (np.abs(cq - np.rint(cq)) <= 0.001)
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
    from swarmrf.assembly import recording_ids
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
        if set(mismatches) == {"adc_bits"} and type(cfg.get("adc_bits")) is int and cfg["adc_bits"] == 0:
            return {
                "status": "BLOCKED",
                "reason": "12-bit ADC rounding is disabled",
                "config_mismatches": mismatches,
            }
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
        if "drone_model" not in catalog.columns:
            return {"status": "FAIL", "reason": "Missing drone_model"}
        catalog = catalog.reset_index(drop=True)
        catalog["recording_id"] = recording_ids(catalog)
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




def check_a1_known_truth():
    """Measure A1 background against deterministic known powers."""
    import numpy as np
    from swarmrf.assembly import build_background

    floor_a = 0.01
    floor_b = 0.04
    tolerance_db = 0.5
    n = 4000

    phase = np.tile(
        np.array([1, 1j, -1, -1j], dtype=np.complex64),
        n // 4
    )

    x = (phase * np.sqrt(floor_a)).astype(np.complex64)
    y = (phase * np.sqrt(floor_b)).astype(np.complex64)

    a = np.zeros(n, dtype=bool)
    b = np.zeros(n, dtype=bool)

    a[1000:2000] = True
    b[2000:3000] = True
    a[3000:] = True
    b[3000:] = True

    zeroed = (
        np.where(a, x, 0) + np.where(b, y, 0)
    ).astype(np.complex64)

    output = build_background(
        x, y, a, b, "one_real",
        zeroed=zeroed,
        floor_x=floor_a,
        floor_y=floor_b
    )

    regions = {
        "gap": ~(a | b),
        "a_only": a & ~b,
        "b_only": b & ~a,
    }

    measurements = {}

    for name, mask in regions.items():
        power = float(np.mean(np.abs(output[mask]) ** 2))
        error_db = (
            float(10 * np.log10(power / floor_a))
            if power > 0 and np.isfinite(power)
            else None
        )

        measurements[name] = {
            "expected_power": floor_a,
            "measured_power": power if np.isfinite(power) else None,
            "error_db": error_db,
            "status": "PASS" if (
                error_db is not None
                and abs(error_db) <= tolerance_db
            ) else "FAIL",
        }

    overlap = a & b
    expected_overlap = x[overlap] + y[overlap] * np.sqrt(
        floor_a / floor_b
    )

    overlap_ok = bool(np.allclose(
        output[overlap], expected_overlap
    ))

    passed = overlap_ok and all(
        r["status"] == "PASS"
        for r in measurements.values()
    )

    return {
        "status": "PASS" if passed else "FAIL",
        "tolerance_db": tolerance_db,
        "measurements": measurements,
        "overlap_correct": overlap_ok,
        "scope": "Synthetic known-truth A1 background"
    }



def check_a2_known_truth():
    """Measure message SNR against known target values."""
    import random
    import numpy as np
    from swarmrf.config import Config
    from swarmrf.protocol.messages import MsgType, make_random_message
    from swarmrf.synthesis import _qpsk_shape
    from swarmrf.realism.loudness import scale_to_snr

    cfg = Config()
    targets = (-10.0, 0.0, 10.0, 20.0, 30.0, 40.0)
    floors = (1e-4, 5e-4, 1e-2, 4e-2)
    scales = (1.0, 0.01, 7.0)
    tolerance_db = 0.5

    measurements = []

    for mt in MsgType:
        msg = make_random_message(
            mt, random.Random(3), 1, 2, 0
        )
        bits = np.array([
            int(b) for b in msg.build_on_air_bits()
        ])
        x = _qpsk_shape(bits, cfg.sps, cfg.rrc_beta)

        for floor in floors:
            for target in targets:
                for scale in scales:
                    original = scale * x
                    y = scale_to_snr(original, floor, target)

                    power = float(np.mean(
                        np.abs(y.astype(np.complex128)) ** 2
                    ))

                    measured = (
                        float(10 * np.log10(power / floor))
                        if power > 0 and np.isfinite(power)
                        else None
                    )

                    error = (
                        measured - target
                        if measured is not None else None
                    )

                    passed = (
                        error is not None
                        and abs(error) <= tolerance_db
                        and y.shape == original.shape
                        and np.all(np.isfinite(y))
                    )

                    measurements.append({
                        "message_type": mt.value,
                        "floor_power": floor,
                        "input_scale": scale,
                        "target_snr_db": target,
                        "measured_snr_db": measured,
                        "error_db": error,
                        "status": "PASS" if passed else "FAIL",
                    })

    failures = [
        r for r in measurements if r["status"] == "FAIL"
    ]

    errors = [
        abs(r["error_db"]) for r in measurements
        if r["error_db"] is not None
    ]

    return {
        "status": "PASS" if measurements and not failures else "FAIL",
        "scope": "Synthetic known-truth A2 SNR accuracy",
        "tolerance_db": tolerance_db,
        "total_cases": len(measurements),
        "passed_cases": len(measurements) - len(failures),
        "failed_cases": len(failures),
        "max_abs_error_db": max(errors, default=None),
        "failures": failures,
        "measurements": measurements,
    }



def check_a3_known_truth():
    """Run the existing A3 V1a known-truth validation."""
    from scripts.validate_freq_shift import v1a

    result = v1a()

    return {
        "status": "PASS" if result["pass"] else "FAIL",
        "scope": "A3 V1a frequency shift known-truth validation",
        "total_cases": result["cases"],
        "worst": result["worst"],
        "length_dtype_and_off_ok": result["length_dtype_and_off_ok"],
    }



def check_a3_v1b():
    """Run A3 blind frequency estimation under noise."""
    from scripts.validate_freq_shift import v1b

    result = v1b()

    return {
        "status": "PASS" if result["pass"] else "FAIL",
        "scope": "A3 V1b frequency estimation under noise",
        "total_cases": (
            result["messages_per_snr"] * len(result["snr_db"])
        ),
        "messages_per_snr": result["messages_per_snr"],
        "snr_db": result["snr_db"],
        "p95_limit_hz": 100,
        "acceptance_snr_db": [10, 20, 30],
    }



def check_a3_v1e():
    """Run A3 frequency shift distribution validation."""
    from scripts.validate_freq_shift import v1e

    result = v1e()

    return {
        "status": "PASS" if result["pass"] else "FAIL",
        "scope": "A3 V1e frequency shift distribution",
        "draws": result["draws"],
        "ks_statistic": result["ks_statistic"],
        "ks_p": result["ks_p"],
        "min_max_ppm": result["min_max_ppm"],
        "std_ppm": result["std_ppm"],
        "correlation_between_the_two_senders":
            result["correlation_between_the_two_senders"],
        "share_caught_if_the_range_were":
            result["share_caught_if_the_range_were"],
    }



def check_a3_pipeline(catalog_path):
    """Run A3 V1c, V1d and V1f using conditioned recordings."""
    from tempfile import TemporaryDirectory
    from scripts.validate_freq_shift import (
        BUILDS, RANGE_TEST, build, judge, judge_phase
    )

    def status(result):
        verdict = result["pass"]
        if verdict is None:
            return "BLOCKED"
        return "PASS" if verdict else "FAIL"

    with TemporaryDirectory(prefix="a3_v1_") as work:
        per_build = {}

        for seed, traffic in BUILDS:
            print(
                f"A3: seed={seed}, traffic={traffic}",
                flush=True
            )
            per_build[f"seed {seed} ({traffic})"] = build(
                str(catalog_path), work, seed, traffic
            )

        rows = [
            row for batch in per_build.values()
            for row in batch
        ]

        c = judge(rows)
        c["per_build"] = {
            name: judge(batch)
            for name, batch in per_build.items()
        }

        d = judge_phase(rows)

        ranges = {}

        for ppm, seed in RANGE_TEST:
            print(
                f"A3: seed={seed}, range=+/-{ppm} ppm",
                flush=True
            )
            batch = build(
                str(catalog_path), work, seed,
                "simulated", ppm
            )
            ranges[f"{ppm:g}"] = {
                "seed": seed,
                **judge(batch, ppm)
            }

        statuses = [status(r) for r in ranges.values()]

        f_status = (
            "FAIL" if "FAIL" in statuses
            else "BLOCKED" if "BLOCKED" in statuses
            else "PASS"
        )

        return {
            "a3_v1c": {
                "status": status(c),
                "evidence": c,
            },
            "a3_v1d": {
                "status": status(d),
                "evidence": d,
            },
            "a3_v1f": {
                "status": f_status,
                "values": ranges,
            },
        }



def check_a0_known_truth(work):
    from pathlib import Path
    import pandas as pd
    import numpy as np
    from scripts.gate_a0 import (
        v1_find_band, v1_floor, v1_v4_flaws,
    )

    root = Path(work)

    try:
        band, _ = v1_find_band(root / "band_check")
        floor = v1_floor(root / "floor_check")
        flaws, _ = v1_v4_flaws(root / "flaws_check")
        t = pd.read_csv(
            root / "flaws_check" / "flaws_check_known_truth.csv"
        )
    except FileNotFoundError as exc:
        return {"status": "BLOCKED", "reason": str(exc)}

    expected = {
        "find_band": 12,
        "measure_floor": 6,
        "receiver_flaws": 12,
    }

    groups = {
        "find_band": band,
        "measure_floor": floor,
        "receiver_flaws": flaws,
    }

    details = {}
    for name, rows in groups.items():
        details[name] = {
            "expected": expected[name],
            "total": len(rows),
            "passed": sum(r["result"] == "PASS" for r in rows),
            "rows": rows,
        }

    methods = t.groupby("method").size().to_dict()

    coverage_ok = (
        len(t) == 35
        and t["recording"].nunique() == 12
        and not t.duplicated(["recording", "method"]).any()
        and methods == {
            "bursts": 11,
            "bursts, wide": 12,
            "noise": 12,
        }
    )

    gain = (
        t["measured_q_gain"] - t["predicted_q_gain"]
    ).abs()
    phase = (
        t["measured_iq_phase_deg"]
        - t["predicted_iq_phase_deg"]
    ).abs()

    finite = (
        len(t) > 0
        and np.isfinite(gain).all()
        and np.isfinite(phase).all()
    )

    unique_cases = all(
        len({r["recording"] for r in rows}) == len(rows)
        for rows in groups.values()
    )

    complete = coverage_ok and unique_cases and all(
        d["total"] == d["expected"]
        for d in details.values()
    )

    passed = all(
        d["passed"] == d["total"]
        for d in details.values()
    ) and (t["result"] == "PASS").all() and (
        (gain <= 0.005).all()
        and (phase <= 0.2).all()
    )

    status = (
        "FAIL" if not passed or not finite
        else "BLOCKED" if not complete
        else "PASS"
    )

    return {
        "status": status,
        "scope": "A0 V1 saved known-truth evidence",
        "checks": details,
        "coverage_ok": bool(coverage_ok),
        "measurements": len(t),
        "recordings": int(t["recording"].nunique()),
        "methods": methods,
        "max_q_gain_error": float(gain.max()) if finite else None,
        "max_phase_error_deg": float(phase.max()) if finite else None,
        "limitation": (
            "Saved evidence, not a fresh measurement run. "
            "AIR_0010_00 near-centre method not measurable. "
            "V2-V5 are outside this check."
        ),
    }



def check_a4_synthetic():
    from scripts import validate_receiver_flaws as a4

    settings = a4.settings(False)
    n = settings["value_pairs"]
    seed = settings["seed"]

    checks = {
        "V1a": lambda: a4.v1a(n, seed),
        "V1b": a4.v1b,
        "V1c": lambda: a4.v1c(n, seed),
        "V1c2": lambda: a4.v1c2(n, seed),
        "V1d": lambda: a4.v1d(seed, n),
    }

    results = {}
    for name, check in checks.items():
        print(f"A4: {name}", flush=True)
        results[name] = check()

    broken = a4.broken_synthetic(settings)

    expected_broken = {
        "a_no_mirror": {"V1a"},
        "b_wrong_sign": {"V1a", "V1d_rule_6"},
        "d_filter_flipped": {"V1b"},
        "e_centre_not_zero": {"V1b", "V1c", "V1c2"},
        "f_no_filter": {"V1b"},
    }

    complete = set(broken) == set(expected_broken)
    caught = {}

    for name, expected in expected_broken.items():
        checks = broken.get(name, {})
        caught[name] = (
            set(checks) == expected
            and all(r["pass"] is False for r in checks.values())
        )

    statuses = [r["pass"] for r in results.values()]

    if any(v is False for v in statuses):
        status = "FAIL"
    elif not complete:
        status = "BLOCKED"
    elif not all(caught.values()):
        status = "FAIL"
    elif not all(v is True for v in statuses):
        status = "BLOCKED"
    else:
        status = "PASS"

    return {
        "status": status,
        "scope": "A4 synthetic V1 and five broken versions",
        "official": False,
        "settings": settings,
        "checks": results,
        "broken_versions": broken,
        "caught": caught,
    }



def check_a4_pipeline_evidence(work):
    import json
    import math
    from pathlib import Path
    from scripts import validate_receiver_flaws as a4

    root = Path(work)

    try:
        good = json.loads(
            (root / "a4_v1e_results.json").read_text(
                encoding="utf-8"
            )
        )
        broken = json.loads(
            (root / "a4_broken_c_results.json").read_text(
                encoding="utf-8"
            )
        )
    except FileNotFoundError as exc:
        return {"status": "BLOCKED", "reason": str(exc)}

    bad = broken["V1e"]
    settings = a4.settings(False)

    coverage = all(
        r["messages"] == 758
        and r["pairs"] == 28
        and r["same_messages_in_both_builds"] is True
        for r in (good, bad)
    )

    settings_ok = (
        good["settings"] == settings
        and broken["settings"] == settings
    )

    limits = {
        "worst_q_gain_error": a4.MAX_GAIN,
        "worst_phase_error_deg": a4.MAX_PHASE_DEG,
        "worst_rho_error_vs_its_limit": 1.0,
    }

    finite = all(
        math.isfinite(r[k]) and r[k] >= 0
        for r in (good, bad)
        for k in limits
    )

    good_ok = (
        good["pass"] is True
        and good["share_within_limits"] == 1.0
        and all(good[k] <= limit for k, limit in limits.items())
    )

    broken_ok = (
        broken["pass"] is True
        and broken["caught"] is True
        and bad["pass"] is False
        and bad["share_within_limits"] < 1.0
        and any(bad[k] > limit for k, limit in limits.items())
    )

    if not finite or not good_ok or not broken_ok:
        status = "FAIL"
    elif not coverage or not settings_ok:
        status = "BLOCKED"
    else:
        status = "PASS"

    return {
        "status": status,
        "scope": "A4 V1e and broken C saved evidence",
        "official": False,
        "coverage_ok": coverage,
        "settings_ok": settings_ok,
        "V1e": good,
        "broken_C": broken,
        "limitation": (
            "Saved local evidence, not a fresh pipeline run. "
            "Coverage is specific to the current 12 recordings."
        ),
    }



def check_a5_v1e_evidence(work):
    """Validate saved local A5 regression evidence."""
    path = Path(work) / "a5_v1e_results.json"

    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {
            "status": "BLOCKED",
            "reason": "Missing A5 V1e evidence",
        }
    except (ValueError, OSError) as exc:
        return {
            "status": "FAIL",
            "reason": str(exc),
        }

    scope = "Saved local regression; not integrated branch acceptance"

    if not isinstance(report, dict):
        return {"status": "FAIL", "reason": "Invalid evidence"}

    if report.get("pass") is False:
        return {"status": "FAIL", "scope": scope}

    provenance = (
        report.get("check") == "A5_V1e"
        and report.get("before_commit") == "ae49c6f"
        and report.get("after_commit") == "f17dbe6"
        and report.get("seed") == 2026
        and report.get("max_pairs") == 1
        and report.get("official") is False
    )

    results = report.get("results", {})

    if not isinstance(results, dict):
        return {"status": "FAIL", "reason": "Invalid results"}

    expected = {
        "per_gap": (570, 196, 164),
        "simulated": (26, 26, 26),
    }

    complete = (
        provenance
        and report.get("pass") is True
        and set(results) == set(expected)
    )

    failed = False

    for mode, (rows, inserted, changed) in expected.items():
        r = results.get(mode)

        if not isinstance(r, dict):
            complete = False
            continue

        required = {
            "pass": True,
            "iq_identical": 400,
            "labels": 400,
            "unknown_to_false": changed,
            "log_rows": rows,
            "inserted_messages": inserted,
            "added_log_columns": [
                "band_on_during_msg", "overlaps_band"
            ],
            "old_log_identical": True,
            "other_labels_identical": True,
        }

        for key, value in required.items():
            if key not in r:
                complete = False
            elif type(r[key]) is not type(value) or r[key] != value:
                failed = True

    status = (
        "FAIL" if failed else
        "PASS" if complete else
        "BLOCKED"
    )

    return {
        "status": status,
        "scope": scope,
        "official": False,
        "provenance_matches": provenance,
        "coverage_complete": complete and not failed,
        "before_commit": report.get("before_commit"),
        "after_commit": report.get("after_commit"),
        "results": results,
    }



def check_a6_evidence(work):
    """Validate saved local A6 evidence, not official acceptance."""
    root = Path(work)

    def result(status, reason):
        return {
            "status": status,
            "reason": reason,
            "official": False,
            "scope": "Saved local A6 regression and synthetic evidence",
        }

    files = [
        root / "a6_numeric_results.json",
        root / "a6_v1k_results.json",
    ]

    if not all(p.is_file() for p in files):
        return result("BLOCKED", "Missing A6 evidence files")

    try:
        numeric, regression = [
            json.loads(p.read_text(encoding="utf-8-sig"))
            for p in files
        ]

        if not all(isinstance(x, dict) for x in (numeric, regression)):
            return result("FAIL", "Invalid A6 evidence structure")

        if any(x.get("pass") is False for x in (numeric, regression)):
            return result("FAIL", "A6 evidence reports failure")

        rules = {
            "V1b_grid": ("value", 0.001, False),
            "V1g_noise": ("value_db", 0.03, False),
            "V1h_distribution_i": ("value", 0.005, False),
            "V1h_distribution_q": ("value", 0.005, False),
            "negative_plain_empty": ("value", 0.01, True),
            "negative_plain_tv": ("value", 0.005, True),
            "negative_no_fill": ("value_db", 0.03, True),
        }

        checks = numeric["checks"]

        for name, (field, limit, negative) in rules.items():
            entry = checks[name]
            value = entry[field]

            if (
                type(value) not in (int, float)
                or not np.isfinite(value)
                or value < 0
            ):
                return result("FAIL", f"Invalid metric: {name}")

            if field == "value" and name != "V1b_grid" and value > 1:
                return result("FAIL", f"Invalid fraction: {name}")

            passed = value > limit if negative else value <= limit

            if not passed or entry["pass"] is not True:
                return result("FAIL", f"A6 rule failed: {name}")

        for mode, rows in (("per_gap", 570), ("simulated", 26)):
            entry = regression["results"][mode]

            for key in (
                "pass",
                "same_file_names",
                "labels_identical",
                "logs_identical",
                "labels_byte_identical",
                "logs_byte_identical",
            ):
                if entry[key] is not True:
                    return result("FAIL", f"V1k {mode}: {key}")

            expected = {
                "iq_before": 400,
                "iq_after": 400,
                "iq_identical": 400,
                "label_rows": 400,
                "log_rows": rows,
            }

            for key, count in expected.items():
                if type(entry[key]) is not int or entry[key] != count:
                    return result("FAIL", f"V1k {mode}: {key}")

        provenance = (
            numeric.get("check") == "A6_numeric"
            and numeric.get("samples") == 4000000
            and numeric.get("fixture_seeds") == [1, 2, 3]
            and numeric.get("official") is False
            and numeric.get("pass") is True
            and regression.get("check") == "A6_V1k"
            and regression.get("before_commit") == "22fcccb"
            and regression.get("after_commit") == "8dc2f66"
            and regression.get("seed") == 2026
            and regression.get("adc_bits") == 0
            and regression.get("max_pairs") == 1
            and regression.get("official") is False
            and regression.get("pass") is True
        )

        if not provenance:
            return result("BLOCKED", "A6 provenance or coverage mismatch")

        return {
            **result("PASS", "Saved A6 evidence meets local rules"),
            "numeric_checks": checks,
            "v1k_results": regression["results"],
        }

    except KeyError as exc:
        return result("BLOCKED", f"Missing evidence field: {exc}")
    except (ValueError, OSError, TypeError, AttributeError) as exc:
        return result("FAIL", f"Invalid A6 evidence: {exc}")


def summarize_status(checks):
    """Return the overall status without hiding failures or blocked checks."""
    statuses = [result["status"] for result in checks.values()]
    if "FAIL" in statuses:
        return "FAIL"
    if not statuses or any(status != "PASS" for status in statuses):
        return "BLOCKED"
    return "PASS"


def write_phase_b_report(checks, out):
    """Report Phase B component checks separately from scientific acceptance."""
    overall = summarize_status(checks)
    report = {
        "scope": "Phase B component self-checks",
        "phase": "B",
        "checks": checks,
        "status": overall,
        "v1_gate": {
            "status": "FAIL" if overall == "FAIL" else "BLOCKED",
            "reason": "Component tests do not establish full V1 acceptance",
        },
    }

    for name, result in checks.items():
        print(f"{name}: {result['status']}")

    print("Overall:", overall)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Report:", out)
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[overall]


def main():
    parser = argparse.ArgumentParser(
        description="Phase A and Phase B self-check runner"
    )
    parser.add_argument("--phase", choices=["A", "B", "all"], default="A")
    parser.add_argument("--dataset")
    parser.add_argument("--catalog")
    parser.add_argument("--a0-work", default=None)
    parser.add_argument("--a4-work", default=None)
    parser.add_argument("--a5-work", default=None)
    parser.add_argument("--a6-work", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--a3-catalog", default=None)
    args = parser.parse_args()

    if args.phase == "B":
        return write_phase_b_report(
            run_unit_checks(phase="B"), args.out
        )

    if not args.dataset or not args.catalog:
        parser.error("--dataset and --catalog are required for Phase A")

    checks = run_unit_checks()

    try:
        checks["a4_synthetic"] = check_a4_synthetic()
    except Exception as exc:
        checks["a4_synthetic"] = {
            "status": "FAIL",
            "reason": str(exc),
            "error_type": type(exc).__name__,
        }

    if args.a4_work:
        try:
            checks["a4_pipeline"] = check_a4_pipeline_evidence(
                args.a4_work
            )
        except Exception as exc:
            checks["a4_pipeline"] = {
                "status": "FAIL",
                "reason": str(exc),
                "error_type": type(exc).__name__,
            }
    else:
        checks["a4_pipeline"] = {
            "status": "BLOCKED",
            "reason": "Missing --a4-work evidence directory",
        }


    if args.a0_work:
        try:
            checks["a0_known_truth"] = check_a0_known_truth(
                args.a0_work
            )
        except Exception as exc:
            checks["a0_known_truth"] = {
                "status": "FAIL",
                "reason": str(exc),
                "error_type": type(exc).__name__,
            }
    else:
        checks["a0_known_truth"] = {
            "status": "BLOCKED",
            "reason": "Missing --a0-work evidence directory",
        }


    if args.a5_work:
        try:
            checks["a5_v1e_local"] = check_a5_v1e_evidence(
                args.a5_work
            )
        except Exception as exc:
            checks["a5_v1e_local"] = {
                "status": "FAIL",
                "reason": str(exc),
                "error_type": type(exc).__name__,
            }
    else:
        checks["a5_v1e_local"] = {
            "status": "BLOCKED",
            "reason": "Missing --a5-work evidence directory",
        }

    if args.a6_work:
        checks["a6_local_evidence"] = check_a6_evidence(args.a6_work)
    else:
        checks["a6_local_evidence"] = {
            "status": "BLOCKED",
            "reason": "Missing --a6-work evidence directory",
        }

    checks["a1_known_truth"] = check_a1_known_truth()
    checks["a2_known_truth"] = check_a2_known_truth()
    checks["a3_known_truth"] = check_a3_known_truth()
    checks["a3_v1b"] = check_a3_v1b()
    checks["a3_v1e"] = check_a3_v1e()
    if args.a3_catalog:
        try:
            checks.update(check_a3_pipeline(args.a3_catalog))
        except Exception as exc:
            checks["a3_pipeline"] = {
                "status": "FAIL",
                "reason": str(exc),
                "error_type": type(exc).__name__,
            }
    else:
        checks["a3_pipeline"] = {
            "status": "BLOCKED",
            "reason": "A3 validation catalog not provided",
        }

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

    phase_a_status = summarize_status(checks)

    if args.phase == "all":
        checks.update(run_unit_checks(phase="B"))

    overall = summarize_status(checks)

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

    if args.phase == "all":
        report["scope"] = "Phase A checks and Phase B component self-checks"
        report["phase"] = "all"
        report["phase_a_status"] = phase_a_status
        report["phase_b_status"] = summarize_status({
            name: result for name, result in checks.items()
            if name.startswith("B")
        })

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

import numpy as np
import pytest

from scripts.run_v1_checks import (
    check_quantization,
    check_dataset_quantization,
)


FULL_SCALE = 2047 / 2048
STEP = 1 / 2048


def good_iq():
    return np.array(
        [0, STEP, -2 * STEP, 3j * STEP],
        dtype=np.complex64,
    )


def test_valid_grid():
    result = check_quantization(good_iq(), 12, FULL_SCALE)
    assert result["status"] == "PASS"
    assert result["off_grid_values"] == 0


def test_broken_grid():
    iq = good_iq()
    iq[0] = STEP / 4
    result = check_quantization(iq, 12, FULL_SCALE)
    assert result["status"] == "FAIL"
    assert result["off_grid_values"] == 1


def test_outside_adc_range():
    iq = good_iq()
    iq[0] = 2048 * STEP
    result = check_quantization(iq, 12, FULL_SCALE)
    assert result["status"] == "FAIL"
    assert result["outside_range_values"] == 1


def test_nonfinite_values():
    iq = good_iq()
    iq[0] = np.nan
    result = check_quantization(iq, 12, FULL_SCALE)
    assert result["status"] == "FAIL"
    assert result["nonfinite_values"] == 1


def test_empty_dataset(tmp_path):
    result = check_dataset_quantization(
        tmp_path, 12, FULL_SCALE
    )
    assert result["status"] == "BLOCKED"


def test_valid_dataset(tmp_path):
    np.save(tmp_path / "good.npy", good_iq())
    result = check_dataset_quantization(
        tmp_path, 12, FULL_SCALE
    )
    assert result["status"] == "PASS"
    assert result["files_checked"] == 1


def test_broken_dataset(tmp_path):
    np.save(tmp_path / "good.npy", good_iq())

    bad = good_iq()
    bad[0] = STEP / 4
    np.save(tmp_path / "broken.npy", bad)

    result = check_dataset_quantization(
        tmp_path, 12, FULL_SCALE
    )

    assert result["status"] == "FAIL"
    assert result["files_checked"] == 2
    assert result["files_failed"] == 1



@pytest.mark.parametrize(
    "component_status,broken,expected_status,expected_exit",
    [
        ("PASS", False, "PASS", 0),
        ("PASS", True, "FAIL", 1),
        ("BLOCKED", False, "BLOCKED", 2),
        ("FAIL", False, "FAIL", 1),
        ("BLOCKED", True, "FAIL", 1),
        ("MISSING_EVIDENCE", False, "BLOCKED", 2),
        ("MISSING_EVIDENCE", True, "FAIL", 1),
    ],
)
def test_runner_report_and_exit_codes(
    converter_build, real_converter, monkeypatch, mock_validation_checks,
    component_status, broken, expected_status, expected_exit
):
    import json
    import sys
    from scripts import run_v1_checks as runner

    dataset, catalog = converter_build
    report = dataset / "report.json"

    if broken:
        iq = real_converter.from_codes(
            np.array([0.25, 10]),
            np.array([5, -10]),
        )
        np.save(dataset / "iq" / "example_001.npy", iq)

    monkeypatch.setattr(
        runner, "run_unit_checks",
        lambda: {"A1_background": {
            "status": "PASS" if component_status == "MISSING_EVIDENCE"
            else component_status
        }}
    )

    evidence_args = [
        "--a0-work", str(dataset),
        "--a4-work", str(dataset),
        "--a5-work", str(dataset),
        "--a6-work", str(dataset),
        "--a3-catalog", str(catalog),
    ] if component_status != "MISSING_EVIDENCE" else []

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--dataset", str(dataset),
        "--catalog", str(catalog),
        "--out", str(report),
        *evidence_args,
    ])

    assert runner.main() == expected_exit
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == expected_status
    assert data["checks"]["build_adc_grid"]["status"] == (
        "FAIL" if broken else "PASS"
    )



from pathlib import Path

import pytest

from swarmrf.realism.converter import load_converter
from scripts.run_v1_checks import check_converter_grid


@pytest.fixture
def real_converter():
    root = Path(__file__).resolve().parents[1]
    return load_converter(
        str(root / "configs/realism/converter"),
        "AIR_0010_00",
    )


def test_converter_valid_grid(real_converter):
    iq = real_converter.from_codes(
        np.array([0, 10, -20]),
        np.array([5, -10, 20]),
    )
    result = check_converter_grid(iq, real_converter)
    assert result["status"] == "PASS"
    assert result["off_grid_samples"] == 0
    assert result["on_grid_fraction"] == 1.0


def test_converter_broken_grid(real_converter):
    iq = real_converter.from_codes(
        np.array([0.25, 10]),
        np.array([5, -10]),
    )
    result = check_converter_grid(iq, real_converter)
    assert result["status"] == "FAIL"
    assert result["off_grid_samples"] == 1


def test_converter_nonfinite(real_converter):
    iq = np.array([complex(float("nan"), 0)],
                  dtype=np.complex64)
    result = check_converter_grid(iq, real_converter)
    assert result["status"] == "FAIL"
    assert result["nonfinite_samples"] == 1


def test_converter_empty_input(real_converter):
    with pytest.raises(ValueError):
        check_converter_grid(
            np.array([], dtype=np.complex64),
            real_converter,
        )


def test_converter_recording_identity(real_converter):
    iq = real_converter.from_codes(
        np.array([10]),
        np.array([20]),
    )
    result = check_converter_grid(iq, real_converter)
    assert result["recording"] == "AIR_0010_00"


from scripts.run_v1_checks import check_build_quantization


@pytest.fixture
def converter_build(tmp_path, real_converter):
    import json
    import pandas as pd

    dataset = tmp_path / "dataset"
    iq_dir = dataset / "iq"
    iq_dir.mkdir(parents=True)

    converter_dir = (
        Path(__file__).resolve().parents[1]
        / "configs" / "realism" / "converter"
    )

    metadata = {
        "n_examples": 1,
        "config": {
            "adc_bits": 12,
            "background_mode": "one_real",
            "noise_type": "none",
            "adc_converter_dir": str(converter_dir),
        },
    }

    (dataset / "metadata.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )

    pd.DataFrame([{
        "id": "example_001",
        "rec_a": "recording_a",
    }]).to_csv(dataset / "labels.csv", index=False)

    catalog = tmp_path / "catalog.csv"
    pd.DataFrame([{
        "recording_id": "recording_a",
        "source_file": "AIR_0010_00.dat",
        "drone_model": "AIR",
    }]).to_csv(catalog, index=False)

    iq = real_converter.from_codes(
        np.array([0, 10, -20]),
        np.array([5, -10, 20]),
    )
    np.save(iq_dir / "example_001.npy", iq)

    return dataset, catalog


def test_build_converter_valid(converter_build):
    dataset, catalog = converter_build
    result = check_build_quantization(dataset, catalog)
    assert result["status"] == "PASS"
    assert result["files_checked"] == 1
    assert result["files_passed"] == 1


def test_build_converter_broken(converter_build, real_converter):
    dataset, catalog = converter_build
    iq = real_converter.from_codes(
        np.array([0.25, 10]),
        np.array([5, -10]),
    )
    np.save(dataset / "iq" / "example_001.npy", iq)
    result = check_build_quantization(dataset, catalog)
    assert result["status"] == "FAIL"
    assert result["files_failed"] == 1


def test_build_converter_missing_iq(converter_build):
    dataset, catalog = converter_build
    (dataset / "iq" / "example_001.npy").unlink()
    assert check_build_quantization(dataset, catalog)["status"] == "FAIL"


def test_build_converter_extra_iq(converter_build):
    dataset, catalog = converter_build
    np.save(dataset / "iq" / "extra.npy", np.zeros(3, complex))
    assert check_build_quantization(dataset, catalog)["status"] == "FAIL"


@pytest.mark.parametrize(
    "changes, expected_status",
    [
        ({"adc_bits": 0}, "BLOCKED"),
        ({"adc_bits": 8}, "FAIL"),
        ({"adc_bits": None}, "FAIL"),
        ({"adc_bits": False}, "FAIL"),
        ({"background_mode": "zero"}, "FAIL"),
        ({"noise_type": "awgn"}, "FAIL"),
        ({"adc_bits": 0, "background_mode": "zero"}, "FAIL"),
    ],
)
def test_build_converter_wrong_config(converter_build, changes, expected_status):
    import json

    dataset, catalog = converter_build
    path = dataset / "metadata.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata["config"].update(changes)
    path.write_text(json.dumps(metadata), encoding="utf-8")
    result = check_build_quantization(dataset, catalog)
    assert result["status"] == expected_status
    if expected_status == "BLOCKED":
        assert result["reason"] == "12-bit ADC rounding is disabled"


def test_build_converter_missing_metadata(converter_build):
    dataset, catalog = converter_build
    (dataset / "metadata.json").unlink()
    assert check_build_quantization(dataset, catalog)["status"] == "BLOCKED"


from scripts.run_v1_checks import run_unit_checks


def test_component_runner_statuses(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()

    (tests / "test_background.py").write_text(
        "def test_ok():\n    assert True\n",
        encoding="utf-8",
    )

    (tests / "test_loudness.py").write_text(
        "def test_bad():\n    assert False\n",
        encoding="utf-8",
    )

    (tests / "test_freq_shift.py").write_text(
        "import pytest\n"
        "def test_skip():\n"
        "    pytest.skip('unavailable')\n",
        encoding="utf-8",
    )

    results = run_unit_checks(root=tmp_path)

    assert results["A1_background"]["status"] == "PASS"
    assert results["A1_background"]["passed"] == 1

    assert results["A2_loudness"]["status"] == "FAIL"
    assert results["A2_loudness"]["failed"] == 1

    assert results["A3_frequency_shift"]["status"] == "BLOCKED"
    assert results["A3_frequency_shift"]["skipped"] == 1

    assert results["A5_order_band"]["status"] == "BLOCKED"
    assert "tests/test_a5_insertion.py" in (
        results["A5_order_band"]["missing_files"]
    )



@pytest.mark.parametrize("content", [
    "{invalid json",
    "[]",
    '{"config": null}',
])
def test_runner_malformed_metadata(
    converter_build, monkeypatch, content, mock_validation_checks
):
    import json
    import sys
    from scripts import run_v1_checks as runner

    dataset, catalog = converter_build
    report = dataset / "report.json"

    (dataset / "metadata.json").write_text(
        content, encoding="utf-8"
    )

    monkeypatch.setattr(
        runner, "run_unit_checks",
        lambda: {"A1_background": {"status": "PASS"}}
    )

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--dataset", str(dataset),
        "--catalog", str(catalog),
        "--out", str(report),
    ])

    assert runner.main() == 1
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["status"] == "FAIL"
    assert result["checks"]["build_adc_grid"]["status"] == "FAIL"


def test_runner_incomplete_build(tmp_path, monkeypatch, mock_validation_checks):
    import json
    import sys
    from scripts import run_v1_checks as runner

    report = tmp_path / "report.json"

    monkeypatch.setattr(
        runner, "run_unit_checks",
        lambda: {"A1_background": {"status": "PASS"}}
    )

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--dataset", str(tmp_path / "missing"),
        "--catalog", str(tmp_path / "catalog.csv"),
        "--out", str(report),
    ])

    assert runner.main() == 2
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["status"] == "BLOCKED"
    assert result["checks"]["build_adc_grid"]["status"] == "BLOCKED"


@pytest.mark.parametrize("case", [
    "duplicate_labels",
    "duplicate_recordings",
    "wrong_example_count",
    "unknown_recording",
    "corrupt_iq",
    "missing_converter_directory",
])
def test_build_invalid_inputs(converter_build, case):
    import json
    import pandas as pd

    dataset, catalog = converter_build
    labels_path = dataset / "labels.csv"
    metadata_path = dataset / "metadata.json"

    expected = "FAIL"

    if case == "duplicate_labels":
        labels = pd.read_csv(labels_path)
        pd.concat([labels, labels]).to_csv(
            labels_path, index=False
        )

    elif case == "duplicate_recordings":
        records = pd.read_csv(catalog)
        pd.concat([records, records]).to_csv(
            catalog, index=False
        )

    elif case == "wrong_example_count":
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )
        metadata["n_examples"] = 99
        metadata_path.write_text(
            json.dumps(metadata), encoding="utf-8"
        )

    elif case == "unknown_recording":
        labels = pd.read_csv(labels_path)
        labels["rec_a"] = "unknown_recording"
        labels.to_csv(labels_path, index=False)

    elif case == "corrupt_iq":
        (dataset / "iq" / "example_001.npy").write_bytes(
            b"invalid numpy file"
        )

    elif case == "missing_converter_directory":
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )
        metadata["config"]["adc_converter_dir"] = str(
            dataset / "missing_converter"
        )
        metadata_path.write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        expected = "BLOCKED"

    result = check_build_quantization(dataset, catalog)
    assert result["status"] == expected


def test_v1_gate_not_prematurely_passed(
    converter_build, monkeypatch, mock_validation_checks
):
    import json
    import sys
    from scripts import run_v1_checks as runner

    dataset, catalog = converter_build
    report = dataset / "report.json"

    monkeypatch.setattr(
        runner, "run_unit_checks",
        lambda: {"A1_background": {"status": "PASS"}}
    )

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--dataset", str(dataset),
        "--catalog", str(catalog),
        "--out", str(report),
        "--a0-work", str(dataset),
        "--a4-work", str(dataset),
        "--a5-work", str(dataset),
        "--a6-work", str(dataset),
        "--a3-catalog", str(catalog),
    ])

    assert runner.main() == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "PASS"
    assert data["v1_gate"]["status"] == "BLOCKED"



def test_build_converter_catalog_without_recording_id(converter_build):
    import pandas as pd
    from swarmrf.assembly import recording_ids
    from scripts.run_v1_checks import check_build_quantization

    dataset, catalog = converter_build

    records = pd.read_csv(catalog)
    records = records.drop(columns=["recording_id"])
    records.to_csv(catalog, index=False)

    labels_path = dataset / "labels.csv"
    labels = pd.read_csv(labels_path)
    labels["rec_a"] = recording_ids(records)[0]
    labels.to_csv(labels_path, index=False)

    result = check_build_quantization(dataset, catalog)
    assert result["status"] == "PASS", result


def test_build_converter_catalog_missing_drone_model(converter_build):
    import pandas as pd
    from scripts.run_v1_checks import check_build_quantization

    dataset, catalog = converter_build

    records = pd.read_csv(catalog)
    records = records.drop(columns=["recording_id", "drone_model"])
    records.to_csv(catalog, index=False)

    result = check_build_quantization(dataset, catalog)
    assert result["status"] == "FAIL", result
    assert result["reason"] == "Missing drone_model"


def test_a1_known_truth_passes():
    from scripts.run_v1_checks import check_a1_known_truth

    result = check_a1_known_truth()

    assert result["status"] == "PASS"
    assert result["overlap_correct"]
    assert all(
        abs(r["error_db"]) <= 0.5
        for r in result["measurements"].values()
    )


def test_a1_known_truth_rejects_wrong_power(monkeypatch):
    from scripts.run_v1_checks import check_a1_known_truth
    from swarmrf import assembly

    original = assembly.build_background

    def broken_background(*args, **kwargs):
        return original(*args, **kwargs) * 2

    monkeypatch.setattr(
        assembly, "build_background", broken_background
    )

    result = check_a1_known_truth()

    assert result["status"] == "FAIL"
    assert result["measurements"]["gap"]["status"] == "FAIL"


def test_a2_known_truth_passes():
    from scripts.run_v1_checks import check_a2_known_truth

    result = check_a2_known_truth()

    assert result["status"] == "PASS"
    assert result["total_cases"] == 360
    assert result["passed_cases"] == 360
    assert result["failed_cases"] == 0
    assert result["max_abs_error_db"] <= 0.5


def test_a2_known_truth_rejects_wrong_snr(monkeypatch):
    from scripts.run_v1_checks import check_a2_known_truth
    from swarmrf.realism import loudness

    original = loudness.scale_to_snr

    def broken_scale(*args, **kwargs):
        return original(*args, **kwargs) * 2

    monkeypatch.setattr(
        loudness, "scale_to_snr", broken_scale
    )

    result = check_a2_known_truth()

    assert result["status"] == "FAIL"
    assert result["failed_cases"] == 360
    assert result["passed_cases"] == 0
    assert result["max_abs_error_db"] > 0.5


def test_a3_known_truth_status_mapping(monkeypatch):
    from scripts.run_v1_checks import check_a3_known_truth
    from scripts import validate_freq_shift

    for passed in (True, False):
        evidence = {
            "pass": passed,
            "cases": 6048,
            "worst": {
                "error_hz": 0.01 if passed else 2.0
            },
            "length_dtype_and_off_ok": True,
        }

        monkeypatch.setattr(
            validate_freq_shift, "v1a", lambda: evidence
        )

        result = check_a3_known_truth()

        assert result["status"] == (
            "PASS" if passed else "FAIL"
        )
        assert result["total_cases"] == 6048
        assert result["worst"] == evidence["worst"]
        assert result["length_dtype_and_off_ok"] is True


def test_a3_v1b_status_mapping(monkeypatch):
    from scripts import validate_freq_shift as freq
    from scripts.run_v1_checks import check_a3_v1b

    result = freq.v1b
    monkeypatch.setattr(freq, "v1b", lambda: {
        "pass": True,
        "messages_per_snr": 500,
        "snr_db": [0, 10, 20, 30],
    })
    assert check_a3_v1b()["status"] == "PASS"

    monkeypatch.setattr(freq, "v1b", lambda: {
        "pass": False,
        "messages_per_snr": 500,
        "snr_db": [0, 10, 20, 30],
    })
    assert check_a3_v1b()["status"] == "FAIL"


def test_a3_v1e_status_mapping(monkeypatch):
    from scripts import validate_freq_shift as freq
    from scripts.run_v1_checks import check_a3_v1e

    result = {
        "pass": True,
        "draws": 20000,
        "ks_statistic": 0.004,
        "ks_p": 0.77,
        "min_max_ppm": [-19.99, 19.99],
        "std_ppm": 11.54,
        "correlation_between_the_two_senders": 0.002,
        "share_caught_if_the_range_were": {
            "15": 1.0, "25": 1.0
        },
    }
    monkeypatch.setattr(freq, "v1e", lambda: result)

    assert check_a3_v1e()["status"] == "PASS"

    result["pass"] = False
    assert check_a3_v1e()["status"] == "FAIL"


def test_a3_pipeline_status_mapping(monkeypatch):
    from scripts import validate_freq_shift as freq
    from scripts.run_v1_checks import check_a3_pipeline

    calls = []
    verdicts = {5.0: True, 10.0: True, 25.0: True}

    def fake_build(catalog, work, seed, traffic, ppm=20.0):
        calls.append((seed, traffic, ppm))
        return [{"ppm": ppm}]

    def fake_judge(rows, ppm=20.0):
        return {"pass": verdicts.get(ppm, True)}

    monkeypatch.setattr(freq, "build", fake_build)
    monkeypatch.setattr(freq, "judge", fake_judge)
    monkeypatch.setattr(
        freq, "judge_phase", lambda rows: {"pass": True}
    )

    r = check_a3_pipeline("mock_catalog.csv")
    assert r["a3_v1c"]["status"] == "PASS"
    assert r["a3_v1d"]["status"] == "PASS"
    assert r["a3_v1f"]["status"] == "PASS"
    assert len(calls) == 5

    verdicts[5.0] = None
    r = check_a3_pipeline("mock_catalog.csv")
    assert r["a3_v1f"]["status"] == "BLOCKED"

    verdicts[10.0] = False
    r = check_a3_pipeline("mock_catalog.csv")
    assert r["a3_v1f"]["status"] == "FAIL"


def test_a0_saved_evidence_statuses(monkeypatch, tmp_path):
    import pandas as pd
    from scripts import gate_a0
    from scripts.run_v1_checks import check_a0_known_truth

    band = [
        {"recording": f"band_{i}", "result": "PASS"}
        for i in range(12)
    ]
    floor = [
        {"recording": f"floor_{i}", "result": "PASS"}
        for i in range(6)
    ]
    flaws = [
        {"recording": f"rec_{i}", "result": "PASS"}
        for i in range(12)
    ]

    monkeypatch.setattr(
        gate_a0, "v1_find_band", lambda p: (band, None)
    )
    monkeypatch.setattr(
        gate_a0, "v1_floor", lambda p: floor
    )
    monkeypatch.setattr(
        gate_a0, "v1_v4_flaws", lambda p: (flaws, [])
    )

    rows = []
    for i in range(12):
        for method in ("bursts", "bursts, wide", "noise"):
            if i == 0 and method == "bursts":
                continue
            rows.append({
                "recording": f"rec_{i}",
                "method": method,
                "measured_q_gain": 1.031,
                "predicted_q_gain": 1.03,
                "measured_iq_phase_deg": 2.01,
                "predicted_iq_phase_deg": 2.0,
                "result": "PASS",
            })

    folder = tmp_path / "flaws_check"
    folder.mkdir()
    path = folder / "flaws_check_known_truth.csv"
    table = pd.DataFrame(rows)
    table.to_csv(path, index=False)

    assert check_a0_known_truth(tmp_path)["status"] == "PASS"

    band[0]["result"] = "FAIL"
    assert check_a0_known_truth(tmp_path)["status"] == "FAIL"
    band[0]["result"] = "PASS"

    table.loc[0, "measured_q_gain"] = 1.1
    table.to_csv(path, index=False)
    assert check_a0_known_truth(tmp_path)["status"] == "FAIL"

    table.loc[0, "measured_q_gain"] = 1.031
    table.to_csv(path, index=False)

    original = band[0]["recording"]
    band[0]["recording"] = band[1]["recording"]
    assert check_a0_known_truth(tmp_path)["status"] == "BLOCKED"
    band[0]["recording"] = original

    path.unlink()
    assert check_a0_known_truth(tmp_path)["status"] == "BLOCKED"


def test_a4_synthetic_status_mapping(monkeypatch):
    from scripts import validate_receiver_flaws as a4
    from scripts.run_v1_checks import check_a4_synthetic

    for name in ("v1a", "v1b", "v1c", "v1c2", "v1d"):
        monkeypatch.setattr(
            a4, name, lambda *a, **kw: {"pass": True}
        )

    broken = {
        "a_no_mirror": {"V1a": {"pass": False}},
        "b_wrong_sign": {
            "V1a": {"pass": False},
            "V1d_rule_6": {"pass": False},
        },
        "d_filter_flipped": {"V1b": {"pass": False}},
        "e_centre_not_zero": {
            "V1b": {"pass": False},
            "V1c": {"pass": False},
            "V1c2": {"pass": False},
        },
        "f_no_filter": {"V1b": {"pass": False}},
    }

    monkeypatch.setattr(
        a4, "broken_synthetic", lambda s: broken
    )

    assert check_a4_synthetic()["status"] == "PASS"

    broken["a_no_mirror"]["V1a"]["pass"] = True
    assert check_a4_synthetic()["status"] == "FAIL"
    broken["a_no_mirror"]["V1a"]["pass"] = False

    monkeypatch.setattr(
        a4, "v1a", lambda *a: {"pass": False}
    )
    assert check_a4_synthetic()["status"] == "FAIL"


def test_a4_pipeline_evidence_statuses(tmp_path):
    import json
    from scripts import validate_receiver_flaws as a4
    from scripts.run_v1_checks import check_a4_pipeline_evidence

    good = {
        "pass": True,
        "messages": 758,
        "pairs": 28,
        "same_messages_in_both_builds": True,
        "share_within_limits": 1.0,
        "worst_q_gain_error": 0.00001,
        "worst_phase_error_deg": 0.001,
        "worst_rho_error_vs_its_limit": 0.01,
        "settings": a4.settings(False),
    }

    bad = {
        **good,
        "pass": False,
        "share_within_limits": 0.0,
        "worst_q_gain_error": 0.03,
    }

    broken = {
        "pass": True,
        "caught": True,
        "V1e": bad,
        "settings": a4.settings(False),
    }

    gp = tmp_path / "a4_v1e_results.json"
    bp = tmp_path / "a4_broken_c_results.json"

    def save():
        gp.write_text(json.dumps(good), encoding="utf-8")
        bp.write_text(json.dumps(broken), encoding="utf-8")

    save()
    assert check_a4_pipeline_evidence(tmp_path)["status"] == "PASS"

    good["messages"] = 757
    save()
    assert check_a4_pipeline_evidence(tmp_path)["status"] == "BLOCKED"

    good["messages"] = 758
    good["worst_q_gain_error"] = 0.1
    save()
    assert check_a4_pipeline_evidence(tmp_path)["status"] == "FAIL"

    good["worst_q_gain_error"] = 0.00001
    broken["caught"] = False
    save()
    assert check_a4_pipeline_evidence(tmp_path)["status"] == "FAIL"

    bp.unlink()
    assert check_a4_pipeline_evidence(tmp_path)["status"] == "BLOCKED"


def test_a5_v1e_evidence_statuses(tmp_path):
    import json
    import copy
    from scripts.run_v1_checks import check_a5_v1e_evidence

    def mode_result(rows, inserted, changed):
        return {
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

    report = {
        "check": "A5_V1e",
        "pass": True,
        "official": False,
        "before_commit": "ae49c6f",
        "after_commit": "f17dbe6",
        "seed": 2026,
        "max_pairs": 1,
        "results": {
            "per_gap": mode_result(570, 196, 164),
            "simulated": mode_result(26, 26, 26),
        },
    }

    path = tmp_path / "a5_v1e_results.json"

    def check(data):
        path.write_text(json.dumps(data), encoding="utf-8")
        return check_a5_v1e_evidence(tmp_path)["status"]

    assert check_a5_v1e_evidence(tmp_path)["status"] == "BLOCKED"

    assert check(report) == "PASS"

    bad = copy.deepcopy(report)
    bad["results"]["per_gap"]["iq_identical"] = 399
    assert check(bad) == "FAIL"

    bad = copy.deepcopy(report)
    bad["results"]["simulated"]["old_log_identical"] = False
    assert check(bad) == "FAIL"

    bad = copy.deepcopy(report)
    bad["results"]["per_gap"]["other_labels_identical"] = False
    assert check(bad) == "FAIL"

    bad = copy.deepcopy(report)
    del bad["results"]["simulated"]
    assert check(bad) == "BLOCKED"

    bad = copy.deepcopy(report)
    bad["after_commit"] = "wrong_commit"
    assert check(bad) == "BLOCKED"

    bad = copy.deepcopy(report)
    del bad["results"]["per_gap"]["iq_identical"]
    assert check(bad) == "BLOCKED"

    path.write_text("invalid json", encoding="utf-8")
    assert check_a5_v1e_evidence(tmp_path)["status"] == "FAIL"


@pytest.mark.parametrize("offset, expected", [
    (0.0005, "PASS"),
    (0.005, "FAIL"),
])
@pytest.mark.parametrize("channel", ["i", "q"])
def test_converter_strict_grid_tolerance(
    real_converter, offset, expected, channel
):
    ci = np.array([10.0, -20.0])
    cq = np.array([5.0, -10.0])

    if channel == "i":
        ci[0] += offset
    else:
        cq[0] += offset

    iq = real_converter.from_codes(ci, cq)
    result = check_converter_grid(iq, real_converter)

    assert result["status"] == expected
    assert result["off_grid_samples"] == (
        0 if expected == "PASS" else 1
    )


@pytest.fixture
def mock_validation_checks(monkeypatch):
    from scripts import run_v1_checks as runner

    for name in (
        "check_a4_synthetic",
        "check_a1_known_truth",
        "check_a2_known_truth",
        "check_a3_known_truth",
        "check_a3_v1b",
        "check_a3_v1e",
    ):
        monkeypatch.setattr(
            runner, name, lambda: {"status": "PASS"}
        )

    for name in (
        "check_a0_known_truth",
        "check_a4_pipeline_evidence",
        "check_a5_v1e_evidence",
        "check_a6_evidence",
    ):
        monkeypatch.setattr(
            runner, name, lambda work: {"status": "PASS"}
        )

    monkeypatch.setattr(
        runner, "check_a3_pipeline",
        lambda catalog: {
            key: {"status": "PASS"}
            for key in ("a3_v1c", "a3_v1d", "a3_v1f")
        },
    )
@pytest.mark.parametrize("case,expected", [
    ("valid", "PASS"),
    ("missing_file", "BLOCKED"),
    ("invalid_json", "FAIL"),
    ("wrong_grid", "FAIL"),
    ("wrong_noise", "FAIL"),
    ("negative_not_caught", "FAIL"),
    ("wrong_iq_count", "FAIL"),
    ("changed_labels", "FAIL"),
    ("missing_metric", "BLOCKED"),
    ("wrong_commit", "BLOCKED"),
    ("wrong_sample_count", "BLOCKED"),
    ("nonfinite_metric", "FAIL"),
])
def test_a6_evidence_statuses(tmp_path, case, expected):
    import json
    from scripts.run_v1_checks import check_a6_evidence

    numeric = {
        "check": "A6_numeric",
        "official": False,
        "samples": 4000000,
        "fixture_seeds": [1, 2, 3],
        "pass": True,
        "checks": {
            "V1b_grid": {"value": 0.000008, "pass": True},
            "V1g_noise": {"value_db": 0.0087, "pass": True},
            "V1h_distribution_i": {"value": 0.002, "pass": True},
            "V1h_distribution_q": {"value": 0.002, "pass": True},
            "negative_plain_empty": {"value": 0.06, "pass": True},
            "negative_plain_tv": {"value": 0.06, "pass": True},
            "negative_no_fill": {"value_db": 0.2, "pass": True},
        },
    }

    regression = {
        "check": "A6_V1k",
        "official": False,
        "pass": True,
        "before_commit": "22fcccb",
        "after_commit": "8dc2f66",
        "seed": 2026,
        "adc_bits": 0,
        "max_pairs": 1,
        "results": {},
    }

    for mode, rows in (("per_gap", 570), ("simulated", 26)):
        regression["results"][mode] = {
            "pass": True,
            "iq_before": 400,
            "iq_after": 400,
            "iq_identical": 400,
            "same_file_names": True,
            "labels_identical": True,
            "logs_identical": True,
            "labels_byte_identical": True,
            "logs_byte_identical": True,
            "label_rows": 400,
            "log_rows": rows,
        }

    if case == "wrong_grid":
        numeric["checks"]["V1b_grid"]["value"] = 0.005
    elif case == "wrong_noise":
        numeric["checks"]["V1g_noise"]["value_db"] = 0.04
    elif case == "negative_not_caught":
        numeric["checks"]["negative_no_fill"]["value_db"] = 0.01
    elif case == "wrong_iq_count":
        regression["results"]["per_gap"]["iq_identical"] = 399
    elif case == "changed_labels":
        regression["results"]["simulated"]["labels_identical"] = False
    elif case == "missing_metric":
        del numeric["checks"]["V1b_grid"]["value"]
    elif case == "wrong_commit":
        regression["after_commit"] = "unknown"
    elif case == "wrong_sample_count":
        numeric["samples"] = 100
    elif case == "nonfinite_metric":
        numeric["checks"]["V1g_noise"]["value_db"] = float("nan")

    numeric_path = tmp_path / "a6_numeric_results.json"
    regression_path = tmp_path / "a6_v1k_results.json"

    if case != "missing_file":
        numeric_path.write_text(
            "{invalid json" if case == "invalid_json"
            else json.dumps(numeric),
            encoding="utf-8",
        )

    regression_path.write_text(
        json.dumps(regression), encoding="utf-8"
    )

    result = check_a6_evidence(tmp_path)
    assert result["status"] == expected
    assert result["official"] is False


# Phase B self-check runner regression tests

import pytest


@pytest.mark.parametrize(
    "statuses, expected",
    [
        (["PASS", "PASS"], "PASS"),
        (["PASS", "BLOCKED"], "BLOCKED"),
        (["FAIL", "BLOCKED"], "FAIL"),
        (["PASS", "FAIL"], "FAIL"),
        ([], "BLOCKED"),
    ],
)
def test_phase_b_summary_status(statuses, expected):
    from scripts.run_v1_checks import summarize_status

    checks = {
        str(i): {"status": status}
        for i, status in enumerate(statuses)
    }

    assert summarize_status(checks) == expected


@pytest.mark.parametrize(
    "status, expected_exit, expected_gate",
    [
        ("PASS", 0, "BLOCKED"),
        ("FAIL", 1, "FAIL"),
        ("BLOCKED", 2, "BLOCKED"),
    ],
)
def test_phase_b_cli_report(
    tmp_path, monkeypatch, status, expected_exit, expected_gate
):
    import json
    import sys
    from scripts import run_v1_checks as runner

    out = tmp_path / "reports" / "phase_b.json"
    calls = []

    def fake_checks(root=None, phase="A"):
        calls.append(phase)
        return {"B3_fading": {"status": status}}

    monkeypatch.setattr(runner, "run_unit_checks", fake_checks)
    monkeypatch.setattr(
        sys, "argv",
        ["runner", "--phase", "B", "--out", str(out)]
    )

    assert runner.main() == expected_exit
    assert calls == ["B"]

    report = json.loads(out.read_text(encoding="utf-8"))

    assert report["phase"] == "B"
    assert report["status"] == status
    assert report["checks"]["B3_fading"]["status"] == status
    assert report["v1_gate"]["status"] == expected_gate


@pytest.mark.parametrize("phase", ["A", "all"])
def test_phase_a_inputs_remain_required(
    tmp_path, monkeypatch, phase
):
    import sys
    from scripts import run_v1_checks as runner

    monkeypatch.setattr(
        sys, "argv",
        ["runner", "--phase", phase,
         "--out", str(tmp_path / "report.json")]
    )

    with pytest.raises(SystemExit) as exc:
        runner.main()

    assert exc.value.code == 2


@pytest.mark.parametrize(
    "a_status, b_status, expected, expected_exit",
    [
        ("PASS", "PASS", "PASS", 0),
        ("PASS", "BLOCKED", "BLOCKED", 2),
        ("PASS", "FAIL", "FAIL", 1),
        ("BLOCKED", "PASS", "BLOCKED", 2),
        ("BLOCKED", "BLOCKED", "BLOCKED", 2),
        ("BLOCKED", "FAIL", "FAIL", 1),
        ("FAIL", "PASS", "FAIL", 1),
        ("FAIL", "BLOCKED", "FAIL", 1),
        ("FAIL", "FAIL", "FAIL", 1),
    ],
)
def test_combined_phase_report(
    converter_build, monkeypatch, mock_validation_checks,
    a_status, b_status, expected, expected_exit
):
    import json
    import sys
    from scripts import run_v1_checks as runner

    dataset, catalog = converter_build
    out = dataset / "combined_report.json"
    calls = []

    def fake_checks(root=None, phase="A"):
        calls.append(phase)
        if phase == "A":
            return {"A1_background": {"status": a_status}}
        return {"B3_fading": {"status": b_status}}

    monkeypatch.setattr(runner, "run_unit_checks", fake_checks)

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--phase", "all",
        "--dataset", str(dataset),
        "--catalog", str(catalog),
        "--a0-work", str(dataset),
        "--a4-work", str(dataset),
        "--a5-work", str(dataset),
        "--a6-work", str(dataset),
        "--a3-catalog", str(catalog),
        "--out", str(out),
    ])

    assert runner.main() == expected_exit
    assert calls == ["A", "B"]

    report = json.loads(out.read_text(encoding="utf-8"))

    assert report["phase"] == "all"
    assert report["phase_a_status"] == a_status
    assert report["phase_b_status"] == b_status
    assert report["status"] == expected
    assert report["checks"]["A1_background"]["status"] == a_status
    assert report["checks"]["B3_fading"]["status"] == b_status
    assert report["checks"]["build_adc_grid"]["status"] == "PASS"
    assert report["v1_gate"]["status"] == (
        "FAIL" if expected == "FAIL" else "BLOCKED"
    )

@pytest.mark.parametrize("failure", ["subprocess", "xml"])
def test_component_runner_execution_errors(tmp_path, monkeypatch, failure):
    import subprocess
    from pathlib import Path

    tests = tmp_path / "tests"
    tests.mkdir()

    for name in ("test_background.py", "test_loudness.py"):
        (tests / name).write_text(
            "def test_ok():\n    assert True\n",
            encoding="utf-8",
        )

    def fake_run(cmd, **kwargs):
        report = Path(cmd[cmd.index("--junitxml") + 1])

        if "tests/test_background.py" in cmd:
            if failure == "subprocess":
                raise OSError("Simulated execution failure")
            report.write_text("<invalid", encoding="utf-8")
        else:
            report.write_text(
                '<testsuite tests="1" failures="0" errors="0" skipped="0"/>',
                encoding="utf-8",
            )

        return subprocess.CompletedProcess(
            cmd, 0, stdout="", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    results = run_unit_checks(root=tmp_path)

    assert results["A1_background"]["status"] == "BLOCKED"
    assert results["A2_loudness"]["status"] == "PASS"
    assert results["A2_loudness"]["passed"] == 1

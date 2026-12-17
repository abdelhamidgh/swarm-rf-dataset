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
    ],
)
def test_runner_report_and_exit_codes(
    converter_build, real_converter, monkeypatch,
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
        lambda: {"A1_background": {"status": component_status}}
    )

    monkeypatch.setattr(sys, "argv", [
        "run_v1_checks.py",
        "--dataset", str(dataset),
        "--catalog", str(catalog),
        "--out", str(report),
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


def test_build_converter_wrong_config(converter_build):
    import json

    dataset, catalog = converter_build
    path = dataset / "metadata.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata["config"]["adc_bits"] = 0
    path.write_text(json.dumps(metadata), encoding="utf-8")
    assert check_build_quantization(dataset, catalog)["status"] == "FAIL"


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
    converter_build, monkeypatch, content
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


def test_runner_incomplete_build(tmp_path, monkeypatch):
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
    converter_build, monkeypatch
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
    ])

    assert runner.main() == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["status"] == "PASS"
    assert data["v1_gate"]["status"] == "BLOCKED"


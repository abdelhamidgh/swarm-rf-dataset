from collections import Counter

from scripts.prepare_b6 import recording_specs


def test_recording_count(tmp_path):
    assert len(list(recording_specs(tmp_path))) == 36


def test_unique_recording_ids(tmp_path):
    specs = list(recording_specs(tmp_path))
    assert len({s[2] for s in specs}) == 36


def test_condition_distribution(tmp_path):
    specs = list(recording_specs(tmp_path))
    assert Counter(s[1] for s in specs) == {
        "blue": 12,
        "wifi": 12,
        "both": 12,
    }


def test_drone_distribution(tmp_path):
    specs = list(recording_specs(tmp_path))
    assert Counter(s[0] for s in specs) == {
        "AIR": 6,
        "DIS": 6,
        "INS": 6,
        "MA1": 6,
        "MAV": 6,
        "MIN": 6,
    }


def test_condition_codes(tmp_path):
    codes = {
        "blue": "0110",
        "wifi": "1010",
        "both": "1110",
    }
    for _, condition, name, _ in recording_specs(tmp_path):
        assert name.split("_")[1] == codes[condition]


def test_source_folder_mapping(tmp_path):
    folders = {
        "AIR": "AIR_FY",
        "DIS": "DIS_FY",
        "INS": "INS_FY",
        "MA1": "MP1_FY",
        "MAV": "MP2_FY",
        "MIN": "MIN_FY",
    }
    for drone, condition, name, source in recording_specs(tmp_path):
        assert source == (
            tmp_path / "B6_raw" / condition.upper()
            / folders[drone] / f"{name}.dat"
        )


def test_selected_run_numbers(tmp_path):
    for drone, _, name, _ in recording_specs(tmp_path):
        expected = {"02", "03"} if drone == "INS" else {"00", "01"}
        assert name.split("_")[-1] in expected


import csv
import pytest

from scripts.prepare_b6 import load_clean_rows, GROUPS
from swarmrf.io import CATALOG_FIELDS


def make_clean_catalog(root, missing_npz=False,
                       wrong_condition=False, missing_row=False):
    folder = root / "conditioned_a1"
    folder.mkdir()
    rows = []

    for drone, _, runs in GROUPS:
        for run in runs:
            name = f"{drone}_0010_{run:02d}"
            target = folder / f"{name}_conditioned.npz"
            target.touch()

            rows.append({
                "drone_model": drone,
                "condition": "clean",
                "source_file": str(root / f"{name}.dat"),
                "conditioned_npz_path": str(target),
                "fs_hz": 60000000,
                "fc_hz": 2437500000,
                "duration_s": 2.0,
                "activity_fraction": 0.2,
            })

    if missing_npz:
        from pathlib import Path
        Path(rows[0]["conditioned_npz_path"]).unlink()

    if wrong_condition:
        rows[0]["condition"] = "blue"

    if missing_row:
        rows.pop()

    with (folder / "corpus_catalog.csv").open(
        "w", encoding="utf-8", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=CATALOG_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    return rows


def test_valid_clean_catalog(tmp_path):
    make_clean_catalog(tmp_path)
    assert len(load_clean_rows(tmp_path)) == 12


def test_missing_clean_npz(tmp_path):
    make_clean_catalog(tmp_path, missing_npz=True)
    with pytest.raises(FileNotFoundError):
        load_clean_rows(tmp_path)


def test_wrong_clean_condition(tmp_path):
    make_clean_catalog(tmp_path, wrong_condition=True)
    with pytest.raises(ValueError, match="Invalid CLEAN condition"):
        load_clean_rows(tmp_path)


def test_missing_clean_recording(tmp_path):
    make_clean_catalog(tmp_path, missing_row=True)
    with pytest.raises(ValueError, match="Unexpected CLEAN recording set"):
        load_clean_rows(tmp_path)

import pandas as pd
import pytest

from swarmrf.scenario.background import select_background


@pytest.fixture
def catalog():
    return pd.DataFrame({
        "condition": ["clean", "blue", "wifi", "both"] * 2,
        "drone_model": ["AIR"] * 4 + ["DIS"] * 4,
        "conditioned_npz_path": [
            f"recording_{i}.npz" for i in range(8)
        ],
    })


def test_background_off_preserves_catalog(catalog):
    assert select_background(catalog, "") is catalog


@pytest.mark.parametrize("condition", ["clean", "blue", "wifi", "both"])
def test_select_background_known_truth(catalog, condition):
    original = catalog.copy(deep=True)
    selected = select_background(catalog, condition)

    assert len(selected) == 2
    assert selected["condition"].tolist() == [condition, condition]
    assert selected["drone_model"].tolist() == ["AIR", "DIS"]

    expected = original.loc[original["condition"] == condition]
    pd.testing.assert_frame_equal(selected, expected)
    pd.testing.assert_frame_equal(catalog, original)


def test_invalid_condition(catalog):
    with pytest.raises(ValueError, match="Unsupported background condition"):
        select_background(catalog, "invalid")


def test_missing_condition_column(catalog):
    with pytest.raises(ValueError, match="missing the 'condition' column"):
        select_background(catalog.drop(columns="condition"), "blue")


def test_no_matching_recordings(catalog):
    clean = catalog.loc[catalog["condition"] == "clean"]
    with pytest.raises(ValueError, match="No recordings"):
        select_background(clean, "wifi")


def test_empty_catalog(catalog):
    with pytest.raises(ValueError, match="No recordings"):
        select_background(catalog.iloc[:0], "blue")


def test_selected_catalog_is_independent(catalog):
    original = catalog.copy(deep=True)
    selected = select_background(catalog, "blue")
    selected.loc[:, "drone_model"] = "changed"
    pd.testing.assert_frame_equal(catalog, original)

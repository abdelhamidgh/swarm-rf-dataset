"""Tests of scripts/check_whole_dataset_v3.py (Member 1): v2's rules unchanged plus one, the build's config
read back exactly, and the check that the examples checked are the examples built."""
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "src"))
import check_whole_dataset_v2 as v2                                      # noqa: E402
import check_whole_dataset_v3 as v3                                      # noqa: E402
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402


def _rows():
    return [{"id": f"P_ex{i:05d}", "source_pair": "P", "start_sample": i * 300000, "end_sample": (i + 1) * 300000,
             "interdrone_present": i == 1, "num_packets": int(i == 1),
             "interdrone_msg_types": "POSITION" if i == 1 else "none", "interdrone_links": "1->2" if i == 1 else "none",
             "msg_snr_db": 17.25 if i == 1 else "none", "distance_m": 212.5 if i == 1 else "none",
             "shadow_db": -0.75 if i == 1 else "none", "fade_db": 0.125 if i == 1 else "none",
             "rec_a": "A#1", "rec_b": "B#1", "split": "train"} for i in range(3)]


def test_rules_are_v2s_unchanged_plus_one():
    assert v3.RULES[:-1] == v2.RULES
    assert v3.RULES[-1] is v3.SAME_AS_BUILD
    assert gates.rules_fingerprint(v3.RULES) != gates.rules_fingerprint(v2.RULES)
    assert v3.SEED == v2.SEED


def test_the_builds_config_comes_back_exactly():
    d = Config(traffic_mode="simulated", seed=20261229, max_pairs_per_recording=1).to_dict()
    cfg = v3.build_config(d)
    assert cfg.to_dict() == d
    # as metadata.json stores it: lists instead of tuples
    d_json = {k: list(v) if isinstance(v, tuple) else v for k, v in d.items()}
    assert v3.build_config(d_json).seed == 20261229


def test_same_rows_passes_for_the_rows_as_written_to_labels_csv(tmp_path):
    rows = _rows()
    p = tmp_path / "labels.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    assert v3.same_rows(rows, pd.read_csv(p)) is None


@pytest.mark.parametrize("col,value", [("msg_snr_db", 17.5), ("interdrone_present", False), ("split", "test")])
def test_same_rows_catches_a_difference(tmp_path, col, value):
    rows = _rows()
    p = tmp_path / "labels.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    rows[1][col] = value
    why = v3.same_rows(rows, pd.read_csv(p))
    assert why is not None and col in why


def test_same_rows_catches_a_missing_example(tmp_path):
    rows = _rows()
    p = tmp_path / "labels.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    assert "examples" in v3.same_rows(rows[:2], pd.read_csv(p))


def test_a_differing_pair_stops_before_its_features_are_collected(tmp_path):
    rows = _rows()
    p = tmp_path / "labels.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    seen = []
    wrap = v3.SameAsBuild(lambda pid, parts: seen.append(pid), pd.read_csv(p))
    wrap("P", {"rows": rows})
    assert seen == ["P"] and wrap.all_pairs_seen() == []
    rows[0]["num_packets"] = 5
    with pytest.raises(SystemExit):
        wrap("P", {"rows": rows})
    with pytest.raises(SystemExit):
        wrap("Q", {"rows": rows})
    assert seen == ["P"]


def test_needs_a_build_folder():
    with pytest.raises(SystemExit):
        v3.main(["--dry-run"])

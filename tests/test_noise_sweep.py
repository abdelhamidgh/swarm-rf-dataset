"""Tests for scripts/noise_sweep.py (Level 1 noise sweep, Member 4 Task B)."""
import json
import os
import re
import shutil
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import noise_sweep as ns                                    # noqa: E402
from swarmrf.cli import main as cli_main                    # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    """One clean demo dataset shared by every test in this file."""
    out = tmp_path_factory.mktemp("sweep") / "demo"
    cli_main(["demo", "--outdir", str(out)])
    return str(out)


def _report_row(dataset, split):
    text = open(os.path.join(dataset, "validation_report.md"), encoding="utf-8").read()
    m = re.search(rf"\| {split} \| \d+ \| \d+ \| ([\d.]+)% \| ([\d.]+|n/a) \|", text)
    return float(m.group(1)) / 100, (None if m.group(2) == "n/a" else float(m.group(2)))


def test_clean_row_matches_the_validation_report(demo):
    """No added noise must reproduce the pipeline's own baseline numbers exactly."""
    rows, info = ns.run_sweep(demo, [0.0], 1, progress=False)
    clean = rows[0]
    assert clean["noise_type"] == "none" and clean["snr_db"] is None
    bal, auc = _report_row(demo, info["scored_split"])
    assert clean["balanced_accuracy"] == pytest.approx(bal, abs=0.0005)
    if auc is not None:
        assert clean["roc_auc"] == pytest.approx(auc, abs=0.0005)


def test_same_arguments_give_the_same_numbers(demo):
    a, _ = ns.run_sweep(demo, [0.0, -20.0], 2, progress=False)
    b, _ = ns.run_sweep(demo, [0.0, -20.0], 2, progress=False)
    assert a == b


def test_noise_streams_are_independent_and_repeatable():
    first = lambda *k: ns.noise_rng(*k).standard_normal(4).tolist()
    assert first(7, -10.0, 0) == first(7, -10.0, 0)                 # repeatable
    assert first(7, -10.0, 0) != first(7, -10.0, 1)                 # another seed
    assert first(7, -10.0, 0) != first(7, -10.5, 0)                 # another SNR
    assert first(7, -10.0, 0) != first(8, -10.0, 0)                 # another base seed


def test_noise_is_really_added(demo):
    """At -60 dB the noise is a million times the message: results must change."""
    rows, _ = ns.run_sweep(demo, [-60.0], 1, progress=False)
    clean, noisy = rows
    assert (clean["balanced_accuracy"], clean["roc_auc"]) != (noisy["balanced_accuracy"], noisy["roc_auc"])


def test_outputs_have_what_task_c_needs(demo, tmp_path):
    rows, info = ns.run_sweep(demo, [10.0, 0.0], 3, progress=False)
    csv_path, json_path = ns.write_outputs(rows, info, str(tmp_path))
    df = pd.read_csv(csv_path)
    assert len(df) == 1 + 2 * 3
    for col in ("noise_type", "snr_db", "snr_inband_db", "seed", "scored_split",
                "balanced_accuracy", "roc_auc", "n_test", "pos_test"):
        assert col in df.columns
    summary = json.load(open(json_path, encoding="utf-8"))
    pts = summary["points"]
    assert [p["snr_db"] for p in pts] == [None, 10.0, 0.0]
    assert all(p["n_seeds"] == 3 for p in pts[1:])
    assert summary["run"]["condition"].startswith("matched")
    assert "total added noise power" in summary["run"]["snr_definition"]


def test_inband_offset_uses_the_dataset_settings():
    off = ns.inband_offset_db({"sps": 20, "rrc_beta": 0.35}, 60e6)
    assert off == pytest.approx(10 * np.log10(60e6 / (3e6 * 1.35)))   # about 11.7 dB


def test_a_noisy_dataset_is_refused(demo, tmp_path):
    """The sweep adds its own noise; starting from a noisy build would double it."""
    copy = tmp_path / "noisy"
    shutil.copytree(demo, copy, ignore=shutil.ignore_patterns("iq", "sweep_*"))
    (copy / "iq").mkdir()                       # refused before any example is read
    meta = json.load(open(copy / "metadata.json"))
    meta["config"]["noise_type"] = "awgn"
    json.dump(meta, open(copy / "metadata.json", "w"))
    with pytest.raises(SystemExit, match="WITH noise"):
        ns.run_sweep(str(copy), [0.0], 1, progress=False)


def test_heldout_scores_val_and_test_together(demo):
    rows, info = ns.run_sweep(demo, [0.0], 1, progress=False, score_on="heldout")
    labels = pd.read_csv(os.path.join(demo, "labels.csv"))
    labels = labels[~labels["interdrone_partial"]]
    assert info["scored_split"] == "val+test"
    assert rows[0]["n_test"] == int(labels["split"].isin(["val", "test"]).sum())


def test_only_awgn_until_the_fitted_model_exists():
    assert ns.make_noise_model("awgn") is None
    with pytest.raises(SystemExit, match="not available yet"):
        ns.make_noise_model("fitted")
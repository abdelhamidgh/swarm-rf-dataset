"""Tests for scripts/plot_noise_sweep.py (Level 1 noise sweep figure and report, Member 4 Task C)."""
import json
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import plot_noise_sweep as pns                              # noqa: E402

RUN = {"script_version": "1.0", "git_commit": "abc1234", "dataset": "/data/clean",
       "snr_definition": "message power / total noise", "inband_offset_db": 11.7,
       "fs_hz": 60e6, "msg_power": 1.0, "n_examples_used": 790, "n_recordings": 4,
       "n_source_pairs": 2, "scored_split": "test", "seeds_per_point": 2,
       "condition": "matched (train and test at the same SNR)",
       "dataset_config": {"background": "zero", "traffic_mode": "per_gap", "example_ms": 5.0}}


def _write(folder, noise, curve, clean=(0.70, 0.78), auc=True, **run):
    """A sweep folder like noise_sweep.py writes. curve = {snr: [bal_acc per seed]}."""
    os.makedirs(folder, exist_ok=True)
    rows = [dict(noise_type="none", snr_db=None, snr_inband_db=None, seed=None, scored_split="test",
                 n_train=394, n_test=396, pos_test=204, balanced_accuracy=clean[0],
                 roc_auc=clean[1] if auc else None, accuracy=0.7, always_no=0.48)]
    for snr, accs in curve.items():
        for k, a in enumerate(accs):
            rows.append(dict(noise_type=noise, snr_db=float(snr), snr_inband_db=snr + 11.7, seed=k,
                             scored_split="test", n_train=394, n_test=396, pos_test=204,
                             balanced_accuracy=a, roc_auc=(a + 0.05) if auc else None,
                             accuracy=a, always_no=0.48))
    pd.DataFrame(rows).to_csv(os.path.join(folder, "sweep_results.csv"), index=False)
    with open(os.path.join(folder, "sweep_summary.json"), "w") as f:
        json.dump({"run": {**RUN, "noise_type": noise, **run}, "points": []}, f)
    return folder


SMOOTH = {10: [0.70, 0.70], 0: [0.62, 0.64], -10: [0.56, 0.58], -20: [0.49, 0.53]}
BUMPY = {10: [0.72, 0.72], 0: [0.58, 0.58], -5: [0.62, 0.62], -10: [0.55, 0.57], -20: [0.50, 0.52]}


def test_table_numbers_equal_the_csv(tmp_path):
    s = pns.load_sweep(_write(tmp_path / "awgn", "awgn", SMOOTH))
    p = s["points"].set_index("snr_db")
    assert p.loc[0.0, "bal_mean"] == pytest.approx(0.63)
    assert (p.loc[0.0, "bal_min"], p.loc[0.0, "bal_max"]) == (0.62, 0.64)
    assert p.loc[-20.0, "auc_max"] == pytest.approx(0.58)
    assert list(s["points"]["snr_db"]) == [10, 0, -10, -20]          # high SNR first
    assert "| 0 | +11.7 | 2 | 63.0% (62.0%–64.0%) |" in pns.table_md([s])


def test_halfway_point_is_interpolated_from_high_snr(tmp_path):
    k = pns.key_numbers(pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH)))
    assert k["halfway_level"] == pytest.approx(0.60)                  # (0.70 + 0.50) / 2
    # 0.70 at +10, 0.63 at 0 dB, 0.57 at -10: 0.60 lies halfway between 0 and -10 dB
    assert k["halfway_snr_db"] == pytest.approx(-5.0)
    assert k["halfway_bracket"] == (0.0, -10.0)
    assert k["chance_snr_db"] == -20.0                                # band 0.49..0.53 holds 0.5
    assert k["rises_again"] == []


def test_a_curve_that_rises_again_is_flagged(tmp_path):
    k = pns.key_numbers(pns.load_sweep(_write(tmp_path / "a", "awgn", BUMPY)))
    assert k["rises_again"] == [-5.0]
    assert k["peak_noisy"] == (10.0, 0.72)                            # above the 0.70 clean level


def test_outputs_for_one_and_two_noise_types(tmp_path):
    a = _write(tmp_path / "awgn", "awgn", SMOOTH)
    b = _write(tmp_path / "fitted", "fitted", BUMPY)
    for args, out in (([a], tmp_path / "one"), ([a, b], tmp_path / "two")):
        pns.main([str(x) for x in args] + ["--out", str(out)])
        for name in ("noise_sweep.png", "noise_sweep.pdf", "sweep_table.md", "sweep_report.md"):
            assert (out / name).stat().st_size > 0
    report = (tmp_path / "two" / "sweep_report.md").read_text(encoding="utf-8")
    assert "White noise (AWGN)" in report and "Fitted background model" in report
    assert "DRAFT" in report and "not monotonic" in report and "## Limits" in report


def test_missing_auc_is_handled(tmp_path):
    s = pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH, auc=False))
    assert s["clean_auc"] is None
    pns.main([str(s["folder"]), "--out", str(tmp_path / "out")])
    assert "n/a" in (tmp_path / "out" / "sweep_table.md").read_text(encoding="utf-8")


def test_sweeps_from_different_datasets_are_refused(tmp_path):
    a = pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH))
    b = pns.load_sweep(_write(tmp_path / "b", "fitted", SMOOTH, dataset="/data/other"))
    with pytest.raises(SystemExit, match="dataset"):
        pns.check_comparable([a, b])
    c = pns.load_sweep(_write(tmp_path / "c", "fitted", SMOOTH, clean=(0.66, 0.75)))
    with pytest.raises(SystemExit, match="clean rows differ"):
        pns.check_comparable([a, c])


def test_same_noise_type_twice_is_refused(tmp_path):
    a = pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH))
    b = pns.load_sweep(_write(tmp_path / "b", "awgn", BUMPY))
    with pytest.raises(SystemExit, match="same noise type"):
        pns.check_comparable([a, b])


def test_a_folder_without_sweep_files_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="missing"):
        pns.load_sweep(str(tmp_path))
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
    run.setdefault("labels_sha1", "same-labels")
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


# ---- shortcut control ----------------------------------------------------------

CTRL = {"is_control": True, "dataset_msg_power": 1e-6, "dataset": "/data/control"}


def test_control_near_chance_means_no_shortcut(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [0.50, 0.52] for s in SMOOTH},
                                 clean=(0.51, 0.5), **CTRL))
    pns.check_control(main, ctrl)
    c = pns.control_numbers(main, ctrl)
    assert not c["shortcut"] and c["max_control"] == pytest.approx(0.51)
    assert c["per_snr"][0]["effect"] == pytest.approx(0.70 - 0.51)


def test_control_above_chance_is_a_shortcut(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [0.60, 0.62] for s in SMOOTH},
                                 clean=(0.66, 0.7), **CTRL))
    c = pns.control_numbers(main, ctrl)
    assert c["verdict"] == "shortcut" and c["level"] == pytest.approx(0.61)
    out = tmp_path / "out"
    pns.main([str(main["folder"]), "--control", str(ctrl["folder"]), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert "**Shortcut.**" in report and "message effect" in report


def test_a_sweep_that_is_not_a_control_is_refused(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    other = pns.load_sweep(_write(tmp_path / "o", "awgn", SMOOTH))
    with pytest.raises(SystemExit, match="not a control"):
        pns.check_control(main, other)


def test_control_with_other_labels_or_points_is_refused(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    bad = pns.load_sweep(_write(tmp_path / "b", "awgn", SMOOTH, **{**CTRL, "labels_sha1": "other"}))
    with pytest.raises(SystemExit, match="different labels"):
        pns.check_control(main, bad)
    short = pns.load_sweep(_write(tmp_path / "s", "awgn", {10: [0.5, 0.5]}, **CTRL))
    with pytest.raises(SystemExit, match="missing SNR points"):
        pns.check_control(main, short)
    louder = pns.load_sweep(_write(tmp_path / "l", "awgn", SMOOTH, **{**CTRL, "ref_power": 1e-6}))
    with pytest.raises(SystemExit, match="ref_power"):
        pns.check_control(main, louder)


def test_report_without_control_warns_to_run_it(tmp_path):
    a = _write(tmp_path / "a", "awgn", BUMPY)
    pns.main([str(a), "--out", str(tmp_path / "out")])
    report = (tmp_path / "out" / "sweep_report.md").read_text(encoding="utf-8")
    assert "Shortcut control not run yet" in report


def test_no_noise_control_row_is_ignored_with_exact_zero_gaps(tmp_path):
    """Level 0: a 1e-6 message is visible against exact zeros, so the no-noise row of
    the control (here 70%) must not decide the verdict (reviewer finding, PR B+C)."""
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [0.50, 0.51] for s in SMOOTH},
                                 clean=(0.70, 0.78), **CTRL))
    c = pns.control_numbers(main, ctrl)
    assert not c["clean_valid"] and c["verdict"] == "near_chance"
    assert c["max_control"] == pytest.approx(0.505)
    assert "not a valid control" in pns.control_table_md(main, ctrl, c)


def test_no_noise_control_row_counts_with_a_recorded_background(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    cfg = {**RUN["dataset_config"], "background": "recorded"}
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [0.50, 0.51] for s in SMOOTH},
                                 clean=(0.70, 0.78), **{**CTRL, "dataset_config": cfg}))
    c = pns.control_numbers(main, ctrl)
    assert c["clean_valid"] and c["max_control"] == pytest.approx(0.70)


@pytest.mark.parametrize("level,verdict", [(0.51, "near_chance"), (0.535, "small_residual"),
                                           (0.58, "shortcut")])
def test_three_verdicts(tmp_path, level, verdict):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", SMOOTH))
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [level, level] for s in SMOOTH}, **CTRL))
    assert pns.control_numbers(main, ctrl)["verdict"] == verdict


def test_a_flat_control_means_the_dip_is_not_the_shortcut(tmp_path):
    main = pns.load_sweep(_write(tmp_path / "m", "awgn", BUMPY))
    ctrl = pns.load_sweep(_write(tmp_path / "c", "awgn", {s: [0.54, 0.54] for s in BUMPY}, **CTRL))
    keys = [pns.key_numbers(main)]
    c = pns.control_numbers(main, ctrl)
    assert pns.dip_explained_by_shortcut(keys, c) is False
    moving = pns.load_sweep(_write(tmp_path / "v", "awgn",
                                   {10: [0.5, 0.5], 0: [0.50, 0.50], -5: [0.56, 0.56],
                                    -10: [0.5, 0.5], -20: [0.5, 0.5]}, **CTRL))
    assert pns.dip_explained_by_shortcut(keys, pns.control_numbers(main, moving)) is True


def test_the_report_names_folders_without_their_path(tmp_path):
    """No path from anyone's computer may end up in the shared report."""
    a = _write(tmp_path / "runs" / "sweep_awgn", "awgn", SMOOTH)
    b = _write(tmp_path / "runs" / "sweep_fitted", "fitted", BUMPY)
    pns.main([str(a), str(b), "--out", str(tmp_path / "out")])
    report = (tmp_path / "out" / "sweep_report.md").read_text(encoding="utf-8")
    assert "from `sweep_awgn`, `sweep_fitted`." in report
    assert str(tmp_path) not in report


def test_sweeps_with_different_labels_are_refused(tmp_path):
    """The dataset is stored by folder name only, so the labels' fingerprint must also match."""
    a = pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH))
    b = pns.load_sweep(_write(tmp_path / "b", "fitted", SMOOTH, labels_sha1="other-labels"))
    with pytest.raises(SystemExit, match="labels_sha1"):
        pns.check_comparable([a, b])

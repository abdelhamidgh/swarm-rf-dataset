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
    key = pns.key_numbers(main)
    c = pns.control_numbers(main, ctrl)
    assert pns.dip_explained_by_shortcut(key, c) is False
    moving = pns.load_sweep(_write(tmp_path / "v", "awgn",
                                   {10: [0.5, 0.5], 0: [0.50, 0.50], -5: [0.56, 0.56],
                                    -10: [0.5, 0.5], -20: [0.5, 0.5]}, **CTRL))
    assert pns.dip_explained_by_shortcut(key, pns.control_numbers(main, moving)) is True


# ---- one control per noise type (fitted background, step 2) -----------------------

FIT = {"noise_model_path": "noise_model", "noise_models_used": {"rec1": 400, "rec2": 390},
       "inband_offset_db": None}         # in-band SNR is not defined for a non-flat background


def _two_mains_two_controls(tmp_path, fitted_level=0.58):
    a = _write(tmp_path / "ma", "awgn", SMOOTH)
    f = _write(tmp_path / "mf", "fitted", BUMPY, **FIT)
    ca = _write(tmp_path / "ca", "awgn", {s: [0.50, 0.51] for s in SMOOTH}, **CTRL)
    cf = _write(tmp_path / "cf", "fitted", {s: [fitted_level] * 2 for s in BUMPY}, **CTRL, **FIT)
    return a, f, ca, cf


def test_each_control_is_matched_to_its_own_noise_type(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    out = tmp_path / "out"
    # controls given in the "wrong" order: matching is by noise type, not by position
    pns.main([str(a), str(f), "--control", str(cf), str(ca), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert "**Shortcut control, White noise (AWGN)**" in report
    assert "**Shortcut control, Fitted background model**" in report
    # white-noise control is at chance, fitted control at 58% -> one of each verdict
    assert "**No meaningful shortcut.**" in report and "**Shortcut.**" in report
    assert "Shortcut control not run yet" not in report


def test_a_main_sweep_without_its_control_still_gets_the_warning(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    out = tmp_path / "out"
    pns.main([str(a), str(f), "--control", str(ca), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert report.count("**Shortcut control, ") == 1
    assert "Shortcut control not run yet" in report        # for the fitted sweep


def test_a_control_without_its_main_sweep_or_twice_is_refused(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    with pytest.raises(SystemExit, match="no main sweep"):
        pns.main([str(a), "--control", str(cf), "--out", str(tmp_path / "o1")])
    ca2 = _write(tmp_path / "ca2", "awgn", {s: [0.50, 0.51] for s in SMOOTH}, **CTRL)
    with pytest.raises(SystemExit, match="two controls"):
        pns.main([str(a), "--control", str(ca), str(ca2), "--out", str(tmp_path / "o2")])


def test_each_control_is_checked_against_its_own_main_sweep(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    bad = _write(tmp_path / "cfb", "fitted", {10: [0.5, 0.5]}, **CTRL, **FIT)   # misses BUMPY points
    with pytest.raises(SystemExit, match="missing SNR points"):
        pns.main([str(a), str(f), "--control", str(ca), str(bad), "--out", str(tmp_path / "o")])


def test_limits_describe_the_fitted_model_when_it_was_swept(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    out = tmp_path / "out"
    pns.main([str(a), str(f), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert "copies the background of **the DroneDetect recordings**" in report
    assert "cut out of those recordings before fitting" in report
    assert "rec1, rec2" in report and "its sweep is the next step" not in report
    out2 = tmp_path / "out2"
    pns.main([str(a), "--out", str(out2)])
    assert "its sweep is the next step" in (out2 / "sweep_report.md").read_text(encoding="utf-8")


def test_in_band_snr_is_only_claimed_for_white_noise(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    out = tmp_path / "out"
    pns.main([str(f), str(a), "--out", str(out)])           # fitted first: offset still found
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert "11.7 dB higher for white noise" in report and "not reported" in report
    fitted_part = report.split("**Fitted background model**")[1].split("**White noise")[0]
    assert "in-band" not in fitted_part


# ---- review fixes (PR-20) ----------------------------------------------------------

def test_a_rise_is_measured_from_the_dip(tmp_path):
    # dip at 0 dB (seeds up to 57%); -5 dB at 56.5% stays inside that band, -10 dB at 59% climbs out
    curve = {10: [0.72, 0.72], 0: [0.55, 0.57], -5: [0.565, 0.565], -10: [0.58, 0.60], -20: [0.50, 0.50]}
    k = pns.key_numbers(pns.load_sweep(_write(tmp_path / "a", "fitted", curve)))
    assert k["rises_again"] == [-10.0]
    assert k["dip"] == (0.0, pytest.approx(0.56))


def test_a_wiggle_inside_the_seed_band_is_not_a_rise(tmp_path):
    curve = {10: [0.72, 0.72], 0: [0.54, 0.58], -10: [0.55, 0.57], -20: [0.50, 0.50]}
    assert pns.key_numbers(pns.load_sweep(_write(tmp_path / "a", "awgn", curve)))["rises_again"] == []


def test_detection_cut_off_needs_every_lower_point(tmp_path):
    # message effect: +19 at +10, +1 at 0, +6 at -10, +0.5 at -20 -> "gone" only from -20 dB
    main = _write(tmp_path / "m", "awgn",
                  {10: [0.72, 0.72], 0: [0.55, 0.55], -10: [0.60, 0.60], -20: [0.51, 0.51]})
    ctrl = _write(tmp_path / "c", "awgn",
                  {10: [0.53, 0.53], 0: [0.54, 0.54], -10: [0.54, 0.54], -20: [0.505, 0.505]}, **CTRL)
    out = tmp_path / "out"
    pns.main([str(main), "--control", str(ctrl), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    assert "2 points or less at -20 dB and every lower point" in report
    assert "at 0 dB and every lower point" not in report


def test_every_table_ends_with_a_blank_line(tmp_path):
    a, f, ca, cf = _two_mains_two_controls(tmp_path)
    out = tmp_path / "out"
    pns.main([str(a), str(f), "--control", str(ca), str(cf), "--out", str(out)])
    lines = (out / "sweep_report.md").read_text(encoding="utf-8").splitlines()
    for before, after in zip(lines, lines[1:]):
        # on GitHub a text line right after a table row is swallowed into the table
        assert not (before.startswith("|") and after and not after.startswith("|")), (before, after)
        # and every table heading starts its own paragraph
        if after.startswith("**Shortcut control") or after.startswith("**White noise"):
            assert before == "", (before, after)


def test_the_two_noise_types_are_compared_with_numbers(tmp_path):
    a = _write(tmp_path / "a", "awgn", SMOOTH)
    f = _write(tmp_path / "f", "fitted",
               {10: [0.70, 0.70], 0: [0.58, 0.58], -10: [0.52, 0.52], -20: [0.50, 0.50]}, **FIT)
    out = tmp_path / "out"
    pns.main([str(a), str(f), "--out", str(out)])
    report = (out / "sweep_report.md").read_text(encoding="utf-8")
    # strong signal (+10 dB): same; weak (0, -10, -20 dB): -5, -5, -1 points
    assert "from +10 dB up the two give the same accuracy (within 0.0 points)" in report
    assert "it is harder: on average 3.7 points lower from 0 dB down" in report
    assert "Compare the lines: if" not in report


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


def test_an_old_summary_without_labels_sha1_can_still_be_compared(tmp_path):
    """Summaries from script 1.0 have no labels_sha1 and store the full dataset path:
    compare what both have; the clean-row check still catches a different dataset."""
    a = pns.load_sweep(_write(tmp_path / "a", "awgn", SMOOTH, labels_sha1=None, dataset="/runs/clean"))
    b = pns.load_sweep(_write(tmp_path / "b", "fitted", SMOOTH, dataset="clean"))
    pns.check_comparable([a, b])                                      # no error
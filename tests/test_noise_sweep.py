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


def test_unknown_noise_type_is_refused(demo):
    labels = pd.read_csv(os.path.join(demo, "labels.csv"))
    with pytest.raises(SystemExit, match="unknown noise type"):
        ns.make_noise_models("pink", labels, 2e6)


# ---- shortcut control (reviewer request on PR B+C) ----------------------------

@pytest.fixture(scope="module")
def demo_control(tmp_path_factory):
    """The same demo dataset rebuilt with invisible messages (msg_power 1e-6)."""
    d = tmp_path_factory.mktemp("control")
    cfg = d / "control.yaml"
    cfg.write_text("msg_power: 1.0e-6\n")
    out = d / "demo"
    cli_main(["--config", str(cfg), "demo", "--outdir", str(out)])
    return str(out)


def test_control_has_the_same_labels(demo, demo_control):
    _, main = ns.run_sweep(demo, [0.0], 1, progress=False)
    _, ctrl = ns.run_sweep(demo_control, [0.0], 1, progress=False, ref_power=1.0)
    assert main["labels_sha1"] == ctrl["labels_sha1"]
    assert ctrl["is_control"] and not main["is_control"]
    assert (ctrl["dataset_msg_power"], ctrl["ref_power"]) == (1e-6, 1.0)


def test_ref_power_sets_the_noise_level():
    """Same SNR and ref_power -> the same noise, whatever the dataset's msg_power."""
    from swarmrf.noise import add_noise
    x = np.zeros(1000, np.complex64)
    a = add_noise(x, -10.0, ns.noise_rng(7, -10.0, 0), ref_power=1.0)
    b = add_noise(x, -10.0, ns.noise_rng(7, -10.0, 0), ref_power=1.0)
    assert np.array_equal(a, b)
    assert np.mean(np.abs(a) ** 2) == pytest.approx(10.0, rel=0.15)


def test_without_ref_power_a_control_gets_tiny_noise(demo_control):
    """The trap the --ref-power option exists for: noise scaled to 1e-6 messages."""
    _, info = ns.run_sweep(demo_control, [0.0], 1, progress=False)
    assert info["ref_power"] == 1e-6 and not info["is_control"]



# ---- fitted noise (PR #18 models) ----------------------------------------------

@pytest.fixture(scope="module")
def fitted(demo, tmp_path_factory):
    """Per-recording models fitted on the demo corpus the demo dataset was built from."""
    import fit_noise_model
    catalog = os.path.join(ROOT, "demo_corpus", "corpus_catalog.csv")
    out = tmp_path_factory.mktemp("models") / "noise_model"
    fit_noise_model.main(["--catalog", catalog, "--out", str(out), "--nfft", "128"])
    return catalog, str(out)


def _labels(demo):
    return pd.read_csv(os.path.join(demo, "labels.csv"))


def test_fitted_needs_a_model_path_and_a_catalog_for_a_folder(demo, fitted):
    catalog, folder = fitted
    with pytest.raises(SystemExit, match="noise-model-path"):
        ns.make_noise_models("fitted", _labels(demo), 2e6)
    with pytest.raises(SystemExit, match="--catalog"):
        ns.make_noise_models("fitted", _labels(demo), 2e6, folder)


def test_each_example_uses_only_its_own_pairs_models(demo, fitted):
    """Same rule as the pipeline: a pair's examples use its two recordings' models."""
    from swarmrf.assembly import recording_ids
    from swarmrf.noise_model import recording_model_names
    catalog, folder = fitted
    labels = _labels(demo)
    models, names = ns.make_noise_models("fitted", labels, 2e6, folder, catalog)
    cat = pd.read_csv(catalog)
    name_of = dict(zip(recording_ids(cat), recording_model_names(cat)))
    for ex_id, ra, rb in zip(labels["id"], labels["rec_a"], labels["rec_b"]):
        assert names[ex_id] == [name_of[ra], name_of[rb]]
        assert len(models[ex_id]) == 2 and all(m is not None for m in models[ex_id])


def test_one_model_file_is_used_for_every_example(demo, fitted):
    _, folder = fitted
    models, names = ns.make_noise_models("fitted", _labels(demo), 2e6,
                                         os.path.join(folder, "pooled.json"))
    assert {tuple(v) for v in names.values()} == {("pooled",)}
    assert all(len(m) == 1 for m in models.values())


def test_a_catalog_without_the_datasets_recordings_is_refused(demo, fitted, tmp_path):
    catalog, folder = fitted
    cat = pd.read_csv(catalog).iloc[:1]
    other = tmp_path / "other.csv"
    cat.to_csv(other, index=False)
    with pytest.raises(SystemExit, match="not in other.csv"):
        ns.make_noise_models("fitted", _labels(demo), 2e6, folder, str(other))


def test_fitted_sweep_uses_both_models_and_repeats(demo, fitted):
    catalog, folder = fitted
    kw = dict(noise_type="fitted", progress=False, noise_model_path=folder, catalog_path=catalog)
    a, info = ns.run_sweep(demo, [0.0, -20.0], 2, **kw)
    b, _ = ns.run_sweep(demo, [0.0, -20.0], 2, **kw)
    assert a == b                                                     # reproducible
    assert info["noise_type"] == "fitted" and info["noise_model_path"] == "noise_model"
    assert info["inband_offset_db"] is None and a[1]["snr_inband_db"] is None   # not flat noise
    used = info["noise_models_used"]
    assert sum(used.values()) == info["n_examples_used"]
    # each example draws one of its pair's TWO models, so every recording's model is used
    _, names = ns.make_noise_models("fitted", _labels(demo), 2e6, folder, catalog)
    assert set(used) == {n for pair in names.values() for n in pair}


def _lopsided_models(demo, fitted_folder, out, q_gain=0.5):
    """Models with an obvious fingerprint: Q at `q_gain` times I, flat spectrum, no wobble.
    Written as one file, and as a folder with the same file names as the real fit."""
    from swarmrf.noise_model import FittedNoise
    fs = json.load(open(os.path.join(demo, "metadata.json")))["fs_hz"]
    model = FittedNoise(np.ones(16), q_gain=q_gain, fs_hz=fs)
    single = os.path.join(out, "lopsided.json")
    model.save(single)
    folder = os.path.join(out, "per_recording")
    os.makedirs(folder)
    for f in os.listdir(fitted_folder):
        if f.endswith(".json"):
            model.save(os.path.join(folder, f))
    return single, folder


@pytest.mark.parametrize("which", ["one file", "folder"])
def test_the_sweep_really_adds_the_models_noise(demo, fitted, tmp_path, monkeypatch, which):
    """Catch a sweep that ignores the model: with Q at half of I, the noise the sweep
    adds must have std(Q)/std(I) = 0.5. White noise (what an ignored model gives) has 1.0."""
    catalog, fitted_folder = fitted
    single, folder = _lopsided_models(demo, fitted_folder, str(tmp_path))
    ratios = []
    real_add_noise = ns.add_noise

    def spy(x, snr_db, rng, ref_power=1.0, model=None):
        xn = real_add_noise(x, snr_db, rng, ref_power=ref_power, model=model)
        n = (xn - x).astype(np.complex128)                     # exactly the added noise
        ratios.append(n.imag.std() / n.real.std())
        return xn

    monkeypatch.setattr(ns, "add_noise", spy)
    path, cat = (single, None) if which == "one file" else (folder, catalog)
    ns.run_sweep(demo, [0.0], 1, progress=False, noise_type="fitted",
                 noise_model_path=path, catalog_path=cat)
    assert ratios and np.allclose(ratios, 0.5, atol=0.06)      # every example got the model
    ratios.clear()
    ns.run_sweep(demo, [0.0], 1, progress=False)               # white noise: the test can tell
    assert np.allclose(ratios, 1.0, atol=0.06)
    # demo examples are short, so each ratio scatters by a few percent; 0.5 vs 1.0 is far apart


def test_the_summary_keeps_only_the_dataset_folder_name(demo, tmp_path):
    """No path from anyone's computer may end up in a shared file."""
    rows, info = ns.run_sweep(demo, [10.0], 1, progress=False)
    _, json_path = ns.write_outputs(rows, info, str(tmp_path))
    text = open(json_path, encoding="utf-8").read()
    assert json.load(open(json_path, encoding="utf-8"))["run"]["dataset"] == os.path.basename(demo)
    assert os.path.dirname(os.path.abspath(demo)) not in text

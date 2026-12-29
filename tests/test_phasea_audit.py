import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_clean_dataset import audit_advanced
from swarmrf.config import Config


@pytest.fixture
def replay_case(tmp_path, monkeypatch):
    outdir = tmp_path / "dataset"
    iq_dir = outdir / "iq"
    iq_dir.mkdir(parents=True)

    labels = pd.DataFrame({
        "id": ["example_1"],
        "source_pair": ["A__B"],
    })

    logs = pd.DataFrame({
        "source_pair": ["A__B"],
        "gap_background_power": [0.005],
    })

    iq = np.array([1+2j, 3+4j], dtype=np.complex64)

    labels.to_csv(outdir / "labels.csv", index=False)
    logs.to_csv(outdir / "insertion_log.csv", index=False)
    np.save(iq_dir / "example_1.npy", iq)

    metadata = {
        "n_examples": 1,
        "n_source_pairs": 1,
        "fs_hz": 60000000,
    }

    def fake_run_batch(catalog, cfg, iq_dir, max_pairs=0):
        assert max_pairs == 1
        np.save(Path(iq_dir) / "example_1.npy", iq)
        return labels.copy(), logs.copy(), 60000000

    monkeypatch.setattr(
        "swarmrf.assembly.run_batch", fake_run_batch
    )

    return outdir, metadata


def run_audit(case):
    outdir, metadata = case
    return audit_advanced(
        "unused_catalog.csv", outdir, metadata, Config()
    )


def test_valid_replay_passes(replay_case):
    result = run_audit(replay_case)
    assert result["status"] == "PASS"
    assert result["examples"] == 1
    outdir, _ = replay_case
    report = json.loads(
        (outdir / "clean_checks.json").read_text()
    )
    assert report["status"] == "PASS"


def test_corrupted_log_fails(replay_case):
    outdir, _ = replay_case
    p = outdir / "insertion_log.csv"
    logs = pd.read_csv(p)
    logs.loc[0, "gap_background_power"] = 1.005
    logs.to_csv(p, index=False)

    with pytest.raises(AssertionError):
        run_audit(replay_case)


def test_corrupted_labels_fail(replay_case):
    outdir, _ = replay_case
    p = outdir / "labels.csv"
    labels = pd.read_csv(p)
    labels.loc[0, "source_pair"] = "wrong_pair"
    labels.to_csv(p, index=False)

    with pytest.raises(AssertionError):
        run_audit(replay_case)


def test_corrupted_iq_fails(replay_case):
    outdir, _ = replay_case
    p = outdir / "iq" / "example_1.npy"
    iq = np.load(p)
    iq[0] += 1
    np.save(p, iq)

    with pytest.raises(AssertionError, match="saved IQ mismatch"):
        run_audit(replay_case)


def test_missing_iq_fails(replay_case):
    outdir, _ = replay_case
    (outdir / "iq" / "example_1.npy").unlink()

    with pytest.raises(AssertionError, match="IQ file set mismatch"):
        run_audit(replay_case)


def test_extra_iq_fails(replay_case):
    outdir, _ = replay_case
    np.save(
        outdir / "iq" / "unexpected.npy",
        np.zeros(2, dtype=np.complex64)
    )

    with pytest.raises(AssertionError, match="IQ file set mismatch"):
        run_audit(replay_case)

def test_failed_rerun_removes_old_pass(replay_case):
    outdir, _ = replay_case

    assert run_audit(replay_case)["status"] == "PASS"

    report = outdir / "clean_checks.json"
    assert report.exists()

    p = outdir / "iq" / "example_1.npy"
    iq = np.load(p)
    iq[0] += 1
    np.save(p, iq)

    with pytest.raises(AssertionError, match="saved IQ mismatch"):
        run_audit(replay_case)

    assert not report.exists()

@pytest.mark.parametrize("settings", [
    {"distance_model": "free_space"},
    {"shadow_sigma_db": 4.0},
    {"fading": "rician"},
    {"echoes": "two_ray"},
    {"extra_noise_db": 3.0, "receiver_flaws_dir": "configs/realism/measured",     # B5 needs the floors
     "background_mode": "one_real", "snr_mode": "floor"},
    {"background_condition": "blue"},
    {"loss_model": "a2a_qpsk", "traffic_mode": "simulated"},
])
def test_phase_b_uses_advanced_audit(tmp_path, monkeypatch, settings):
    from scripts import check_clean_dataset as audit_module
    from dataclasses import asdict

    cfg = Config(**settings)

    metadata = {"config": asdict(cfg)}

    (tmp_path / "metadata.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )

    calls = []

    def fake_advanced(catalog, outdir, metadata, cfg):
        calls.append(cfg)
        return {"status": "PASS"}

    monkeypatch.setattr(
        audit_module, "audit_advanced", fake_advanced
    )

    result = audit_module.audit("unused.csv", tmp_path)

    assert result["status"] == "PASS"
    assert len(calls) == 1

    for key, value in settings.items():
        assert getattr(calls[0], key) == value

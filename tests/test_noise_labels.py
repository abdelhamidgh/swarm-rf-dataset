"""Noise never changes the answers (Member 3, Level 1).

Build the same small dataset twice, noise off and noise on, in BOTH traffic modes
(`per_gap` and `simulated`), and check that:
  * the labels are identical except the two noise columns,
  * the insertion log (every message: type, sender, receiver, where, when) is identical,
  * the saved examples did change (the noise really was added),
  * the noise columns say what was added, and survive the CSV round trip.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

from swarmrf.assembly import run_batch
from swarmrf.config import Config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOISE_COLS = ["noise_type", "noise_snr_db"]


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    return make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))


def _build(catalog, out, **kw):
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, **kw)
    iq_dir = str(out / "iq")
    labels, log, _ = run_batch(catalog, cfg, iq_dir, max_pairs=2)
    return labels, log, iq_dir


# Simulated traffic at its real rates is sparse; denser placeholder event rates make
# sure ACKs and resends are in the log too, so more of the log is compared.
MODES = {
    "per_gap": {"traffic_mode": "per_gap"},
    "simulated": {"traffic_mode": "simulated", "task_assign_per_min": 600,
                  "collision_warning_per_min": 300, "loss_prob": 0.2},
}


@pytest.mark.parametrize("mode", list(MODES))
def test_noise_on_keeps_labels_and_insertion_log(catalog, tmp_path, mode):
    off_dir, on_dir = tmp_path / "off", tmp_path / "on"
    lab_off, log_off, iq_off = _build(catalog, off_dir, **MODES[mode])
    lab_on, log_on, iq_on = _build(catalog, on_dir, noise_type="awgn", noise_snr_db=0.0,
                                   **MODES[mode])

    assert len(lab_off) > 0 and int(lab_off["interdrone_present"].sum()) > 0
    assert int(log_off["inserted"].sum()) > 0
    if mode == "simulated":
        assert "ACK" in set(log_off.loc[log_off["inserted"], "msg_type"])

    # 1. labels: identical except the noise columns
    pd.testing.assert_frame_equal(lab_off.drop(columns=NOISE_COLS),
                                  lab_on.drop(columns=NOISE_COLS))
    # 2. insertion log: identical (same messages, same places, same order)
    pd.testing.assert_frame_equal(log_off, log_on)
    # 3. the examples themselves did change
    changed = [not np.array_equal(np.load(os.path.join(iq_off, i + ".npy")),
                                  np.load(os.path.join(iq_on, i + ".npy")))
               for i in lab_off["id"]]
    assert all(changed)
    # 4. the noise columns say what was added
    assert (lab_off["noise_type"] == "none").all() and lab_off["noise_snr_db"].isna().all()
    assert (lab_on["noise_type"] == "awgn").all() and (lab_on["noise_snr_db"] == 0.0).all()


def test_noise_columns_survive_the_csv(catalog, tmp_path):
    for name, kw in (("off", {}), ("on", {"noise_type": "awgn", "noise_snr_db": -5.0})):
        labels, _, _ = _build(catalog, tmp_path / name, traffic_mode="simulated", **kw)
        path = tmp_path / f"{name}.csv"
        labels.to_csv(path, index=False)
        back = pd.read_csv(path)
        assert set(NOISE_COLS) <= set(back.columns)
        if name == "off":
            assert (back["noise_type"] == "none").all() and back["noise_snr_db"].isna().all()
        else:
            assert (back["noise_type"] == "awgn").all() and (back["noise_snr_db"] == -5.0).all()

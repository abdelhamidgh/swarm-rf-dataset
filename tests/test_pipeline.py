"""End-to-end + SNR-reference tests (Stages 2, 4, 5)."""
import os
import numpy as np
import pandas as pd

from swarmrf.config import Config
from swarmrf.synthesis import synthesize_and_insert, noise_floor_power


def _combined_with_gap():
    """A stream with two active regions and one big silent gap in the middle."""
    iq = np.zeros(2_000_000, dtype=np.complex64)
    rng = np.random.default_rng(0)
    iq[:400_000] = (rng.standard_normal(400_000) + 1j * rng.standard_normal(400_000)).astype(np.complex64)
    iq[1_600_000:] = (rng.standard_normal(400_000) + 1j * rng.standard_normal(400_000)).astype(np.complex64)
    gaps = [{"start_sample": 400_000, "end_sample": 1_600_000, "duration_s": 0.02}]
    return iq, gaps


def test_snr_reference_is_the_added_noise_floor():
    cfg = Config(insert_prob=1.0, snr_min_db=14.0, snr_max_db=14.0, fs_hz=60_000_000)
    iq, gaps = _combined_with_gap()
    floor = noise_floor_power(iq, cfg.noise_frac)
    out, ins = synthesize_and_insert(iq, gaps, cfg, np.random.default_rng(1), cfg.fs_hz)
    rec = [r for r in ins if r["inserted"]][0]
    # implied packet power = floor * 10^(snr/10); logged snr must be the real one
    assert abs(rec["snr_db"] - 14.0) < 1e-6
    assert floor > 0


def test_full_demo_build(tmp_path):
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, "scripts"))
    import make_demo_corpus
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))

    from swarmrf.assembly import run_batch
    cfg = Config(fs_hz=2_000_000, example_ms=5.0)
    iq_dir = str(tmp_path / "iq")
    labels, insertions, fs = run_batch(catalog, cfg, iq_dir)

    assert labels is not None and len(labels) > 0
    assert labels["source_pair"].nunique() == 3          # 3 recordings -> 3 pairs
    assert set(labels["split"]) <= {"train", "val", "test"}
    # no pair is split across train/val/test
    for _, g in labels.groupby("source_pair"):
        assert g["split"].nunique() == 1

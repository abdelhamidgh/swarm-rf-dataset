"""A2 message loudness (Member 3): V1 checks of docs/validation/A2_loudness.md.

V1a known truth on synthetic messages; V1b known truth inside the pipeline (every inserted
message, both traffic modes, also with the frequency shift on); V1c switching the step on
changes nothing but the message power.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

from swarmrf.config import Config
from swarmrf.protocol.messages import MsgType
from swarmrf.realism import MessageChain
from swarmrf.realism.loudness import scale_to_snr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUMMY = os.path.join(ROOT, "configs", "realism", "dummy")
TARGETS = (-10.0, 0.0, 10.0, 20.0, 30.0, 40.0)
FLOORS = (1e-4, 5e-4, 1e-2, 4e-2)


def _messages(cfg, fs):
    """One modulated message of each protocol type (the pipeline's own modulator)."""
    from swarmrf.protocol.messages import make_random_message
    from swarmrf.synthesis import _qpsk_shape
    import random
    out = {}
    for mt in MsgType:
        msg = make_random_message(mt, random.Random(3), 1, 2, 0)
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        out[mt.value] = _qpsk_shape(bits, cfg.sps, cfg.rrc_beta)
    return out


def _snr(y, floor):
    return 10 * np.log10(np.mean(np.abs(y.astype(np.complex128)) ** 2) / floor)


# --- V1a: known truth on synthetic messages -----------------------------------------
@pytest.mark.parametrize("floor", FLOORS)
@pytest.mark.parametrize("snr_db", TARGETS)
def test_v1a_snr_comes_back_exactly(floor, snr_db):
    cfg = Config()
    for name, x in _messages(cfg, 60e6).items():
        for scale in (1.0, 0.01, 7.0):                      # whatever power the message had
            y = scale_to_snr(scale * x, floor, snr_db)
            assert abs(_snr(y, floor) - snr_db) < 0.01, (name, scale)
            assert len(y) == len(x)
            nz = np.abs(x) > 0                              # the pulse shape has exact zeros
            assert np.all(y[~nz] == 0)                      # zeros stay zero
            ratio = y[nz] / (scale * x[nz])                 # one real positive gain elsewhere
            assert np.all(np.abs(np.angle(ratio)) < 1e-6)
            assert np.ptp(np.abs(ratio)) < 1e-6 * np.abs(ratio).mean()


@pytest.mark.parametrize("floor", [None, 0.0, -1e-3, float("nan"), float("inf")])
def test_v1a_bad_floor_is_refused(floor):
    with pytest.raises(ValueError):
        scale_to_snr(np.ones(10, complex), floor, 20.0)


def test_v1a_message_without_power_is_refused():
    with pytest.raises(ValueError):
        scale_to_snr(np.zeros(10, complex), 1e-3, 20.0)
    with pytest.raises(ValueError):
        scale_to_snr(np.ones(10, complex), 1e-3, float("nan"))


def test_v1a_chain_floor_mode_logs_what_it_did():
    cfg = Config(snr_mode="floor", msg_snr_db=17.0, receiver_flaws_dir=DUMMY)
    x = next(iter(_messages(cfg, 60e6).values()))
    add, info = MessageChain(cfg, 60e6, floor_power=2e-3).apply(x, 1)
    assert abs(_snr(add, 2e-3) - 17.0) < 0.01
    assert info["msg_snr_db"] == 17.0
    assert info["msg_power"] == pytest.approx(2e-3 * 10 ** 1.7, rel=1e-9)


# --- V1b / V1c: inside the pipeline ---------------------------------------------------
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    from swarmrf.io import read_catalog
    cat = make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))
    return read_catalog(cat).reset_index(drop=True)


def _pair_streams(demo, **kw):
    """(stream without messages, stream with messages, log, floor) for the first demo pair,
    built exactly as run_batch does."""
    from swarmrf.assembly import background_mode_of
    from swarmrf.cli import DEMO_SPS
    from swarmrf.io import load_conditioned
    from swarmrf.overlay import overlap_overlay
    from swarmrf.realism.background import build_background
    from swarmrf.realism.params import load_measurements, pair_floor_power
    from swarmrf.synthesis import synthesize_and_insert
    from swarmrf.traffic import simulate_traffic
    cfg = Config(fs_hz=2_000_000, sps=DEMO_SPS, receiver_flaws_dir=DUMMY, **kw)
    ra, rb = demo.iloc[0], demo.iloc[3]
    x, mx, ma = load_conditioned(ra["conditioned_npz_path"])
    y, my, mb = load_conditioned(rb["conditioned_npz_path"])
    ma["drone"], mb["drone"] = "A", "B"
    zeroed, gaps, meta = overlap_overlay(x, mx, ma, y, my, mb, cfg)
    mode = background_mode_of(cfg)
    before = build_background(x, y, mx, my, mode, zeroed=zeroed)
    meas = load_measurements(DUMMY, "A")
    floor = pair_floor_power(mode, meas, meas)
    fs = meta["fs_hz"]
    chain = MessageChain(cfg, fs, rng=np.random.default_rng(11), floor_power=floor, flaws=meas)
    rng = np.random.default_rng(5)
    if cfg.traffic_mode == "simulated":
        after, log = simulate_traffic(before, gaps, cfg, rng, fs, chain=chain)
    else:
        after, log = synthesize_and_insert(before, gaps, cfg, rng, fs, chain=chain)
    return before, after, [r for r in log if r["inserted"]], floor


@pytest.mark.parametrize("extra", [{}, {"freq_shift_ppm": 20.0}, {"background_mode": "both_real"}])
@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_v1b_every_inserted_message_has_the_target_snr(demo, mode, extra):
    target = 23.0
    before, after, sent, floor = _pair_streams(demo, traffic_mode=mode, snr_mode="floor",
                                               msg_snr_db=target, **extra)
    assert len(sent) >= 5
    for r in sent:
        s, e = r["pkt_start"], r["pkt_end"]
        added = after[s:e].astype(np.complex128) - before[s:e]
        assert abs(_snr(added, floor) - target) < 0.01
        assert r["msg_snr_db"] == target
        assert r["msg_power"] == pytest.approx(floor * 10 ** (target / 10), rel=1e-9)


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_v1c_floor_mode_changes_only_the_power(demo, mode):
    b0, a0, s0, _ = _pair_streams(demo, traffic_mode=mode)                       # fixed
    b1, a1, s1, _ = _pair_streams(demo, traffic_mode=mode, snr_mode="floor", msg_snr_db=10.0)
    assert np.array_equal(b0, b1)
    drop = {"msg_power", "msg_snr_db"}
    assert [{k: v for k, v in r.items() if k not in drop} for r in s0] == \
           [{k: v for k, v in r.items() if k not in drop} for r in s1]
    quiet = np.ones(len(a0), bool)
    for r in s0:
        quiet[r["pkt_start"]:r["pkt_end"]] = False
    assert np.array_equal(a0[quiet], a1[quiet])                 # outside the messages: identical


def test_v1c_labels_change_only_in_msg_snr_db(demo, tmp_path):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    out = {}
    for name, kw in (("fixed", {}), ("floor", {"snr_mode": "floor", "msg_snr_db": 15.0})):
        cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, receiver_flaws_dir=DUMMY, **kw)
        cat = tmp_path / "cat.csv"
        demo.to_csv(cat, index=False)
        out[name], _, _ = run_batch(str(cat), cfg, str(tmp_path / name / "iq"), max_pairs=2)
    pd.testing.assert_frame_equal(out["fixed"].drop(columns=["msg_snr_db"]),
                                  out["floor"].drop(columns=["msg_snr_db"]))
    present = out["floor"]["interdrone_present"]
    assert present.any()
    assert (out["floor"].loc[present, "msg_snr_db"].str.split(";").explode() == "15.0").all()

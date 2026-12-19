"""A5 putting messages in + labels (Member 3): V1 checks of docs/validation/A5_insertion.md.

V1a chain order (flaws before loudness -> exact SNR) + V4a the old order fails;
V1b every label recomputed from the insertion log + V4b a shifted log fails;
V1c overlaps_band against known answers + V4c time-only gives other answers;
V1d every message in a gap, in its sender's slot, never two at once.
"""
import glob
import json
import os
import random
import sys

import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.protocol.messages import MsgType, make_random_message
from swarmrf.realism import MessageChain
from swarmrf.realism.loudness import scale_to_snr
from swarmrf.realism.overlap import BandTimes, band_sources, label_overlaps, message_half_width_mhz
from swarmrf.realism.receiver import apply_receiver_flaws
from swarmrf.synthesis import _qpsk_shape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
TARGETS = (-10.0, 0.0, 10.0, 20.0, 30.0, 40.0)


def _messages(cfg):
    out = []
    for mt in MsgType:
        m = make_random_message(mt, random.Random(1), 1, 2, 0)
        out.append(_qpsk_shape(np.array([int(b) for b in m.build_on_air_bits()]), cfg.sps, cfg.rrc_beta))
    return out


def _usable_flaws():
    files = []
    for f in sorted(glob.glob(os.path.join(MEASURED, "*.json"))):
        fl = json.load(open(f, encoding="utf-8"))
        try:
            apply_receiver_flaws(np.ones(64, complex), fl, 60e6)
            files.append((os.path.basename(f), fl))
        except ValueError:                              # e.g. AIR_0010_00: no near-centre value
            pass
    return files


def _snr(y, floor):
    return 10 * np.log10(np.mean(np.abs(y.astype(np.complex128)) ** 2) / floor)


# --- V1a / V4a: chain order ------------------------------------------------------------
@pytest.mark.skipif(not glob.glob(os.path.join(MEASURED, "*.json")), reason="no measurement files")
def test_v1a_flaws_before_loudness_gives_the_exact_snr():
    floor = 1e-3
    worst = 0.0
    for name, fl in _usable_flaws():
        cfg = Config(snr_mode="floor", receiver_flaws_dir=MEASURED, apply_receiver_flaws=True,
                     freq_shift_ppm=20.0)
        for target in TARGETS:
            cfg.msg_snr_db = target
            chain = MessageChain(cfg, 60e6, rng=np.random.default_rng(1), floor_power=floor, flaws=fl)
            for src, x in enumerate(_messages(cfg), start=1):
                add, info = chain.apply(x, src)
                worst = max(worst, abs(_snr(add, floor) - target))
                assert info["msg_snr_db"] == target
    assert worst < 0.01, worst


@pytest.mark.skipif(not glob.glob(os.path.join(MEASURED, "*.json")), reason="no measurement files")
def test_v4a_the_old_order_misses_the_snr():
    floor, worst = 1e-3, 0.0
    cfg = Config()
    for _, fl in _usable_flaws():
        for x in _messages(cfg):
            old = apply_receiver_flaws(scale_to_snr(x, floor, 20.0), fl, 60e6)
            worst = max(worst, abs(_snr(old, floor) - 20.0))
    assert worst > 0.01, worst                               # the old order FAILS the 0.01 dB rule


# --- V1c / V4c: overlaps_band ---------------------------------------------------------------
def _times():
    # band A: on 1000-2000 at +6..+16 MHz (outside a centred message); band B: on 5000-6000 at -3..+3 MHz
    on = [(1000, 2000, 6.0, 16.0), (5000, 6000, -3.0, 3.0)]
    checked = [(0, 8000)]
    return BandTimes(on, checked)


CASES = [  # (start, end, shift_hz, expected overlaps_band, expected band_on_during_msg)
    (1200, 1300, 0.0, False, True),          # band on, other frequencies
    (5200, 5300, 0.0, True, True),           # band on, same frequencies
    (3000, 3100, 0.0, False, False),         # no band on
    (5900, 6100, 0.0, True, True),           # touches the band's end
    (6000, 6100, 0.0, False, False),         # starts exactly when the band stops
    (9000, 9100, 0.0, None, None),           # outside the checked time, no band known there
    (1200, 1300, 8.0e6, True, True),         # shifted up into band A's frequencies
]


NEW_CASES = [  # frequency first (P4.2): (start, end, shift_hz, expected overlaps_band, expected time only)
    (9000, 9100, 8.0e6, None, None),         # outside checked, band A shares freq (on elsewhere) -> None
    (9000, 9100, -20.0e6, False, None),      # outside checked, no band near -20 MHz -> False
]


@pytest.mark.parametrize("s,e,shift,exp_both,exp_time", CASES + NEW_CASES)
def test_v1c_overlap_matches_the_known_answer(s, e, shift, exp_both, exp_time):
    cfg = Config()
    rec = [{"inserted": True, "pkt_start": s, "pkt_end": e, "freq_shift_hz": shift}]
    label_overlaps(rec, band_sources("one_real", _times(), None), cfg, 60e6)
    assert rec[0]["overlaps_band"] is exp_both
    assert rec[0]["band_on_during_msg"] is exp_time


def test_v1c_background_modes():
    cfg = Config()
    t = _times()
    clean = BandTimes([], [(0, 8000)])
    rec = lambda: [{"inserted": True, "pkt_start": 5200, "pkt_end": 5300, "freq_shift_hz": 0.0}]
    r = rec(); label_overlaps(r, band_sources("zero", t, t), cfg, 60e6)
    assert r[0]["overlaps_band"] is False                   # zero gaps hold no band
    r = rec(); label_overlaps(r, band_sources("one_real", clean, t), cfg, 60e6)
    assert r[0]["overlaps_band"] is False                   # only A's band matters
    r = rec(); label_overlaps(r, band_sources("both_real", clean, t), cfg, 60e6)
    assert r[0]["overlaps_band"] is True                    # A's and B's
    r = rec(); label_overlaps(r, band_sources("both_real", clean, None), cfg, 60e6)
    assert r[0]["overlaps_band"] is None                    # B unknown -> unknown


def test_v1c_recording_without_bands_is_false_everywhere():
    cfg = Config()
    none = BandTimes([], [(0, 100)])                       # checked only 0..100, no band at all
    rec = [{"inserted": True, "pkt_start": 5000, "pkt_end": 5100, "freq_shift_hz": 0.0}]
    label_overlaps(rec, band_sources("one_real", none, None), cfg, 60e6)
    assert rec[0]["overlaps_band"] is False                # frequency first: no band anywhere
    assert rec[0]["band_on_during_msg"] is None            # time only: still unknown there


def test_v4c_old_rule_differs_on_the_new_cases():
    t = _times()
    half = message_half_width_mhz(Config(), 60e6)
    c = -20.0
    old = t.overlap(9000, 9100, c - half, c + half, frequency_first=False)
    new = t.overlap(9000, 9100, c - half, c + half)
    assert old is None and new is False


def test_v1c_message_width():
    assert message_half_width_mhz(Config(), 60e6) == pytest.approx(2.025)


def test_v4c_time_only_gives_a_different_answer():
    t = _times()
    half = message_half_width_mhz(Config(), 60e6)
    with_freq = t.overlap(1200, 1300, -half, half)
    time_only = t.overlap(1200, 1300, -half, half, use_frequency=False)
    assert with_freq is False and time_only is True


# --- V1b / V4b / V1d on a demo build ---------------------------------------------------------
@pytest.fixture(scope="module")
def demo_catalog(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    return make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))


def _node(i, drones):
    return {1: drones[0], 2: drones[1], 255: "GCS", 0: "ALL"}.get(i, f"node{i}")


def recompute_labels(row, packets, drones, threshold):
    """Every message label of one example, from the insertion log alone."""
    s, e = row["start_sample"], row["end_sample"]
    counted, fracs = [], []
    for p in packets:
        ov = max(0, min(e, p["pkt_end"]) - max(s, p["pkt_start"]))
        if ov:
            f = ov / (p["pkt_end"] - p["pkt_start"])
            fracs.append(f)
            if f >= threshold:
                counted.append(p)
    vals = [p.get("overlaps_band") for p in counted]
    snrs = [p.get("msg_snr_db") for p in counted]
    return {
        "interdrone_present": bool(counted), "num_packets": len(counted),
        "interdrone_partial": bool(fracs) and not counted,
        "interdrone_msg_types": ";".join(p["msg_type"] for p in counted) or "none",
        "interdrone_links": ";".join(f"{_node(p['src_id'], drones)}->{_node(p['dst_id'], drones)}"
                                     for p in counted) or "none",
        "msg_snr_db": ("none" if not counted else
                       "unknown" if any(v is None or v != v for v in snrs) else
                       ";".join(f"{v:.1f}" for v in snrs)),
        "overlaps_band": (False if not counted else None if any(v is None for v in vals) else any(vals)),
    }


def _build(catalog, out, **kw):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, **kw)
    labels, log, _ = run_batch(catalog, cfg, str(out / "iq"), max_pairs=3)
    return cfg, labels, log


def _check_all_labels(labels, log, cfg, shift=0):
    bad = 0
    for pair, rows in labels.groupby("source_pair"):
        pk = [dict(r) for _, r in log[(log["source_pair"] == pair) & log["inserted"]].iterrows()]
        for p in pk:
            p["pkt_start"] += shift
            p["pkt_end"] += shift
            for k in ("overlaps_band", "msg_snr_db"):
                if k in p and p[k] != p[k]:
                    p[k] = None
        for _, row in rows.iterrows():
            drones = [row["drone_a"], row["drone_b"]]
            exp = recompute_labels(row, pk, drones, cfg.min_packet_overlap)
            for k, v in exp.items():
                got = row[k]
                got = None if (got is None or got != got) else got
                bad += (got != v)
    return bad


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_v1b_every_label_comes_back_from_the_log(demo_catalog, tmp_path, mode):
    cfg, labels, log = _build(demo_catalog, tmp_path, traffic_mode=mode)
    assert labels["interdrone_present"].any()
    assert _check_all_labels(labels, log, cfg) == 0


def test_v4b_a_shifted_log_is_caught(demo_catalog, tmp_path):
    cfg, labels, log = _build(demo_catalog, tmp_path)
    ex = int(cfg.example_ms * 1e-3 * cfg.fs_hz)
    assert _check_all_labels(labels, log, cfg, shift=ex) > 0


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_v1d_every_message_in_a_gap_in_its_slot_never_two_at_once(demo_catalog, mode):
    from swarmrf.cli import DEMO_SPS
    from swarmrf.io import load_conditioned, read_catalog
    from swarmrf.overlay import overlap_overlay
    from swarmrf.synthesis import synthesize_and_insert
    from swarmrf.traffic import simulate_traffic
    cat = read_catalog(demo_catalog).reset_index(drop=True)
    cfg = Config(fs_hz=2_000_000, sps=DEMO_SPS, traffic_mode=mode, include_gcs=False,
                 task_assign_per_min=600, collision_warning_per_min=300)
    x, mx, ma = load_conditioned(cat.iloc[0]["conditioned_npz_path"])
    y, my, mb = load_conditioned(cat.iloc[3]["conditioned_npz_path"])
    ma["drone"], mb["drone"] = "A", "B"
    zeroed, gaps, meta = overlap_overlay(x, mx, ma, y, my, mb, cfg)
    fs = meta["fs_hz"]
    run = simulate_traffic if mode == "simulated" else synthesize_and_insert
    _, log = run(zeroed, gaps, cfg, np.random.default_rng(3), fs)
    sent = sorted((r for r in log if r["inserted"]), key=lambda r: r["pkt_start"])
    assert len(sent) >= 5
    margin = int(0.1e-3 * fs)
    slot = int(cfg.slot_ms * 1e-3 * fs)
    last_end = 0
    for r in sent:
        s, e = r["pkt_start"], r["pkt_end"]
        assert any(g["start_sample"] + margin <= s and e <= g["end_sample"] - margin for g in gaps)
        assert s >= last_end
        k = s // slot
        assert (e - 1) // slot == k
        assert r["src_id"] == (1 if k % 2 == 0 else 2)
        last_end = e

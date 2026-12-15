"""Phase A skeleton (Member 3): the shared interface every member builds on.

1. With the default config every step is OFF and the result is exactly as before.
2. A step that is switched on but not built yet stops with NotImplementedError naming
   its owner (nothing is skipped silently). WHEN YOU BUILD YOUR STEP, remove it from
   NOT_BUILT below and add its own V1 (known-truth) test.
3. The settings, the measurement-file format and the two new label columns.
"""
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from swarmrf.config import Config
from swarmrf.realism import MessageChain
from swarmrf.realism import background, gates, loudness, measure, receiver, transmit
from swarmrf.realism.params import (MEASUREMENT_KEYS, check_measurements, load_measurements,
                                    pair_floor_power)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DUMMY = os.path.join(ROOT, "configs", "realism", "dummy")


def _pkt(n=500, seed=1):
    r = np.random.default_rng(seed)
    return (r.standard_normal(n) + 1j * r.standard_normal(n)) / np.sqrt(2)


# --- 1. default = exactly as before -------------------------------------------------
def test_default_chain_is_exactly_the_old_formula():
    cfg = Config(msg_power=2.0)
    pkt = _pkt()
    add, info = MessageChain(cfg, 60e6).apply(pkt, 1)
    assert np.array_equal(add, (np.sqrt(2.0) * pkt).astype(np.complex64))
    assert info == {"msg_power": 2.0, "freq_shift_hz": 0.0}        # SNR unknown -> left out


def test_known_floor_only_adds_the_snr_to_the_log():
    cfg = Config(msg_power=1.0)
    pkt = _pkt()
    plain, _ = MessageChain(cfg, 60e6).apply(pkt, 1)
    add, info = MessageChain(cfg, 60e6, floor_power=0.001).apply(pkt, 1)
    assert np.array_equal(add, plain)
    assert info["msg_snr_db"] == pytest.approx(30.0)


# --- 2. switched on but not built yet -> NotImplementedError with the owner ---------
NOT_BUILT = {
    "find_band (Member 1)": lambda: measure.find_band(np.zeros(10), np.zeros(10, bool), 60e6),
    "measure_floor (Member 1)": lambda: measure.measure_floor(np.zeros(10), np.zeros(10, bool)),
    "measure_receiver_flaws (Member 1)":
        lambda: measure.measure_receiver_flaws(np.zeros(10), np.zeros(10, bool), 60e6),
    "real_vs_real_margin (Member 1)": lambda: gates.real_vs_real_margin(None, []),
    "held_out_check (Member 1)": lambda: gates.held_out_check(None, None, None),
    "block_bootstrap (Member 1)": lambda: gates.block_bootstrap([1, 2, 3], 1),
    "write_gate_report (Member 1)": lambda: gates.write_gate_report("A1", {}),
    "apply_receiver_flaws (Member 2)": lambda: receiver.apply_receiver_flaws(_pkt(), {"q_gain": 1}),
    "scale_to_snr (Member 3)": lambda: loudness.scale_to_snr(_pkt(), 1e-3, 20.0),
    "build_background one_real (Member 4)":
        lambda: background.build_background(_pkt(), _pkt(), None, None, "one_real",
                                            zeroed=np.zeros(500, np.complex64)),
}


@pytest.mark.parametrize("name", list(NOT_BUILT))
def test_not_built_steps_stop_and_name_their_owner(name):
    owner = name[name.index("(") + 1:-1]
    with pytest.raises(NotImplementedError, match=owner):
        NOT_BUILT[name]()


def test_off_values_pass_through_unchanged():
    x = _pkt()
    assert transmit.apply_freq_shift(x, 60e6, 0) is x
    assert receiver.apply_receiver_flaws(x, None) is x
    assert receiver.quantize(x, 0) is x
    z = np.zeros(500, np.complex64)
    assert background.build_background(x, x, None, None, "zero", zeroed=z) is z
    both = background.build_background(x, 2 * x, None, None, "both_real", zeroed=z)
    assert np.allclose(both, 3 * x)


# --- 3. settings ----------------------------------------------------------------------
PHASE_A_FIELDS = ("background_mode", "snr_mode", "msg_snr_db", "freq_shift_ppm",
                  "receiver_flaws_dir", "apply_receiver_flaws", "adc_bits", "adc_converter_dir",
                  "adc_full_scale")


def test_yaml_defaults_match_config_for_the_phase_a_fields():
    yaml_cfg = Config.from_yaml(os.path.join(ROOT, "configs", "default.yaml"))
    for field in PHASE_A_FIELDS:
        assert getattr(yaml_cfg, field) == getattr(Config(), field), field


def test_bad_settings_are_refused():
    with pytest.raises(ValueError):
        Config(background_mode="half")
    with pytest.raises(ValueError):
        Config(snr_mode="loud")
    with pytest.raises(ValueError):
        Config(adc_bits=-1)
    with pytest.raises(ValueError):                      # rounding needs the converter files
        Config(adc_bits=12)
    with pytest.raises(ValueError):                      # noise added after the rounding
        Config(adc_bits=12, adc_converter_dir="x", noise_type="awgn")
    with pytest.raises(ValueError):                      # floor mode needs the measurements
        Config(snr_mode="floor")


# --- measurement file -----------------------------------------------------------------
def test_dummy_file_has_every_key_and_is_marked_dummy():
    m = load_measurements(DUMMY, "ANY_RECORDING")
    assert set(MEASUREMENT_KEYS) <= set(m)
    assert m["dummy"] is True


def test_own_file_wins_over_default_and_missing_keys_are_refused(tmp_path):
    good = {k: 1.0 for k in MEASUREMENT_KEYS}
    (tmp_path / "default.json").write_text(json.dumps({**good, "floor_power": 9.0}))
    (tmp_path / "MA1_0010_01.json").write_text(json.dumps({**good, "floor_power": 2.0}))
    assert load_measurements(str(tmp_path), "MA1_0010_01")["floor_power"] == 2.0
    assert load_measurements(str(tmp_path), "OTHER")["floor_power"] == 9.0
    with pytest.raises(ValueError, match="missing"):
        check_measurements({"floor_power": 1.0})
    with pytest.raises(FileNotFoundError):
        load_measurements(str(tmp_path / "empty_folder"), "X")


def test_pair_floor_power_per_background_mode():
    a, b = {"floor_power": 1.0}, {"floor_power": 3.0}
    assert pair_floor_power("one_real", a, b) == 1.0
    assert pair_floor_power("both_real", a, b) == 4.0       # two backgrounds add up
    assert pair_floor_power("zero", a, b) == 1.0            # reference level
    assert pair_floor_power("zero", None, None) is None


# --- labels on a demo build -------------------------------------------------------------
@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    return make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))


def _build(catalog, out, **kw):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, **kw)
    labels, log, _ = run_batch(catalog, cfg, str(out / "iq"), max_pairs=1)
    return labels, log, str(out / "iq")


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_new_label_columns_and_measurements_never_change_the_stream(catalog, tmp_path, mode):
    lab0, log0, iq0 = _build(catalog, tmp_path / "plain", traffic_mode=mode)
    lab1, log1, iq1 = _build(catalog, tmp_path / "meas", traffic_mode=mode,
                             receiver_flaws_dir=DUMMY)
    assert {"msg_snr_db", "overlaps_band"} <= set(lab0.columns)
    present = lab0["interdrone_present"]
    assert present.any() and (~present).any()
    assert (lab0.loc[~present, "msg_snr_db"] == "none").all()
    assert (lab0.loc[present, "msg_snr_db"] == "unknown").all()     # floor not known
    assert lab0.loc[present, "overlaps_band"].isna().all()          # band times not known
    # with the (dummy) floor known, only the SNR label changes: same messages, same samples
    assert (lab1.loc[present, "msg_snr_db"].str.split(";").explode() == "33.0").all()
    pd.testing.assert_frame_equal(lab0.drop(columns=["msg_snr_db"]),
                                  lab1.drop(columns=["msg_snr_db"]))
    assert all(np.array_equal(np.load(os.path.join(iq0, i + ".npy")),
                              np.load(os.path.join(iq1, i + ".npy"))) for i in lab0["id"])
    cols = [c for c in log0.columns if c != "msg_snr_db"]
    pd.testing.assert_frame_equal(log0[cols], log1[cols])


def test_old_background_recorded_equals_both_real(catalog, tmp_path):
    lab0, _, iq0 = _build(catalog, tmp_path / "old", background="recorded")
    lab1, _, iq1 = _build(catalog, tmp_path / "new", background_mode="both_real")
    assert all(np.array_equal(np.load(os.path.join(iq0, i + ".npy")),
                              np.load(os.path.join(iq1, i + ".npy"))) for i in lab0["id"])

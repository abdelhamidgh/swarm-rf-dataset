"""Level 1 noise: right strength, no change when off, labels never change."""
import os
import numpy as np
import pytest

from swarmrf.assembly import cut_and_label_pair
from swarmrf.config import Config
from swarmrf.noise import add_noise, awgn, noise_power

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_EXAMPLE = 300_000                      # one 5 ms example at 60 MS/s


def _power(x):
    return float(np.mean(np.abs(x) ** 2))


# --- strength ----------------------------------------------------------------
@pytest.mark.parametrize("snr_db", [20, 10, 0, -5, -10])
def test_measured_snr_matches_target_within_0p1_db(snr_db):
    noisy = add_noise(np.zeros(N_EXAMPLE, np.complex64), snr_db, np.random.default_rng(1),
                      ref_power=1.0)
    measured = 10 * np.log10(1.0 / _power(noisy))
    assert abs(measured - snr_db) < 0.1


def test_reference_power_scales_the_noise():
    assert noise_power(10, 2.0) == pytest.approx(2 * noise_power(10, 1.0))
    a = add_noise(np.zeros(N_EXAMPLE, np.complex64), 10, np.random.default_rng(2), ref_power=1.0)
    b = add_noise(np.zeros(N_EXAMPLE, np.complex64), 10, np.random.default_rng(2), ref_power=4.0)
    assert _power(b) / _power(a) == pytest.approx(4.0, rel=1e-3)


def test_signal_is_kept_and_noise_is_added_on_top():
    sig = (np.ones(N_EXAMPLE) * (1 + 1j) / np.sqrt(2)).astype(np.complex64)   # power 1.0
    noisy = add_noise(sig, 10, np.random.default_rng(3), ref_power=1.0)
    assert noisy.dtype == np.complex64 and noisy.shape == sig.shape
    assert _power(noisy - sig) == pytest.approx(0.1, rel=0.02)          # 10 dB below 1.0


def test_input_is_not_changed_in_place():
    sig = np.ones(1000, np.complex64)
    before = sig.copy()
    add_noise(sig, 0, np.random.default_rng(4))
    assert np.array_equal(sig, before)


# --- what the noise looks like -------------------------------------------------
def test_i_and_q_are_balanced_and_zero_mean():
    x = awgn(1_000_000, 1.0, np.random.default_rng(5))
    assert x.real.std() / x.imag.std() == pytest.approx(1.0, abs=0.01)
    assert abs(x.mean()) < 0.01
    assert x.real.var() == pytest.approx(0.5, rel=0.01)                 # half the power each


def test_amplitude_is_gaussian():
    x = awgn(1_000_000, 1.0, np.random.default_rng(6)).real
    z = (x - x.mean()) / x.std()
    kurt = float(np.mean(z ** 4) - 3.0)                                 # excess kurtosis, 0 for Gaussian
    assert abs(kurt) < 0.05


def test_same_seed_same_noise_different_seed_different_noise():
    z = np.zeros(1000, np.complex64)
    a = add_noise(z, 5, np.random.default_rng(7))
    b = add_noise(z, 5, np.random.default_rng(7))
    c = add_noise(z, 5, np.random.default_rng(8))
    assert np.array_equal(a, b) and not np.array_equal(a, c)


# --- the plug-in point for the fitted model (next PR) ---------------------------
class _ConstantNoise:
    def generate(self, n, power, rng):
        return np.full(n, np.sqrt(power), np.complex64)


class _WrongShape:
    def generate(self, n, power, rng):
        return np.zeros(n + 1, np.complex64)


def test_a_model_replaces_white_noise():
    out = add_noise(np.zeros(100, np.complex64), 0, np.random.default_rng(0),
                    ref_power=4.0, model=_ConstantNoise())
    assert np.allclose(out, 2.0)                                        # sqrt(4.0 / 10**0)


def test_a_model_with_the_wrong_length_is_refused():
    with pytest.raises(ValueError):
        add_noise(np.zeros(100, np.complex64), 0, np.random.default_rng(0), model=_WrongShape())


# --- config --------------------------------------------------------------------
def test_default_is_no_noise():
    assert Config().noise_type == "none"


def test_unknown_noise_type_is_refused():
    with pytest.raises(ValueError):
        Config(noise_type="pink")


def test_yaml_defaults_match_config_for_the_noise_fields():
    yaml_cfg = Config.from_yaml(os.path.join(ROOT, "configs", "default.yaml"))
    for field in ("noise_type", "noise_snr_db"):
        assert getattr(yaml_cfg, field) == getattr(Config(), field)


# --- inside the pipeline -------------------------------------------------------
def _cut(tmp_path, name, cfg, iq):
    """Cut a 400-sample stream into four 100-sample examples with two packets."""
    m = np.zeros(400, bool)
    m[20:60] = True
    ins = [{"inserted": True, "pkt_start": 110, "pkt_end": 140, "msg_type": "BEACON",
            "src_id": 1, "dst_id": 2},
           {"inserted": True, "pkt_start": 250, "pkt_end": 270, "msg_type": "ACK",
            "src_id": 2, "dst_id": 1}]
    out = tmp_path / name
    out.mkdir()
    rows = cut_and_label_pair(iq, ins, m, m, 1000, ["A", "B"], 0.1, str(out), "A__B", cfg)
    saved = [np.load(out / (r["id"] + ".npy")) for r in rows]
    return rows, saved


def _stream():
    rng = np.random.default_rng(11)
    return (rng.standard_normal(400) + 1j * rng.standard_normal(400)).astype(np.complex64)


def test_noise_off_gives_identical_examples(tmp_path):
    iq = _stream()
    base = Config(fs_hz=1000, example_ms=100.0)
    _, saved = _cut(tmp_path, "off", base, iq)
    assert len(saved) == 4
    for i, ex in enumerate(saved):
        assert np.array_equal(ex, iq[i * 100:(i + 1) * 100])


def test_labels_are_the_same_with_noise_on_or_off(tmp_path):
    iq = _stream()
    rows_off, _ = _cut(tmp_path, "off", Config(fs_hz=1000, example_ms=100.0), iq)
    rows_on, saved_on = _cut(tmp_path, "on", Config(fs_hz=1000, example_ms=100.0,
                                                    noise_type="awgn", noise_snr_db=0.0), iq)
    noise_keys = {"noise_type", "noise_snr_db"}
    strip = lambda rows: [{k: v for k, v in r.items() if k not in noise_keys} for r in rows]
    assert strip(rows_off) == strip(rows_on)                            # only the noise columns differ
    assert all(r["noise_type"] == "none" and r["noise_snr_db"] is None for r in rows_off)
    assert all(r["noise_type"] == "awgn" and r["noise_snr_db"] == 0.0 for r in rows_on)
    assert rows_on[1]["interdrone_present"] and rows_on[2]["interdrone_present"]
    assert any(not np.array_equal(ex, iq[i * 100:(i + 1) * 100]) for i, ex in enumerate(saved_on))


def test_noise_reaches_the_silent_parts(tmp_path):
    cfg = Config(fs_hz=1000, example_ms=100.0, noise_type="awgn", noise_snr_db=0.0)
    _, saved = _cut(tmp_path, "on", cfg, np.zeros(400, np.complex64))
    assert len(saved) == 4
    assert all(np.all(np.abs(ex) > 0) for ex in saved)                  # no sample stays exactly zero


def test_same_seed_gives_the_same_noisy_examples(tmp_path):
    cfg = Config(fs_hz=1000, example_ms=100.0, noise_type="awgn", noise_snr_db=3.0)
    _, a = _cut(tmp_path, "a", cfg, _stream())
    _, b = _cut(tmp_path, "b", cfg, _stream())
    assert len(a) == len(b) == 4
    assert all(np.array_equal(x, y) for x, y in zip(a, b))


def test_the_data_card_says_which_noise_was_added(tmp_path):
    from swarmrf.validation import write_data_card
    import pandas as pd
    labels = pd.DataFrame({"interdrone_present": [True, False], "source_pair": ["A__B"] * 2,
                           "rec_a": ["A"] * 2, "rec_b": ["B"] * 2})
    for cfg, expect in ((Config(), "CLEAN stage"),
                        (Config(noise_type="awgn", noise_snr_db=5.0), "awgn noise added")):
        d = tmp_path / cfg.noise_type
        d.mkdir()
        write_data_card(str(d), labels, pd.DataFrame(), 60_000_000, cfg)
        text = (d / "DATA_CARD.md").read_text(encoding="utf-8")
        assert expect in text
        assert ("no noise" in text) == (cfg.noise_type == "none")

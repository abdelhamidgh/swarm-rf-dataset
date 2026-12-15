"""A4 receiver flaws: known-truth tests (V1, see docs/validation/A4_receiver_flaws.md).

A small, fast version of the gate report's checks. The official run is separate."""
import json
import os
import random

import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.protocol.messages import MsgType, make_random_message
from swarmrf.realism import MessageChain
from swarmrf.realism.params import load_measurements
from swarmrf.realism.receiver import apply_receiver_flaws
from swarmrf.realism.transmit import apply_freq_shift
from swarmrf.synthesis import _qpsk_shape

FS = 60e6
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MHZ = np.linspace(-29.5, 29.5, 64)
SHAPES = {                                              # dB at each of the 64 frequencies (made up)
    "flat": np.zeros(64),
    "steep": np.interp(np.abs(MHZ), [0, 5, 10, 14, 20, 25, 30], [-1.7, -1.1, 0.4, 1.6, -19, -22, -23]),
    "lopsided": np.interp(MHZ, [-30, 0, 30], [-12, -1, 3]),
}
MIRRORS = [(0.994, 0.53), (1.002, 1.28), (0.98, -2.0), (1.02, 2.0), (1.0, 0.9)]


def _flaws(q_gain=1.0, phase=0.0, shape="flat"):
    return {"q_gain": q_gain, "iq_phase_deg": phase,
            "filter_shape_mhz": MHZ.tolist(), "filter_shape_db": SHAPES[shape].tolist()}


def _message(msg_type, seed=0):
    """A clean message with a frequency shift and a start phase, as step A3 leaves it."""
    cfg = Config()
    bits = make_random_message(msg_type, random.Random(seed), 1, 2, 0).build_on_air_bits()
    x = _qpsk_shape(np.array([int(b) for b in bits]), cfg.sps, cfg.rrc_beta).astype(np.complex64)
    rng = np.random.default_rng(seed)
    return apply_freq_shift(x, FS, rng.uniform(-48750, 48750), rng.uniform(0, 2 * np.pi))


def _own_filter(x, shape):
    """A separate copy of the filter (one long convolution), so the code under test is not its own judge."""
    n = len(x)
    f = np.fft.fftfreq(4 * n, 1 / FS) / 1e6
    db = np.interp(f, MHZ, SHAPES[shape]) - np.interp(0, MHZ, SHAPES[shape])
    return np.fft.ifft(np.fft.fft(x.astype(complex), 4 * n) * np.exp(db * np.log(10) / 20))[:n]


def _measured_rho(x, y, shape="flat"):
    """The mirror ratio of y against its clean copy x: how much of x and of its mirror is in y."""
    a, b = np.linalg.lstsq(np.c_[_own_filter(x, shape), _own_filter(np.conj(x), shape)], y, rcond=None)[0]
    return b / np.conj(a)


def _measured_mirror(x, y, shape="flat"):
    """(q_gain, iq_phase_deg) of y against its clean copy x."""
    rho = _measured_rho(x, y, shape)
    r = (1 - rho) / (1 + rho)
    return abs(r), -np.degrees(np.angle(r))


def _rho(q_gain, phase):
    """Member 1's mirror ratio: rho = (1 - b) / (1 + b), b = q_gain e^(-j phi)."""
    b = q_gain * np.exp(-1j * np.radians(phase))
    return (1 - b) / (1 + b)


def _db(y, x):
    return 10 * np.log10(np.mean(np.abs(y) ** 2) / np.mean(np.abs(x) ** 2))


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("msg_type", list(MsgType))
@pytest.mark.parametrize("q_gain,phase", MIRRORS)
def test_measured_mirror_equals_the_set_values(msg_type, q_gain, phase, shape):
    x = _message(msg_type)
    y = apply_receiver_flaws(x, _flaws(q_gain, phase, shape), FS)
    got_gain, got_phase = _measured_mirror(x, y, shape)
    assert abs(got_gain - q_gain) < 0.001
    assert abs(got_phase - phase) < 0.05                     # sign included
    want = _rho(q_gain, phase)                               # one complex number, limit follows its size
    assert abs(_measured_rho(x, y, shape) - want) <= max(0.1 * abs(want), 0.0005)


def _reference_iq_imbalance(x, q_gain, iq_phase_deg):
    """COPY of Member 1's testsignals.apply_iq_imbalance (PR 36) until PR 36 is in phaseA."""
    phi = np.radians(iq_phase_deg)
    i, q = x.real, x.imag
    return (i + 1j * q_gain * (q * np.cos(phi) + i * np.sin(phi))).astype(np.complex64)


@pytest.mark.parametrize("msg_type", list(MsgType))
@pytest.mark.parametrize("q_gain,phase", MIRRORS)
def test_without_a_filter_the_output_equals_member_1s_formula(msg_type, q_gain, phase):
    x = _message(msg_type)
    flaws = {"q_gain": q_gain, "iq_phase_deg": phase, "dummy": True}
    diff = np.abs(apply_receiver_flaws(x, flaws, FS).astype(complex) - _reference_iq_imbalance(x, q_gain, phase))
    assert diff.max() <= 1e-6 * np.abs(x).max()


def _predicted_db(x, q_gain, phase, shape):
    """Loudness change predicted from the filter over the message's spectrum and the mirror's own power."""
    n = 4 * len(x)
    X2 = np.abs(np.fft.fft(x.astype(complex), n)) ** 2
    f = np.fft.fftfreq(n, 1 / FS) / 1e6
    H2 = 10 ** ((np.interp(f, MHZ, SHAPES[shape]) - np.interp(0, MHZ, SHAPES[shape])) / 10)
    phi = np.radians(phase)
    k1, k2 = abs((1 + q_gain * np.exp(1j * phi)) / 2) ** 2, abs((1 - q_gain * np.exp(-1j * phi)) / 2) ** 2
    return 10 * np.log10(np.sum(H2 * (k1 * X2 + k2 * X2[(-np.arange(n)) % n])) / np.sum(X2))


@pytest.mark.parametrize("shape", ["flat", "steep"])
@pytest.mark.parametrize("msg_type", list(MsgType))
@pytest.mark.parametrize("q_gain,phase", [(0.99, 1.5), (1.01, 0.5), (0.994, 0.53)])
def test_the_loudness_change_is_the_predicted_one(msg_type, q_gain, phase, shape):
    x = _message(msg_type)
    y = apply_receiver_flaws(x, _flaws(q_gain, phase, shape), FS)
    assert _db(y, x) == pytest.approx(_predicted_db(x, q_gain, phase, shape), abs=0.05)


@pytest.mark.parametrize("key", ["q_gain", "iq_phase_deg"])
def test_a_measurement_file_with_a_null_mirror_value_stops_the_chain(tmp_path, key):
    from swarmrf.noise_model import model_file_name
    own = {**load_measurements(os.path.join(ROOT, "configs", "realism", "dummy"), "ANY"),
           **_flaws(1.0, 0.0, "steep"), "dummy": False, key: None}
    (tmp_path / model_file_name("AIR_0010_00")).write_text(json.dumps(own))
    cfg = Config(apply_receiver_flaws=True, receiver_flaws_dir=str(tmp_path))
    chain = MessageChain(cfg, FS, flaws=load_measurements(str(tmp_path), "AIR_0010_00"))
    with pytest.raises(ValueError, match=key):
        chain.apply(_message(MsgType.ACK), 1)


def test_the_mirror_lands_at_the_opposite_frequency_with_the_expected_strength():
    n = 12_000
    tone = np.exp(2j * np.pi * 5e6 * np.arange(n) / FS)
    q_gain, phi = 0.98, np.radians(2.0)
    power = np.abs(np.fft.fft(apply_receiver_flaws(tone, _flaws(0.98, 2.0), FS))) ** 2
    k = round(5e6 * n / FS)
    want = abs(1 - q_gain * np.exp(-1j * phi)) ** 2 / abs(1 + q_gain * np.exp(1j * phi)) ** 2
    assert 10 * np.log10(power[-k] / power[k]) == pytest.approx(10 * np.log10(want), abs=0.1)


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("f_mhz", [0, 2, -2, 5, -5, 10, -10, 20, -20, 25, -25])
def test_every_tone_drops_as_the_recipe_says_relative_to_the_centre(f_mhz, shape):
    tone = np.exp(2j * np.pi * f_mhz * 1e6 * np.arange(12_000) / FS)
    y = apply_receiver_flaws(tone, _flaws(shape=shape), FS)
    want = np.interp(f_mhz, MHZ, SHAPES[shape]) - np.interp(0, MHZ, SHAPES[shape])
    assert _db(y[3000:9000], tone[3000:9000]) == pytest.approx(want, abs=0.1)


@pytest.mark.parametrize("msg_type", list(MsgType))
@pytest.mark.parametrize("q_gain,phase", [(0.99, 1.5), (1.01, 0.5), (0.994, 0.53)])
def test_loudness_length_and_type_are_kept(msg_type, q_gain, phase):
    x = _message(msg_type)
    y = apply_receiver_flaws(x, _flaws(q_gain, phase, "steep"), FS)
    assert abs(_db(y, x)) < 0.2
    assert y.dtype == np.complex64 and len(y) == len(x)


def test_a_perfect_receiver_changes_nothing():
    x = _message(MsgType.ACK)
    assert np.allclose(apply_receiver_flaws(x, _flaws(), FS), x, atol=1e-6)


def test_step_off_returns_the_same_object():
    x = _message(MsgType.ACK)
    assert apply_receiver_flaws(x, None) is x
    assert apply_receiver_flaws(x, None, FS) is x


@pytest.mark.parametrize("key", ["q_gain", "iq_phase_deg"])
@pytest.mark.parametrize("bad", ["missing", None, float("nan"), float("inf"), "1.0"])
def test_a_missing_or_empty_mirror_value_stops(key, bad):
    flaws = _flaws(0.99, 1.0)
    if bad == "missing":
        del flaws[key]
    else:
        flaws[key] = bad
    with pytest.raises(ValueError, match=key):
        apply_receiver_flaws(_message(MsgType.ACK), flaws, FS)


@pytest.mark.parametrize("q_gain", [0.0, -1.0])
def test_an_impossible_gain_stops(q_gain):
    with pytest.raises(ValueError, match="q_gain"):
        apply_receiver_flaws(_message(MsgType.ACK), _flaws(q_gain), FS)


@pytest.mark.parametrize("change", [
    {"filter_shape_db": None}, {"filter_shape_mhz": None}, {"filter_shape_db": [0.0, 1.0]},
    {"filter_shape_db": [float("nan")] * 64}, {"filter_shape_db": [None] * 64},
    {"filter_shape_mhz": MHZ[::-1].tolist()}, {"filter_shape_mhz": (MHZ + 100).tolist()},
])
def test_a_missing_or_broken_filter_shape_stops(change):
    with pytest.raises(ValueError, match="filter_shape|filter shape"):
        apply_receiver_flaws(_message(MsgType.ACK), {**_flaws(), **change}, FS)


def test_a_filter_without_a_sample_rate_stops():
    with pytest.raises(ValueError, match="sample rate"):
        apply_receiver_flaws(_message(MsgType.ACK), _flaws())


def test_only_a_dummy_file_may_leave_the_filter_shape_out():
    dummy = load_measurements(os.path.join(ROOT, "configs", "realism", "dummy"), "ANY")
    x = _message(MsgType.ACK)
    assert np.allclose(apply_receiver_flaws(x, dummy, FS), x, atol=1e-6)     # a perfect receiver: no mirror
    with pytest.raises(ValueError, match="filter_shape"):
        apply_receiver_flaws(x, {**dummy, "dummy": False}, FS)


def test_the_chain_applies_the_flaws_only_when_switched_on():
    x = _message(MsgType.BEACON)
    flaws = _flaws(0.98, 2.0, "steep")
    off, _ = MessageChain(Config(), FS, flaws=flaws).apply(x, 1)
    cfg = Config(apply_receiver_flaws=True, receiver_flaws_dir="any")
    on, _ = MessageChain(cfg, FS, flaws=flaws).apply(x, 1)
    assert np.array_equal(off, x)
    got_gain, got_phase = _measured_mirror(x, on, "steep")
    assert abs(got_gain - 0.98) < 0.001 and abs(got_phase - 2.0) < 0.05


def test_the_step_switched_on_without_measurement_files_is_refused():
    with pytest.raises(ValueError, match="receiver_flaws_dir"):
        Config(apply_receiver_flaws=True)


def test_the_pipeline_uses_recording_a_s_flaws(tmp_path, monkeypatch):
    """A small demo build: every message gets the values of the pair's first recording."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    from swarmrf import assembly
    from swarmrf.cli import DEMO_SPS
    from swarmrf.io import read_catalog
    from swarmrf.noise_model import model_file_name, recording_model_names

    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))
    folder = tmp_path / "flaws"
    folder.mkdir()
    base = load_measurements(os.path.join(ROOT, "configs", "realism", "dummy"), "ANY")
    for k, name in enumerate(recording_model_names(read_catalog(catalog))):
        own = {**base, **_flaws(0.98 + 0.005 * k, 1.0), "dummy": False}
        (folder / model_file_name(name)).write_text(json.dumps(own))

    used, pairs = [], []
    real_chain, real_load = assembly.MessageChain, assembly.load_measurements

    def chain(*args, **kw):
        used.append(kw["flaws"]["q_gain"])
        return real_chain(*args, **kw)

    def load(path, name):
        m = real_load(path, name)
        pairs.append(m["q_gain"])
        return m

    monkeypatch.setattr(assembly, "MessageChain", chain)
    monkeypatch.setattr(assembly, "load_measurements", load)
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, apply_receiver_flaws=True,
                 receiver_flaws_dir=str(folder))
    labels, _, _ = assembly.run_batch(catalog, cfg, str(tmp_path / "iq"), max_pairs=2)
    assert labels["interdrone_present"].any()
    assert used == pairs[::2]                                # A is loaded first, then B
    assert all(a != b for a, b in zip(pairs[::2], pairs[1::2]))

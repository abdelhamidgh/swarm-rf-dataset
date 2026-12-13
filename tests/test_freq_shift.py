"""A3 frequency shift: known-truth tests (V1a, see docs/validation/A3_freq_shift.md)."""
import random

import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.protocol.messages import MsgType, make_random_message
from swarmrf.realism import MessageChain
from swarmrf.realism.transmit import apply_freq_shift
from swarmrf.synthesis import _qpsk_shape

FS = 60e6


def _message(msg_type, seed=0):
    cfg = Config()
    bits = make_random_message(msg_type, random.Random(seed), 1, 2, 0).build_on_air_bits()
    return _qpsk_shape(np.array([int(b) for b in bits]), cfg.sps, cfg.rrc_beta).astype(np.complex64)


def _measure(x, y, fs=FS):
    """(shift_hz, start_phase) of y against its clean copy x: line through the phase difference."""
    keep = np.abs(x) > 0.3 * np.sqrt(np.mean(np.abs(x) ** 2))
    n = np.flatnonzero(keep)
    slope, phase = np.polyfit(n / fs, np.unwrap(np.angle(y[keep] * np.conj(x[keep]))), 1)
    return slope / (2 * np.pi), phase


SIGNALS = {"tone": lambda: np.exp(2j * np.pi * 1e5 * np.arange(12_000) / FS).astype(np.complex64),
           **{mt.value: (lambda mt=mt: _message(mt)) for mt in MsgType}}


@pytest.mark.parametrize("name", list(SIGNALS))
@pytest.mark.parametrize("shift", [100.0, -100.0, 1000.0, -1000.0, 24375.0, -24375.0, 48750.0, -48750.0])
def test_measured_shift_and_phase_equal_the_set_values(name, shift):
    x = SIGNALS[name]()
    y = apply_freq_shift(x, FS, shift, 2.0)
    got, phase = _measure(x, y)
    assert abs(got - shift) < min(1.0, 0.01 * abs(shift))        # sign included
    assert abs(np.angle(np.exp(1j * (phase - 2.0)))) < 1e-3


def test_only_the_phase_changes():
    x = _message(MsgType.TASK_ASSIGN)
    y = apply_freq_shift(x, FS, -31_234.5, 1.0)
    assert y.dtype == np.complex64 and len(y) == len(x)
    assert np.max(np.abs(np.abs(y) - np.abs(x))) < 1e-6


def test_no_shift_and_no_phase_returns_the_same_object():
    x = _message(MsgType.ACK)
    assert apply_freq_shift(x, FS, 0) is x
    assert not np.array_equal(apply_freq_shift(x, FS, 0, 1.0), x)     # phase alone is applied


def test_each_drone_keeps_one_offset_and_every_message_gets_a_new_phase():
    cfg = Config(freq_shift_ppm=20.0)
    chain = MessageChain(cfg, FS, rng=np.random.default_rng(3))
    x = _message(MsgType.BEACON)
    logs = {src: [chain.apply(x, src)[1] for _ in range(5)] for src in (1, 2, 255)}
    offsets = {src: {r["freq_shift_hz"] for r in rows} for src, rows in logs.items()}
    assert all(len(v) == 1 for v in offsets.values())
    assert len(set.union(*offsets.values())) == 3
    assert all(abs(next(iter(v))) <= 20e-6 * cfg.fc_hz for v in offsets.values())
    phases = [r["start_phase_rad"] for rows in logs.values() for r in rows]
    assert len(set(phases)) == 15 and all(0 <= p < 2 * np.pi for p in phases)


def _log(order, seed=7):
    """What each sender logs when messages are sent in this order."""
    chain = MessageChain(Config(freq_shift_ppm=20.0), FS, rng=np.random.default_rng(seed))
    x = _message(MsgType.BEACON)
    out = {}
    for src in order:
        info = chain.apply(x, src)[1]
        out.setdefault(src, []).append((info["freq_shift_hz"], info["start_phase_rad"]))
    return out


def test_a_sender_does_not_depend_on_the_other_senders_messages():
    alone = _log([2, 2])[2]
    assert _log([1, 2, 2])[2] == alone                   # drone 1 sent 1 message first
    assert _log([1, 1, 2, 2])[2] == alone                # ... or 2
    assert _log([2, 255, 1, 1, 2])[2] == alone           # ... or others in between
    assert _log([1, 2])[1][0][0] != alone[0][0]          # different senders, different offsets
    assert _log([2, 2], seed=8)[2] != alone              # another pair, another offset


@pytest.mark.parametrize("ppm", [-20.0, 48750.0])
def test_a_negative_ppm_or_a_value_in_hz_is_refused(ppm):
    with pytest.raises(ValueError, match="parts per million"):
        Config(freq_shift_ppm=ppm)


def test_the_chain_applies_exactly_what_it_logs():
    chain = MessageChain(Config(freq_shift_ppm=20.0), FS, rng=np.random.default_rng(4))
    x = _message(MsgType.POSITION_REPORT)
    y, info = chain.apply(x, 1)
    got, phase = _measure(x, y)
    assert got == pytest.approx(info["freq_shift_hz"], abs=1.0)
    assert abs(np.angle(np.exp(1j * (phase - info["start_phase_rad"])))) < 1e-3

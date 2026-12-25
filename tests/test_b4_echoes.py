"""B4 echoes: known-truth tests (V1, docs/validation/B4_echoes.md; the frozen run is
scripts/validate_echoes.py)."""
import os
import sys

import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.realism import MessageChain
from swarmrf.scenario import ScenarioChannel
from swarmrf.scenario.fading import apply_echoes, delay_spread, echo_taps

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import validate_echoes as ve  # noqa: E402

FS = 60e6


def _cfg(**kw):
    return Config(**{"echoes": "taps", **kw})


@pytest.mark.parametrize("ds", [10.0, 50.0, 150.0])
@pytest.mark.parametrize("k", [7.0, 15.0])
def test_taps_total_power_direct_share_and_delay_spread(ds, k):
    rng = np.random.default_rng(1)
    for _ in range(200):
        taps = echo_taps(_cfg(echo_delay_spread_ns=ds, rician_k_db=k), rng, FS)
        d, g = np.array([t[0] for t in taps]), np.array([t[1] for t in taps])
        p = np.abs(g) ** 2
        assert abs(p.sum() - 1) < 1e-9
        assert d[0] == 0 and np.all(np.diff(d) > 0) and np.all(np.diff(p) < 0)
        assert 10 * np.log10(p[0] / p[1:].sum()) == pytest.approx(k, abs=1e-9)
        assert delay_spread(d, g) / FS * 1e9 == pytest.approx(ds, rel=1e-9)


def test_delay_spread_by_hand():
    # two paths of equal power, 2 apart: the spread is 1
    assert delay_spread([0.0, 2.0], [1.0, 1j]) == pytest.approx(1.0)


@pytest.mark.parametrize("ds", [10.0, 50.0])
def test_delay_spread_comes_back_blind_and_off_fails(ds):
    rng = np.random.default_rng(2)
    for name, x in ve.messages(np.random.default_rng(3)).items():
        got = ve.measured_spread_ns(x, ve.through(x, echo_taps(_cfg(echo_delay_spread_ns=ds), rng, FS)))
        assert ve.spread_ok(got, ds), (name, got)
        assert not ve.spread_ok(ve.measured_spread_ns(x, ve.through(x, None)), ds)


@pytest.mark.parametrize("delay", [0.3, 0.5, 2.7])
def test_single_fractional_delay(delay):
    for x in ve.messages(np.random.default_rng(4)).values():
        assert abs(ve.measured_delay(x, ve.through(x, [(delay, 1.0)])) - delay) < 0.05


def test_no_echo_changes_nothing():
    x = next(iter(ve.messages(np.random.default_rng(5)).values()))
    y = apply_echoes(x, [(0.0, 1.0)], FS)
    assert y.dtype == x.dtype and len(y) == len(x) and np.max(np.abs(y - x)) < 1e-6
    assert apply_echoes(x, None, FS) is x


def test_every_message_keeps_its_own_power():
    rng = np.random.default_rng(6)
    msgs = list(ve.messages(np.random.default_rng(7)).values())
    for i in range(100):
        x = msgs[i % len(msgs)]
        y = apply_echoes(x, echo_taps(_cfg(rician_k_db=7.0, echo_delay_spread_ns=150.0), rng, FS), FS)
        assert abs(ve.power_db(y) - ve.power_db(x)) < 1e-4


def test_impossible_taps_are_refused():
    x = np.ones(100, np.complex64)
    for bad in ([], [(-1.0, 1.0)], [(np.nan, 1.0)], [(0.0, 1.0), (0.0, -1.0)]):
        with pytest.raises(ValueError):
            apply_echoes(x, bad, FS)
    with pytest.raises(ValueError):
        apply_echoes(np.zeros(100, np.complex64), [(0.0, 1.0)], FS)


@pytest.mark.parametrize("ns", [0.0, -5.0, 5000.0])
def test_bad_delay_spread_is_refused(ns):
    with pytest.raises(ValueError):
        Config(echo_delay_spread_ns=ns)


def test_echoes_change_only_the_shape_in_the_chain():
    x = next(iter(ve.messages(np.random.default_rng(8)).values()))

    def run(**kw):
        cfg = Config(msg_power=2.0, freq_shift_ppm=20.0, fading="off", **kw)
        chain = MessageChain(cfg, FS, rng=np.random.default_rng(9),
                             channel=ScenarioChannel(cfg, FS, rng=np.random.default_rng(10)))
        return [chain.apply(x, src, dst_id=3 - src, start=0) for src in (1, 2, 1)]

    for (a, ia), (b, ib) in zip(run(), run(echoes="taps")):
        assert ia == ib                                          # SNR, frequency offset, phase
        assert not np.array_equal(a, b)
        assert abs(ve.power_db(a) - ve.power_db(b)) < 1e-3

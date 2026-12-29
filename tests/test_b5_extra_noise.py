"""B5 extra noise: known-truth tests (docs/validation/B5_extra_noise.md; the frozen run on real
recordings is scripts/validate_extra_noise.py)."""
import os
import sys

import numpy as np
import pytest

from swarmrf import assembly
from swarmrf.config import Config
from swarmrf.realism.converter import load_converter, round_whole
from swarmrf.realism.params import load_measurements
from swarmrf.realism.receiver import quantize
from swarmrf.scenario import extra_noise
from swarmrf.scenario.extra_noise import raise_floor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import validate_extra_noise as ve  # noqa: E402

FS = 60e6
DIS = load_measurements(ve.MEASURED, "DIS_0010_00")


def _codes(conv, n, sd, rng):
    """A smooth normal signal of `sd` codes, and the recording the receiver would make of it."""
    smooth = [c.noise_mean + sd * rng.standard_normal(n) for c in conv.ch.values()]
    return smooth, conv.from_codes(*[c.code_of(s) for c, s in zip(conv.ch.values(), smooth)])


@pytest.mark.parametrize("kind", ["fitted", "awgn"])
@pytest.mark.parametrize("rise", [1.0, 3.0, 10.0])
def test_floor_rises_by_the_set_amount(kind, rise):
    rng = np.random.default_rng(1)
    x = raise_floor(np.zeros(2_000_000, np.complex64), 3.0, 0.2, kind, rng, model=DIS)
    floor = float(np.mean(np.abs(x) ** 2))                       # 0.2 x (10^0.3 - 1)
    assert floor == pytest.approx(0.2 * (10 ** 0.3 - 1), rel=0.01)
    y = raise_floor(x, rise, floor, kind, rng, model=DIS)
    assert ve.db(np.mean(np.abs(y) ** 2), floor) == pytest.approx(rise, abs=0.05)


def test_fitted_noise_has_the_measured_shape_and_white_noise_fails():
    err = {t: np.max(np.abs(ve.shape_error_db(raise_floor(
        np.zeros(8_000_000, np.complex64), 3.0, 1.0, t, np.random.default_rng(2), model=DIS), DIS)))
        for t in ("fitted", "awgn")}
    assert err["fitted"] < ve.SHAPE_TOL_DB < err["awgn"]


def test_no_seam_between_chunks(monkeypatch):
    x = np.zeros(50_000, np.complex64)
    whole = raise_floor(x, 3.0, 1.0, "fitted", np.random.default_rng(3), model=DIS)
    monkeypatch.setattr(extra_noise, "NOISE_CHUNK", 7_000)
    parts = raise_floor(x, 3.0, 1.0, "fitted", np.random.default_rng(3), model=DIS)
    assert np.max(np.abs(whole - parts)) < 1e-4


def test_zero_rise_returns_the_input_and_the_input_is_never_changed():
    x = np.ones(3000, np.complex64)
    assert raise_floor(x, 0.0, None, "fitted", None) is x
    raise_floor(x, 3.0, 1.0, "awgn", np.random.default_rng(0))
    assert np.all(x == 1)


@pytest.mark.parametrize("kw", [{"floor_power": None}, {"floor_power": 0.0}, {"floor_power": float("nan")},
                                {"rise_db": -1.0}, {"rise_db": float("nan")}, {"noise_type": "pink"},
                                {"model": None}, {"model": {"filter_shape_mhz": [], "filter_shape_db": []}}])
def test_impossible_inputs_are_refused(kw):
    args = {"rise_db": 3.0, "floor_power": 1.0, "noise_type": "fitted", "model": DIS,
            "rng": np.random.default_rng(0), **kw}
    with pytest.raises(ValueError):
        raise_floor(np.zeros(10, np.complex64), **args)


# --- rounding the whole stream ------------------------------------------------------------------
@pytest.mark.parametrize("name", ["MIN_0010_00", "AIR_0010_01"])
@pytest.mark.parametrize("rise", [1.0, 3.0])
def test_rounded_floor_rise_follows_the_code_table(name, rise):
    conv, rng = load_converter(ve.CONVERTER, name), np.random.default_rng(4)
    n, u = 2_000_000, float(conv.scale) * float(conv.std)
    k = [c.code_of(c.noise_mean + c.noise_sd * rng.standard_normal(n)) for c in conv.ch.values()]
    before = conv.from_codes(*k)
    floor = sum(v.var() for v in k) / u ** 2
    noisy = raise_floor(before, rise, floor, "awgn", rng)
    out = quantize(noisy, 12, conv, before=before, rng=rng, whole=True)
    assert ve.db(np.var(out), np.var(before)) == pytest.approx(ve.predicted_rise_db(conv, rise), abs=0.03)
    for c, v in zip(conv.ch.values(), conv.to_codes(out)):       # on the codes the receiver uses
        assert np.max(np.abs(v - np.round(v))) < 0.01
        assert not np.isin(np.round(v), list(c.empty)).any()


def test_code_use_inside_bursts_matches_the_receiver_and_the_quiet_guess_fails():
    d = ve.burst_distance(load_converter(ve.CONVERTER, "MIN_0010_00"), 40.0, 3, np.random.default_rng(5), n=1_000_000)
    assert max(d["local"].values()) <= ve.TV_MAX < d["quiet"]["i"]


def test_nothing_added_gives_back_the_same_codes_in_quiet_and_in_bursts():
    conv, rng = load_converter(ve.CONVERTER, "MAV_0010_00"), np.random.default_rng(6)
    before = np.concatenate([_codes(conv, 300_000, sd, rng)[1] for sd in (1.1, 60.0, 1.1)])
    out = round_whole(before + np.complex64(0), before, conv, rng)       # nothing added: same codes
    assert np.array_equal(out, before)


def test_background_at_the_limits_stays_there():
    conv = load_converter(ve.CONVERTER, "AIR_0010_00")
    lo, hi = conv.ch["i"].rails
    before = conv.from_codes(np.tile([lo, hi, 0, 5], 5000), np.zeros(20_000))
    out = round_whole(before + np.complex64(0.3), before, conv, np.random.default_rng(7))
    k = np.round(conv.to_codes(out)[0]).reshape(-1, 4)
    assert np.all(k[:, 0] == lo) and np.all(k[:, 1] == hi) and np.all(k[:, 2] > 0)


def test_a_background_off_the_codes_is_refused():
    conv, rng = load_converter(ve.CONVERTER, "MIN_0010_00"), np.random.default_rng(8)
    x = (rng.standard_normal(5000) + 1j * rng.standard_normal(5000)).astype(np.complex64)
    with pytest.raises(ValueError, match="codes"):
        round_whole(x, x, conv, rng)


# --- settings and wiring ------------------------------------------------------------------------
def test_settings():
    ok = {"extra_noise_db": 3.0, "receiver_flaws_dir": ve.MEASURED, "background_mode": "one_real"}
    Config(**ok)
    Config(**ok, adc_bits=12, adc_converter_dir=ve.CONVERTER)            # allowed now
    for bad in ({"receiver_flaws_dir": ""}, {"background_mode": "zero"}):
        with pytest.raises(ValueError, match="extra_noise_db"):
            Config(**{**ok, **bad})


def test_run_batch_adds_the_noise_and_changes_no_message(tmp_path, monkeypatch):
    import make_demo_corpus
    cat = make_demo_corpus.build(str(tmp_path / "corpus"))
    calls = []
    real = assembly.raise_floor

    def spy(iq, *a, **kw):
        out = real(iq, *a, **kw)
        calls.append((float(a[1]), kw["model"], ve.db(np.mean(np.abs(out - iq) ** 2), a[1])))
        return out
    monkeypatch.setattr(assembly, "raise_floor", spy)
    base = dict(fs_hz=make_demo_corpus.FS, sps=2, background_mode="one_real", snr_mode="floor",
                receiver_flaws_dir=os.path.join(ROOT, "configs", "realism", "dummy"))
    l0, i0, _ = assembly.run_batch(cat, Config(**base), str(tmp_path / "off"), max_pairs=1)
    assert not calls
    l1, i1, _ = assembly.run_batch(cat, Config(**base, extra_noise_db=3.0, extra_noise_type="awgn"),
                                   str(tmp_path / "on"), max_pairs=1)
    assert len(calls) == 1 and calls[0][1] is not None
    assert calls[0][2] == pytest.approx(10 * np.log10(10 ** 0.3 - 1), abs=0.05)
    assert l0.equals(l1) and i0.equals(i1)                               # labels, messages, places, SNR
    a, b = (np.load(tmp_path / d / (l0["id"][0] + ".npy")) for d in ("off", "on"))
    assert not np.array_equal(a, b)

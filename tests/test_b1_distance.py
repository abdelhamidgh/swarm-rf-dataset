"""B1 distance (Member 3): V1 known-truth tests (docs/validation/B1_distance.md, V1a-V1c).

The expected values are computed by hand from the published formulas (not with our code).
"""
import numpy as np
import pytest
from scipy import stats

from swarmrf.config import Config
from swarmrf.realism import MessageChain
from swarmrf.scenario import ScenarioChannel, geometry, pathloss

FC = 2.4375e9


# --- V1a geometry -----------------------------------------------------------------------------
def test_v1a_positions_follow_the_ranges():
    cfg = Config()
    pos = geometry.draw_positions(cfg, np.random.default_rng(7), range(10_000))
    p = np.array(list(pos.values()))
    r, z = np.hypot(p[:, 0], p[:, 1]), p[:, 2]
    phi = np.arctan2(p[:, 1], p[:, 0]) % (2 * np.pi)
    for v, (lo, hi) in ((r, cfg.drone_horizontal_m), (z, cfg.drone_altitude_m), (phi, (0, 2 * np.pi))):
        assert v.min() >= lo and v.max() <= hi
        assert abs(v.mean() - (lo + hi) / 2) <= 0.01 * (lo + hi) / 2
        assert stats.kstest((v - lo) / (hi - lo), "uniform").pvalue > 0.01


def test_positions_are_drawn_once_per_node():
    ch = ScenarioChannel(Config(distance_model="free_space"), 60e6, np.random.default_rng(1))
    assert np.array_equal(ch.position(3), ch.position(3))
    assert not np.array_equal(ch.position(3), ch.position(4))
    other = ScenarioChannel(Config(distance_model="free_space"), 60e6, np.random.default_rng(1))
    assert np.array_equal(other.position(4), ch.position(4))    # asked in another order: same place


# --- V1b formulas: hand values --------------------------------------------------------------
@pytest.mark.parametrize("d,want", [(10, 60.1867), (57.55, 75.3876), (100, 80.1867), (513.85, 94.4034)])
def test_v1b_free_space(d, want):
    assert pathloss.path_loss_db(d, FC, "free_space") == pytest.approx(want, abs=0.01)


@pytest.mark.parametrize("d,h,want", [(100, 60, 81.5793), (300, 30, 92.7976), (500, 120, 94.5851)])
def test_v1b_tr36777_rma(d, h, want):
    assert pathloss.path_loss_db(d, FC, "tr36777_rma", h, 1.5) == pytest.approx(want, abs=0.01)


@pytest.mark.parametrize("d,want", [(100, 79.7389), (300, 90.2356)])
def test_v1b_tr36777_uma(d, want):
    assert pathloss.path_loss_db(d, FC, "tr36777_uma", 60, 1.5) == pytest.approx(want, abs=0.01)


def test_v1b_ground_values_itu_p2040():
    eps, sigma = pathloss.ground_medium_dry(FC)
    assert eps == pytest.approx(15 * 2.4375 ** -0.1, rel=1e-9) and eps == pytest.approx(13.72, abs=0.01)
    assert sigma == pytest.approx(0.1495, abs=0.001)


def test_v1b_fresnel_limits():
    # grazing -> -1; normal incidence -> (eps - sqrt(eps)) / (eps + sqrt(eps)) for vertical polarisation
    assert pathloss.fresnel_vertical(1e-6, FC, 15.0, 0.0) == pytest.approx(-1, abs=1e-4)
    eps = 15.0
    assert pathloss.fresnel_vertical(np.pi / 2, FC, eps, 0.0).real == pytest.approx(
        (eps - np.sqrt(eps)) / (eps + np.sqrt(eps)), abs=1e-9)


def test_v1b_two_ray_far_away_is_plane_earth():
    # beyond the breakpoint 4 ht hr / lambda the two-ray loss -> 40 log d - 20 log(ht hr)
    ht, hr = 30.0, 1.5
    for d in (40e3, 80e3):
        want = 40 * np.log10(d) - 20 * np.log10(ht * hr)
        assert pathloss.path_loss_db(d, FC, "two_ray", ht, hr) == pytest.approx(want, abs=0.5)


def test_v1b_two_ray_near_is_free_space_within_the_ripple():
    # inside the breakpoint |1 + Gamma ...| is between 1 - |Gamma| and 1 + |Gamma| <= 2: <= +6 dB gain
    d = np.linspace(60, 500, 400)
    diff = pathloss.path_loss_db(d, FC, "two_ray", 60.0, 1.5) - pathloss.path_loss_db(d, FC, "free_space")
    assert diff.min() >= -6.03 and abs(np.median(diff)) < 2.0


# --- V1c slope --------------------------------------------------------------------------------
def _slope(model, h):
    d = np.geomspace(57.6, 513.9, 200)
    pl = pathloss.path_loss_db(d, FC, model, h, 1.5)
    return np.polyfit(10 * np.log10(d), pl, 1)[0]


@pytest.mark.parametrize("model,h,n", [("free_space", 60, 2.00), ("tr36777_uma", 60, 2.20),
                                       ("tr36777_rma", 30, 2.39 - 0.18 * np.log10(30)),
                                       ("tr36777_rma", 120, 2.39 - 0.18 * np.log10(120)),
                                       ("tr36777_rma", 300, 2.00)])
def test_v1c_path_loss_exponent(model, h, n):
    assert _slope(model, h) == pytest.approx(n, abs=0.01)


# --- the SNR offset and the chain -------------------------------------------------------------
def test_reference_drone_gets_exactly_msg_snr():
    for model in ("free_space", "two_ray", "tr36777_rma", "tr36777_uma"):
        cfg = Config(distance_model=model)
        assert pathloss.snr_offset_db(cfg.ref_distance_m, cfg, cfg.ref_altitude_m) == pytest.approx(0, abs=1e-9)


def test_far_drone_is_quieter_by_the_free_space_difference():
    cfg = Config(distance_model="free_space")
    assert pathloss.snr_offset_db(500.0, cfg, 60.0) == pytest.approx(-20 * np.log10(5), abs=1e-6)


def test_channel_puts_the_distance_into_the_message_snr():
    cfg = Config(distance_model="free_space", msg_power=1.0)
    ch = ScenarioChannel(cfg, 60e6, np.random.default_rng(3))
    out = ch.for_message(1, 2, 0)
    d = geometry.distance(ch.position(1), geometry.receiver_position(cfg))
    assert out["info"]["distance_m"] == pytest.approx(d)
    assert out["snr_extra_db"] == pytest.approx(-20 * np.log10(d / 100.0), abs=1e-6)
    pkt = np.exp(1j * np.linspace(0, 50, 2000))
    y, _ = MessageChain(cfg, 60e6, channel=ch).apply(pkt, 1, dst_id=2, start=0)
    assert np.isfinite(y).all()


@pytest.mark.parametrize("kw", [{"drone_altitude_m": (120.0, 30.0)}, {"drone_horizontal_m": (-1.0, 10.0)},
                                {"drone_altitude_m": (1.0, 50.0)}, {"ref_distance_m": 20.0},
                                {"distance_model": "two_ray", "fading": "rician"},
                                {"distance_model": "two_ray", "echoes": "two_ray"},
                                {"distance_model": "tr38901_uma"}])
def test_bad_b1_settings_are_refused(kw):
    with pytest.raises(ValueError):
        Config(**kw)

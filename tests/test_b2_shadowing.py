"""B2 shadowing (Member 3): V1 known-truth tests (docs/validation/B2_shadowing.md, V1a-V1d)."""
import numpy as np
import pytest
from scipy import stats

from swarmrf.config import Config
from swarmrf.scenario import ScenarioChannel
from swarmrf.scenario.shadowing import ShadowProcess, sigma_db


def _proc(seed=0, **kw):
    return ShadowProcess(Config(**kw), np.random.default_rng(seed))


# --- V1a spread ---------------------------------------------------------------------------------
def test_v1a_spread_mean_and_shape():
    p = _proc(shadow_sigma_db=4.0)
    s = np.array([p.shadow_db((k, "rx"), 0.0) for k in range(20_000)])
    assert abs(s.std(ddof=1) / 4.0 - 1) <= 0.03
    assert abs(s.mean()) <= 0.1
    assert stats.kstest(s / 4.0, "norm").pvalue > 0.01


# --- V1b sigma from altitude (3GPP TR 36.777 Table B-3, hand values) -----------------------------
@pytest.mark.parametrize("model,h,want", [("tr36777_rma", 30, 4.2 * np.exp(-0.138)),
                                          ("tr36777_rma", 120, 4.2 * np.exp(-0.552)),
                                          ("tr36777_uma", 60, 4.64 * np.exp(-0.396)),
                                          ("tr36777_uma", 120, 4.64 * np.exp(-0.792))])
def test_v1b_sigma_from_altitude(model, h, want):
    assert sigma_db(Config(shadow_sigma_db=1.0, shadow_model=model), h) == pytest.approx(want, abs=1e-3)


def test_v1b_ranges_quoted_in_the_rules():
    rma = [sigma_db(Config(shadow_sigma_db=1.0, shadow_model="tr36777_rma"), h) for h in (30, 120)]
    uma = [sigma_db(Config(shadow_sigma_db=1.0, shadow_model="tr36777_uma"), h) for h in (30, 120)]
    assert rma == pytest.approx([3.66, 2.42], abs=0.01) and uma == pytest.approx([3.81, 2.10], abs=0.01)


# --- V1c correlation over time, times asked in random order -------------------------------------
def test_v1c_exponential_correlation_any_order():
    tau, lags = 1.0, np.array([0.0, 0.1, 0.5, 1.0, 2.0])
    p = _proc(3, shadow_sigma_db=4.0, shadow_decorr_s=tau)
    order_rng = np.random.default_rng(9)
    vals = np.empty((4000, len(lags)))
    for k in range(4000):
        order = order_rng.permutation(len(lags))
        for j in order:
            vals[k, j] = p.shadow_db((k, "rx"), lags[j])
    for j in range(len(lags)):
        assert abs(vals[:, j].std(ddof=1) / 4.0 - 1) <= 0.05
    for j in range(1, len(lags)):
        r = np.corrcoef(vals[:, 0], vals[:, j])[0, 1]
        assert r == pytest.approx(np.exp(-lags[j] / tau), abs=0.05)


def test_v1c_same_time_same_value():
    p = _proc(shadow_sigma_db=4.0, shadow_decorr_s=1.0)
    assert p.shadow_db((1, "rx"), 0.3) == p.shadow_db((1, "rx"), 0.3)


# --- V1d constant per link per pair (default tau = 0) --------------------------------------------
def test_v1d_one_value_per_link_per_pair():
    p = _proc(shadow_sigma_db=4.0)
    v = {p.shadow_db((1, "rx"), t) for t in np.linspace(0, 2, 50)}
    assert len(v) == 1
    assert p.shadow_db((2, "rx"), 0.0) != p.shadow_db((1, "rx"), 0.0)


def test_link_values_do_not_depend_on_the_order_of_the_links():
    a, b = _proc(5, shadow_sigma_db=4.0), _proc(5, shadow_sigma_db=4.0)
    first = a.shadow_db((1, "rx"), 0.0)
    b.shadow_db((2, "rx"), 0.0)
    assert b.shadow_db((1, "rx"), 0.0) == first


def test_channel_adds_the_shadowing_to_the_snr():
    cfg = Config(shadow_sigma_db=4.0)
    ch = ScenarioChannel(cfg, 60e6, np.random.default_rng(2))
    out = ch.for_message(1, 2, 0)
    assert out["snr_extra_db"] == pytest.approx(out["info"]["shadow_db"]) and out["snr_extra_db"] != 0
    cfg2 = Config(shadow_sigma_db=1.0, shadow_model="tr36777_uma", distance_model="free_space")
    ch2 = ScenarioChannel(cfg2, 60e6, np.random.default_rng(2))
    o2 = ch2.for_message(1, 2, 0)
    assert "shadow_db" in o2["info"] and "distance_m" in o2["info"]


@pytest.mark.parametrize("kw", [{"shadow_model": "gauss"}, {"shadow_decorr_s": -1.0}])
def test_bad_b2_settings_are_refused(kw):
    with pytest.raises(ValueError):
        Config(**kw)

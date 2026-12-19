"""Phase B skeleton (Member 3): the shared interface every member builds on.

1. With the default config every Phase B layer is OFF and the result is exactly as before.
2. A layer that is switched on but not built yet stops with NotImplementedError naming its
   owner. WHEN YOU BUILD YOUR LAYER, remove it from NOT_BUILT below and add its V1 test.
3. The settings, the scenario presets and the new label columns.
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

from swarmrf.config import Config
from swarmrf.realism import MessageChain
from swarmrf.realism import measure
from swarmrf.scenario import ScenarioChannel, background, extra_noise, fading, geometry, loss, pathloss
from swarmrf.scenario.channel import channel_active
from swarmrf.scenario.presets import apply_scenario, load_scenario
from swarmrf.scenario.shadowing import ShadowProcess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PHASE_B_FIELDS = ("scenario", "background_condition", "distance_model", "ref_distance_m",
                  "drone_altitude_m", "drone_horizontal_m", "rx_height_m", "shadow_sigma_db",
                  "shadow_decorr_s", "fading", "rician_k_db", "echoes", "extra_noise_db",
                  "extra_noise_type", "loss_model")


def _pkt(n=500, seed=1):
    r = np.random.default_rng(seed)
    return (r.standard_normal(n) + 1j * r.standard_normal(n)) / np.sqrt(2)


# --- 1. default = exactly as before -------------------------------------------------------
def test_default_config_has_no_active_layer():
    assert not channel_active(Config())


def test_inactive_channel_leaves_the_chain_exactly_as_before():
    cfg = Config(msg_power=2.0)
    pkt = _pkt()
    a, ia = MessageChain(cfg, 60e6).apply(pkt, 1)
    b, ib = MessageChain(cfg, 60e6, channel=ScenarioChannel(cfg, 60e6)).apply(pkt, 1, dst_id=2, start=10)
    assert np.array_equal(a, b) and ia == ib


def test_off_values_pass_through_unchanged():
    x = _pkt()
    assert fading.apply_echoes(x, None, 60e6) is x
    assert extra_noise.raise_floor(x, 0.0, 1e-3, "awgn", None) is x
    cat = pd.DataFrame({"a": [1, 2]})
    assert background.select_background(cat, "") is cat
    assert pathloss.snr_offset_db(250.0, Config()) == 0.0
    assert ShadowProcess(Config(), None).shadow_db((1, "rx"), 0.5) == 0.0
    assert geometry.distance([0, 0, 0], [3, 4, 0]) == pytest.approx(5.0)


# --- 2. switched on but not built yet -> NotImplementedError with the owner ----------------
NOT_BUILT = {
    "draw_positions (Member 3)": lambda: geometry.draw_positions(Config(), np.random.default_rng(0), [1]),
    "path_loss_db (Member 3)": lambda: pathloss.path_loss_db(100.0, 2.4375e9, "free_space"),
    "shadow_db (Member 3)": lambda: ShadowProcess(Config(shadow_sigma_db=4.0),
                                                  np.random.default_rng(0)).shadow_db((1, "rx"), 0.0),
    "packet_error_rate (Member 3)": lambda: loss.packet_error_rate(10.0, 1000),
    "a2a_snr_db (Member 3)": lambda: loss.a2a_snr_db(50.0, Config()),
    "rician_gain (Member 2)": lambda: fading.rician_gain(10.0, np.random.default_rng(0)),
    "echo_taps (Member 2)": lambda: fading.echo_taps(Config(echoes="two_ray"), np.random.default_rng(0), 60e6),
    "apply_echoes (Member 2)": lambda: fading.apply_echoes(_pkt(), [(0, 1.0)], 60e6),
    "raise_floor (Member 2)": lambda: extra_noise.raise_floor(_pkt(), 3.0, 1e-3, "awgn", np.random.default_rng(0)),
    "select_background (Member 4)": lambda: background.select_background(pd.DataFrame(), "blue"),
    "burst_statistics (Member 1)": lambda: measure.burst_statistics(np.zeros(10), np.zeros(10, bool), 60e6),
}


@pytest.mark.parametrize("name", list(NOT_BUILT))
def test_not_built_layers_stop_and_name_their_owner(name):
    owner = name[name.index("(") + 1:-1]
    with pytest.raises(NotImplementedError, match=owner):
        NOT_BUILT[name]()


@pytest.mark.parametrize("kw,owner", [({"distance_model": "free_space"}, "Member 3"),
                                      ({"fading": "rician"}, "Member 2"),
                                      ({"shadow_sigma_db": 4.0}, "Member 3")])
def test_a_layer_switched_on_in_the_chain_is_never_skipped_silently(kw, owner):
    cfg = Config(**kw)
    chain = MessageChain(cfg, 60e6, channel=ScenarioChannel(cfg, 60e6))
    with pytest.raises(NotImplementedError, match=owner):
        chain.apply(_pkt(), 1, dst_id=2, start=0)


# --- 3. settings ----------------------------------------------------------------------------
def _norm(v):
    return tuple(v) if isinstance(v, list) else v


def test_yaml_defaults_match_config_for_the_phase_b_fields():
    yaml_cfg = Config.from_yaml(os.path.join(ROOT, "configs", "default.yaml"))
    for field in PHASE_B_FIELDS:
        assert _norm(getattr(yaml_cfg, field)) == _norm(getattr(Config(), field)), field


@pytest.mark.parametrize("kw", [{"background_condition": "rain"}, {"distance_model": "magic"},
                                {"fading": "rayleigh2"}, {"echoes": "many"},
                                {"extra_noise_type": "pink"}, {"loss_model": "always"},
                                {"shadow_sigma_db": -1.0}, {"extra_noise_db": -3.0},
                                {"ref_distance_m": 0.0},
                                {"extra_noise_db": 3.0, "adc_bits": 12},          # design point 1
                                {"loss_model": "a2a_qpsk", "traffic_mode": "per_gap"}])
def test_bad_phase_b_settings_are_refused(kw):
    with pytest.raises(ValueError):
        Config(**kw)


def test_example_scenario_loads_and_changes_nothing():
    d = load_scenario("example")
    assert d["scenario"] == "example"
    cfg = apply_scenario(Config(), "example")
    assert cfg.scenario == "example" and not channel_active(cfg)
    with pytest.raises(FileNotFoundError):
        load_scenario("no_such_scenario")


# --- new label columns on a demo build --------------------------------------------------------
@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    return make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))


@pytest.mark.parametrize("mode", ["per_gap", "simulated"])
def test_new_label_columns_with_every_layer_off(catalog, tmp_path, mode):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, traffic_mode=mode, scenario="example")
    labels, log, _ = run_batch(catalog, cfg, str(tmp_path / "iq"), max_pairs=1)
    for col in ("distance_m", "shadow_db", "fade_db", "scenario"):
        assert col in labels.columns
    present = labels["interdrone_present"]
    assert present.any()
    for col in ("distance_m", "shadow_db", "fade_db"):
        assert (labels.loc[present, col] == "off").all() and (labels.loc[~present, col] == "none").all()
    assert (labels["scenario"] == "example").all()
    assert not {"distance_m", "shadow_db", "fade_db"} & set(log.columns)

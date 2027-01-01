"""A3 rerun script (scripts/validate_freq_shift_shipped.py) on synthetic recordings: receiver noise and
bursts drawn through the real recordings' committed code tables, so no .dat file is needed."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import validate_freq_shift_shipped as rerun  # noqa: E402
from swarmrf.io import save_conditioned, write_catalog  # noqa: E402
from swarmrf.realism.converter import load_converter  # noqa: E402

FS = 60e6
NAMES = {"AIR_0010_01": "DJI_Air_2S", "DIS_0010_01": "Parrot_Disco", "MA1_0010_00": "DJI_Mavic_Pro"}


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    folder, rows, n = tmp_path_factory.mktemp("a3"), [], int(0.5 * FS)
    for k, (name, drone) in enumerate(NAMES.items()):
        rng, conv = np.random.default_rng([5, k]), load_converter(rerun.CONVERTER, name)
        mask = np.zeros(n, bool)
        for s in range(300_000 + 200_000 * k, n - 100_000, 3_000_000):       # a 1 ms burst every 50 ms
            mask[s:s + 60_000] = True
        codes = [conv.ch[c].code_of(conv.ch[c].noise_mean + rng.standard_normal(n) * np.where(mask, 10, 1)
                                    * conv.ch[c].noise_sd) for c in "iq"]
        path = str(folder / f"{name}.npz")
        save_conditioned(path, conv.from_codes(*codes).astype(np.complex64), mask,
                         {"fs_hz": 60_000_000, "fc_hz": 2.4375e9, "drone": drone, "condition": "clean",
                          "source_file": name + ".dat"})
        rows.append({"drone_model": drone, "condition": "clean", "source_file": name + ".dat",
                     "conditioned_npz_path": path, "fs_hz": 60_000_000, "fc_hz": 2.4375e9, "duration_s": n / FS,
                     "activity_fraction": float(mask.mean())})
    write_catalog(str(folder / "catalog.csv"), rows)
    return str(folder / "catalog.csv")


def test_settings_are_the_final_builds():
    cfg = rerun.config()
    assert (cfg.background_mode, cfg.snr_mode, cfg.msg_snr_db, cfg.adc_bits) == ("one_real", "floor", 20.0, 12)
    assert cfg.apply_receiver_flaws and cfg.freq_shift_ppm == 20.0 and cfg.traffic_mode == "simulated"
    assert cfg.seed == 20270101 and rerun.config("city", rerun.SHIPPED_SEED, 2).fading == "rician"


def test_estimator_known_truth():
    x = rerun.december.message(rerun.december.MsgType.BEACON, 1)
    for hz, phase in ((48_750.0, 1.0), (-12_345.6, -2.0), (0.0, 0.0)):
        y = 0.3 * rerun.december.apply_freq_shift(x, FS, hz, phase)
        got_hz, got_phase = rerun.shift_and_phase(x, y, FS)
        assert abs(got_hz - hz) < 1 and rerun.december.angle_gap(got_phase, phase) < 1e-3


def test_real_chain_is_measured_right_and_the_hooks_change_nothing(catalog):
    from swarmrf import assembly
    rows = rerun.build(catalog, rerun.config())
    assert len(rows) >= 9 and {r["pair"] for r in rows} and not any(r["burst"] for r in rows)
    assert rerun.s1(rows)["share_within_200_hz"] == 1.0
    assert rerun.s3(rows)["share_within_0.05_rad"] == 1.0
    assert rerun.s4(rows)["one_offset_per_sender"]
    _, log, _ = assembly.run_batch(catalog, rerun.config(), None)            # without our wrapper
    assert list(log[log["inserted"]]["freq_shift_hz"]) == [r["logged_hz"] for r in rows]


def test_scenario_build_is_measured(catalog):
    rows = rerun.build(catalog, rerun.config("city", rerun.SHIPPED_SEED, 2))
    res = rerun.judge_scenario(rows)
    assert res["S4_one_offset_only"]["pass"] and len({r["snr_db"] for r in rows}) > 1


@pytest.fixture(scope="module")
def everything(catalog):
    """The whole run as the script does it: every build in its own process, two side by side."""
    return rerun.run_all_checks(catalog, jobs=2)


def test_broken_versions(everything):
    res = everything["V4"]["versions"]
    assert res["b_sign_flipped"]["caught"] and res["d_new_offset_every_message"]["caught"]
    assert res["f_start_phase_logged_not_applied"]["S3"]["share_within_0.05_rad"] < 0.5
    assert res["a_step_off"]["S4"]["offset_ppm_min_max"] == pytest.approx([0, 0], abs=0.05)


def test_side_by_side_gives_the_same_numbers(catalog, everything):
    assert everything["builds"]["main"]["S1"] == rerun.s1(rerun.build(catalog, rerun.config()))
    assert everything["V4"]["real_chain_on_the_same_pairs_reported"]["S1"]["share_within_200_hz"] == 1.0
    assert everything["builds"]["main"]["S4"]["pass"] is None       # 9 offsets: too few to judge ...
    assert not everything["all_pass"]                               # ... so never a pass


def test_the_patches_are_taken_back(catalog):
    from swarmrf.realism import chain
    before = (chain.apply_freq_shift, chain.MessageChain.shift_hz, chain.MessageChain.apply)
    rerun.build_broken(catalog, "b_sign_flipped")
    assert (chain.apply_freq_shift, chain.MessageChain.shift_hz, chain.MessageChain.apply) == before

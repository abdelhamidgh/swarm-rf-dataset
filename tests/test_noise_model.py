"""Level 1 fitted background noise (Member 1): the model, the fit, the held-out
check, and the pipeline with noise_type 'fitted'."""
import io
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

from swarmrf.config import Config
from swarmrf.noise import add_noise
from swarmrf.noise_model import (FittedNoise, compare, fit_noise, generate_like,
                                 measure_noise, quiet_segments, remove_events, split_half)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FS = 60e6


def _known_model():
    f = np.fft.fftshift(np.fft.fftfreq(256))
    psd = np.where(np.abs(f) < 0.23, 1.0, 0.02) * (1 + 0.5 * np.cos(2 * np.pi * 3 * f))
    return FittedNoise(psd, q_gain=0.88, iq_phase=0.06, wobble_sigma=0.25, wobble_ms=0.06, fs_hz=FS)


@pytest.fixture(scope="module")
def pieces():
    rng = np.random.default_rng(1)
    return [_known_model().generate(300_000, 0.02, rng) for _ in range(12)]


# --- the model on its own -------------------------------------------------------
@pytest.mark.parametrize("snr_db", [10, 0, -10])
def test_power_matches_the_snr_within_0p1_db(snr_db):
    noisy = add_noise(np.zeros(3_000_000, np.complex64), snr_db, np.random.default_rng(2),
                      ref_power=1.0, model=_known_model())
    measured = 10 * np.log10(1.0 / np.mean(np.abs(noisy) ** 2))
    assert abs(measured - snr_db) < 0.1


def test_generated_noise_has_the_model_properties():
    m = _known_model()
    s = measure_noise([m.generate(3_000_000, 1.0, np.random.default_rng(3))], FS)
    assert s["q_over_i_std"] == pytest.approx(0.88, abs=0.01)
    assert s["iq_corr"] == pytest.approx(np.sin(0.06), abs=0.01)
    db = lambda p: 10 * np.log10(p)
    assert np.mean(np.abs(db(s["psd"]) - db(m.psd))) < 0.5        # same spectrum shape


def test_no_wobble_and_flat_spectrum_is_white_noise():
    m = FittedNoise(np.ones(64), fs_hz=FS)
    s = measure_noise([m.generate(1_000_000, 1.0, np.random.default_rng(4))], FS)
    assert s["q_over_i_std"] == pytest.approx(1.0, abs=0.01)
    assert abs(s["excess_kurtosis"]) < 0.05
    assert s["power_cv"] < 0.2                                      # only plain randomness


def test_same_seed_same_noise():
    m = _known_model()
    a = m.generate(10_000, 1.0, np.random.default_rng(5))
    b = m.generate(10_000, 1.0, np.random.default_rng(5))
    assert np.array_equal(a, b) and a.dtype == np.complex64


def test_save_and_load_give_the_same_model(tmp_path):
    m = _known_model()
    p = tmp_path / "m.json"
    m.save(p)
    back = FittedNoise.load(p)
    assert np.allclose(back.psd, m.psd, atol=1e-5)
    assert (back.q_gain, back.iq_phase, back.wobble_sigma, back.fs_hz) == \
           (m.q_gain, m.iq_phase, m.wobble_sigma, m.fs_hz)
    v = FittedNoise(np.ones(8), wobble_sigmas=[0.1, 0.3], fs_hz=FS)
    v.save(p)
    assert FittedNoise.load(p).wobble_sigmas == [0.1, 0.3]
    assert json.loads(p.read_text())["kind"] == "fitted_background"


def test_bad_models_are_refused(tmp_path):
    with pytest.raises(ValueError):
        FittedNoise([1.0])
    with pytest.raises(ValueError):
        FittedNoise(np.ones(8), q_gain=0)
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"model_version": 99}))
    with pytest.raises(ValueError):
        FittedNoise.load(p)


# --- fitting ---------------------------------------------------------------------
def test_fit_recovers_known_settings(pieces):
    fit = fit_noise(pieces, FS)
    assert fit.q_gain == pytest.approx(0.88, abs=0.01)
    assert fit.iq_phase == pytest.approx(0.06, abs=0.01)
    assert fit.wobble_sigma == pytest.approx(0.25, abs=0.04)
    assert fit.fs_hz == FS


def test_held_out_half_matches(pieces):
    fit_half, held_half = split_half(pieces)
    model = fit_noise(fit_half, FS)
    real = measure_noise(held_half, FS)
    gen = measure_noise(generate_like(model, held_half, np.random.default_rng(6)), FS)
    c = compare(real, gen)
    assert c["psd_mean_abs_diff_db"] < 1.0
    assert abs(c["q_over_i_std_diff"]) < 0.02 and abs(c["iq_corr_diff"]) < 0.02
    assert c["piece_cv_median_generated"] == pytest.approx(c["piece_cv_median_real"], rel=0.25)


# --- wobble that changes from stretch to stretch ---------------------------------
@pytest.fixture(scope="module")
def mixed_pieces():
    """Half the stretches calm (sigma 0.08), half jumpy (sigma 0.45), shuffled."""
    rng = np.random.default_rng(11)
    base = _known_model()
    out = []
    for sigma in rng.permutation([0.08] * 20 + [0.45] * 20):
        m = FittedNoise(base.psd, base.q_gain, base.iq_phase, sigma, 0.06, FS)
        out.append(m.generate(240_000, 0.02, rng))
    return out


def test_fit_keeps_the_spread_of_the_wobble(mixed_pieces):
    fit = fit_noise(mixed_pieces, FS)
    v = np.array(fit.wobble_sigmas)
    assert len(v) == 40
    assert np.percentile(v, 25) < 0.15 and np.percentile(v, 75) > 0.35     # both groups seen
    assert fit.wobble_sigma == pytest.approx(np.median(v))


def test_each_call_draws_its_own_wobble(mixed_pieces):
    fit = fit_noise(mixed_pieces, FS)
    cvs = measure_noise(generate_like(fit, mixed_pieces, np.random.default_rng(12)), FS)["piece_power_cv"]
    assert min(cvs) < 0.15 and max(cvs) > 0.35                          # calm and jumpy pieces


def test_varying_wobble_matches_the_spread_and_one_number_does_not(mixed_pieces):
    fit_half, held_half = split_half(mixed_pieces)
    spread = lambda pieces: np.subtract(*np.percentile(measure_noise(pieces, FS)["piece_power_cv"], [90, 10]))
    rng = np.random.default_rng(13)
    real = spread(held_half)
    varying = spread(generate_like(fit_noise(fit_half, FS), held_half, rng))
    single = spread(generate_like(fit_noise(fit_half, FS, varying_wobble=False), held_half, rng))
    assert varying == pytest.approx(real, rel=0.35)
    assert single < 0.4 * real                       # one number makes every piece alike


def test_old_model_files_without_a_spread_still_load(tmp_path):
    d = FittedNoise(np.ones(8), wobble_sigma=0.2, fs_hz=FS).to_dict()
    d.pop("wobble_sigmas")
    p = tmp_path / "old.json"
    p.write_text(json.dumps(d))
    m = FittedNoise.load(p)
    assert m.wobble_sigmas is None and m.wobble_sigma == 0.2


def test_dc_is_removed_and_lines_only_on_request():
    rng = np.random.default_rng(7)
    n, k = 400_000, 64
    t = np.arange(n)
    base = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
    line = 3.0 * np.exp(2j * np.pi * (10 / k) * t)                  # a narrow line in bin +10
    x = (base + line + 2.0).astype(np.complex64)                     # plus a big DC offset
    kept = fit_noise([x], FS, nfft=k)
    removed = fit_noise([x], FS, nfft=k, remove_lines=True)
    c, b = k // 2, k // 2 + 10
    assert kept.psd[c] < 2.0 and removed.psd[c] < 2.0               # DC never in the model
    assert kept.psd[b] > 5 * np.median(kept.psd)                    # line kept by default
    assert removed.psd[b] < 2 * np.median(removed.psd)              # removed when asked


def test_quiet_segments_trim_and_minimum_length():
    fs = 1e6                                                          # 1 sample = 1 us
    mask = np.ones(20_000, bool)
    mask[1000:4000] = False                                           # 3 ms quiet
    mask[6000:7500] = False                                           # 1.5 ms quiet: too short
    segs = quiet_segments(mask, fs, margin_ms=0.3, min_ms=2.0)
    assert segs == [(1300, 3700)]


# --- inside the pipeline ---------------------------------------------------------
def test_config_needs_a_model_file_for_fitted():
    with pytest.raises(ValueError, match="noise_model_path"):
        Config(noise_type="fitted")
    Config(noise_type="fitted", noise_model_path="x.json")          # accepted


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    import fit_noise_model
    d = tmp_path_factory.mktemp("fitted")
    catalog = make_demo_corpus.build(str(d / "corpus"))
    fit_noise_model.main(["--catalog", catalog, "--out", str(d / "model"), "--nfft", "128"])
    return catalog, d


def test_fit_script_writes_models_and_a_report_without_paths(demo):
    _, d = demo
    files = sorted(os.listdir(d / "model"))
    assert "pooled.json" in files and "fit_report.md" in files and "fit_report.csv" in files
    report = pd.read_csv(d / "model" / "fit_report.csv")
    assert set(report["model"]) == {"own", "pooled"}
    assert (report["match"] == "yes").all()                           # demo gaps are white noise
    # pooling must not turn level differences between recordings into wobble
    own = report[report["model"] == "own"]["wobble_sigma"]
    assert report[report["model"] == "pooled"]["wobble_sigma"].iloc[0] <= own.max() + 0.01
    text = (d / "model" / "fit_report.md").read_text(encoding="utf-8")
    assert str(d) not in text                                         # no folder paths
    assert str(d) not in (d / "model" / "pooled.json").read_text(encoding="utf-8")


def test_fitted_build_keeps_labels_and_reaches_the_snr(demo, tmp_path):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog, d = demo
    common = dict(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    lab0, log0, _ = run_batch(catalog, Config(**common), str(tmp_path / "off"), max_pairs=2)
    cfg = Config(noise_type="fitted", noise_snr_db=0.0,
                 noise_model_path=str(d / "model" / "pooled.json"), **common)
    lab1, log1, _ = run_batch(catalog, cfg, str(tmp_path / "on"), max_pairs=2)
    cols = ["noise_type", "noise_snr_db", "noise_model"]
    pd.testing.assert_frame_equal(lab0.drop(columns=cols), lab1.drop(columns=cols))
    pd.testing.assert_frame_equal(log0, log1)
    assert (lab1["noise_type"] == "fitted").all()
    assert (lab0["noise_model"] == "none").all() and (lab1["noise_model"] == "pooled").all()
    # in examples with no drone and no message, only our noise is there: power 1.0 at 0 dB
    quiet = lab1[(lab1["drones_active"] == "none") & ~lab1["interdrone_present"]
                 & ~lab1["interdrone_partial"]]
    assert len(quiet) > 0
    if len(quiet):
        clean = [np.load(os.path.join(tmp_path / "off", i + ".npy")) for i in quiet["id"]]
        noisy = [np.load(os.path.join(tmp_path / "on", i + ".npy")) for i in quiet["id"]]
        added = np.concatenate([n - c for n, c in zip(noisy, clean)])
        assert 10 * np.log10(np.mean(np.abs(added) ** 2)) == pytest.approx(0.0, abs=0.3)


def test_model_from_another_sample_rate_is_refused(demo, tmp_path):
    from swarmrf.assembly import load_noise_model
    m = FittedNoise(np.ones(16), fs_hz=60e6)
    p = tmp_path / "m60.json"
    m.save(p)
    cfg = Config(noise_type="fitted", noise_model_path=str(p))
    with pytest.raises(ValueError, match="sample rate"):
        load_noise_model(cfg, 2e6)


def test_yaml_default_for_the_model_path_matches_config():
    yaml_cfg = Config.from_yaml(os.path.join(ROOT, "configs", "default.yaml"))
    assert yaml_cfg.noise_model_path == Config().noise_model_path == ""


def test_the_pipeline_really_uses_the_model(demo, tmp_path):
    """A model with a strong, easy-to-see I/Q imbalance must show up in the saved examples."""
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog, _ = demo
    p = tmp_path / "lopsided.json"
    FittedNoise(np.ones(32), q_gain=0.5, fs_hz=2e6).save(p)
    common = dict(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    run_batch(catalog, Config(**common), str(tmp_path / "off"), max_pairs=1)
    lab, _, _ = run_batch(catalog, Config(noise_type="fitted", noise_snr_db=-20.0,
                                          noise_model_path=str(p), **common),
                          str(tmp_path / "on"), max_pairs=1)
    added = np.concatenate([np.load(tmp_path / "on" / (i + ".npy")) - np.load(tmp_path / "off" / (i + ".npy"))
                            for i in lab["id"]])
    assert added.imag.std() / added.real.std() == pytest.approx(0.5, abs=0.02)


# --- other radios in the quiet parts -----------------------------------------------
def _with_packets(rng, n=900_000, n_packets=3, freq=-11e6, gain_db=8.0):
    """Calm coloured noise plus short narrowband packets (0.4 ms, like the real ones)."""
    x = FittedNoise(_known_model().psd, 0.88, 0.06, 0.0, 0.06, FS).generate(n, 1.0, rng).astype(np.complex128)
    plen = int(0.4e-3 * FS)
    t = np.arange(plen) / FS
    starts = np.sort(rng.choice(np.arange(plen, n - 2 * plen, plen * 2), n_packets, replace=False))
    amp = np.sqrt(10 ** (gain_db / 10))
    for s0 in starts:
        x[s0:s0 + plen] += amp * np.exp(2j * np.pi * freq * t)
    return x.astype(np.complex64), n_packets * plen / n


def test_remove_events_cuts_packets_and_leaves_calm_noise_alone():
    rng = np.random.default_rng(21)
    noisy, share = _with_packets(rng)
    clean, st = remove_events([noisy], FS)
    assert st["n_events"] == 3
    assert share <= st["removed_fraction"] < share + 0.08              # packets plus a small margin
    calm = FittedNoise(_known_model().psd, fs_hz=FS).generate(300_000, 1.0, rng)
    _, st2 = remove_events([calm], FS)
    assert st2["removed_fraction"] < 0.02 and st2["n_events"] <= 2


def test_fit_after_removing_events_has_no_packet_line_and_calm_wobble():
    rng = np.random.default_rng(22)
    pieces = [_with_packets(rng)[0] for _ in range(6)]
    k = 256
    f = np.fft.fftshift(np.fft.fftfreq(k)) * FS
    b = int(np.argmin(np.abs(f - (-11e6))))
    raw = fit_noise(pieces, FS, nfft=k)
    clean = fit_noise(remove_events(pieces, FS)[0], FS, nfft=k)
    assert raw.psd[b] > 3 * clean.psd[b]                               # the packet line is gone
    assert clean.wobble_sigma < 0.05 < raw.wobble_sigma                # and so is the fake wobble


# --- each pair uses its own recordings' models ----------------------------------------
def test_a_model_folder_gives_each_pair_its_own_two_models(demo, tmp_path):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    from swarmrf.io import read_catalog
    from swarmrf.noise_model import model_file_name, recording_model_names
    catalog, _ = demo
    names = recording_model_names(read_catalog(catalog).reset_index(drop=True))
    folder = tmp_path / "models"
    folder.mkdir()
    for k, n in enumerate(names):                       # every recording gets an easy-to-see I/Q ratio
        FittedNoise(np.ones(32), q_gain=0.5 if k % 2 == 0 else 2.0, fs_hz=2e6).save(folder / model_file_name(n))
    common = dict(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    lab0, log0, _ = run_batch(catalog, Config(**common), str(tmp_path / "off"), max_pairs=1)
    lab1, log1, _ = run_batch(catalog, Config(noise_type="fitted", noise_snr_db=-20.0,
                                              noise_model_path=str(folder), **common),
                              str(tmp_path / "on"), max_pairs=1)
    cols = ["noise_type", "noise_snr_db", "noise_model"]
    pd.testing.assert_frame_equal(lab0.drop(columns=cols), lab1.drop(columns=cols))
    pd.testing.assert_frame_equal(log0, log1)
    ratios = []
    for i in lab1["id"]:
        added = np.load(tmp_path / "on" / (i + ".npy")) - np.load(tmp_path / "off" / (i + ".npy"))
        ratios.append(added.imag.std() / added.real.std())
    ratios = np.array(ratios)
    assert np.all((np.abs(ratios - 0.5) < 0.05) | (np.abs(ratios - 2.0) < 0.2))   # always one of the pair's two
    assert (np.abs(ratios - 0.5) < 0.05).any() and (np.abs(ratios - 2.0) < 0.2).any()   # and both are used
    # the noise_model label names the model that really made each example's noise
    expected = {n: (0.5 if k % 2 == 0 else 2.0) for k, n in enumerate(names)}
    assert set(lab1["noise_model"]) <= set(names) and len(set(lab1["noise_model"])) == 2
    for name, r in zip(lab1["noise_model"], ratios):
        assert r == pytest.approx(expected[name], abs=0.2)
    assert (lab0["noise_model"] == "none").all()


def test_noise_model_column_for_each_kind_of_noise(demo, tmp_path):
    """none and white noise use no model; one file gives its name; the column survives the CSV."""
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog, d = demo
    common = dict(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    runs = {"none": Config(**common),
            "awgn": Config(noise_type="awgn", noise_snr_db=0.0, **common),
            "pooled": Config(noise_type="fitted", noise_snr_db=0.0,
                             noise_model_path=str(d / "model" / "pooled.json"), **common)}
    for expected, cfg in runs.items():
        lab, _, _ = run_batch(catalog, cfg, str(tmp_path / expected), max_pairs=1)
        back = pd.read_csv(io.StringIO(lab.to_csv(index=False)))
        want = "none" if expected in ("none", "awgn") else expected
        assert (lab["noise_model"] == want).all() and (back["noise_model"] == want).all()


def test_noise_model_names_must_match_the_models(tmp_path):
    from swarmrf.assembly import cut_and_label_pair
    m = np.zeros(400, bool)
    cfg = Config(fs_hz=1000, example_ms=100.0, noise_type="awgn", noise_snr_db=0.0)
    with pytest.raises(ValueError, match="name every model"):
        cut_and_label_pair(np.zeros(400, np.complex64), [], m, m, 1000, ["A", "B"], 0.1,
                           str(tmp_path), "A__B", cfg, noise_models=[None, None],
                           noise_model_names=["only_one"])


def test_a_missing_recording_model_is_reported_by_name(demo, tmp_path):
    from swarmrf.assembly import run_batch
    from swarmrf.cli import DEMO_SPS
    catalog, _ = demo
    empty = tmp_path / "empty"
    empty.mkdir()
    cfg = Config(fs_hz=2_000_000, sps=DEMO_SPS, noise_type="fitted", noise_model_path=str(empty))
    with pytest.raises(FileNotFoundError, match="fit_noise_model"):
        run_batch(catalog, cfg, str(tmp_path / "out"), max_pairs=1)


def test_the_fit_script_and_the_pipeline_agree_on_file_names(demo):
    from swarmrf.io import read_catalog
    from swarmrf.noise_model import model_file_name, recording_model_names
    catalog, d = demo
    names = recording_model_names(read_catalog(catalog).reset_index(drop=True))
    assert len(set(names)) == len(names)                                  # repeats get #2
    for n in names:
        assert (d / "model" / model_file_name(n)).is_file()


def test_data_card_lists_the_fitted_noise_limits_only_for_fitted(tmp_path):
    """Reviewer notes 1 and 4: the 0 Hz spike and the 0.06 ms steps are in the known limits."""
    from swarmrf.validation import write_data_card
    lab = pd.DataFrame({"interdrone_present": [True], "source_pair": ["p"],
                        "rec_a": ["a"], "rec_b": ["b"]})
    model = tmp_path / "pooled.json"
    model.write_text("{}")
    cards = {}
    for kind, cfg in (("fitted", Config(noise_type="fitted", noise_model_path=str(model))),
                      ("awgn", Config(noise_type="awgn"))):
        out = tmp_path / kind
        out.mkdir()
        write_data_card(str(out), lab, pd.DataFrame(), 60e6, cfg)
        cards[kind] = (out / "DATA_CARD.md").read_text(encoding="utf-8")
    assert "spike at 0 Hz" in cards["fitted"] and "0.06 ms steps" in cards["fitted"]
    assert "coarsely quantised" in cards["fitted"] and "coarsely quantised" not in cards["awgn"]
    assert "spike at 0 Hz" not in cards["awgn"] and "0.06 ms steps" not in cards["awgn"]


# --- version 2: the 0 Hz offset and hump, and the converter steps ---------------
def _v2_model():
    f = np.fft.fftshift(np.fft.fftfreq(256))
    psd = np.where(np.abs(f) < 0.3, 1.0, 0.1)
    prof = np.zeros(65)
    prof[32], prof[31], prof[33] = 12.0, 9.0, 9.0
    return FittedNoise(psd, 1.13, 0.02, 0.05, 0.06, FS, dc_offset=(0.08, -0.05), dc_jitter=0.03,
                       dc_profile=prof, dc_bin_hz=FS / 4096, q_step=0.5, q_offset=(0.3, 0.7))


@pytest.fixture(scope="module")
def v2_pieces():
    rng = np.random.default_rng(11)
    return [_v2_model().generate_finished(int(rng.integers(150_000, 300_000)), 0.01, rng)
            for _ in range(30)]


def test_version_1_model_files_still_load_without_the_new_parts():
    d = _known_model().to_dict()
    for k in ("dc_offset", "dc_jitter", "dc_profile", "dc_bin_hz", "q_step", "q_offset"):
        d.pop(k)
    d["model_version"] = 1
    m = FittedNoise.from_dict(d)
    assert m.dc_offset == 0 and m.dc_profile is None and m.q_step == 0
    x = m.generate(1000, 1.0, np.random.default_rng(0))
    assert np.array_equal(m.finish(x, 1.0), x)                  # no rounding for an old model


def test_new_parts_survive_save_and_load(tmp_path):
    m = _v2_model()
    p = tmp_path / "m.json"
    m.save(p)
    back = FittedNoise.load(p)
    assert back.dc_offset == pytest.approx(m.dc_offset)
    assert back.q_step == pytest.approx(0.5) and back.q_offset == pytest.approx((0.3, 0.7))
    assert np.allclose(back.dc_profile, m.dc_profile)


def test_finish_puts_every_value_on_the_converter_grid():
    m = _v2_model()
    power = 0.04
    y = m.finish(np.random.default_rng(3).standard_normal(5000) * (1 + 1j), power)
    step = 0.5 * np.sqrt(power)
    for v, off in ((y.real, 0.3), (y.imag, 0.7)):
        r = v / step - off
        assert np.allclose(r, np.round(r), atol=1e-3)


def test_add_noise_rounds_signal_plus_noise_and_keeps_the_snr():
    m = _v2_model()
    sig = np.zeros(2_000_000, np.complex64)
    sig[:1000] = 3.0                                            # a strong signal is rounded too
    y = add_noise(sig, 10.0, np.random.default_rng(4), ref_power=1.0, model=m)
    step = 0.5 * np.sqrt(0.1)
    r = y.real / step - 0.3
    assert np.allclose(r, np.round(r), atol=1e-3)
    measured = 10 * np.log10(1.0 / np.mean(np.abs(y[1000:]) ** 2))
    assert abs(measured - 10.0) < 0.1                           # the rounding noise is part of the power


def test_fit_finds_the_offset_hump_and_steps(v2_pieces):
    m = fit_noise(v2_pieces, FS)
    assert m.dc_offset.real == pytest.approx(0.08, abs=0.01)
    assert m.dc_offset.imag == pytest.approx(-0.05, abs=0.01)
    assert m.dc_jitter == pytest.approx(0.03, abs=0.015)
    assert m.dc_profile[len(m.dc_profile) // 2] > 6.0           # the hump is found
    assert abs(m.dc_profile[0]) < 1.0                           # and is narrow
    assert m.q_step == pytest.approx(0.5, rel=0.05)
    assert m.q_offset == pytest.approx((0.3, 0.7), abs=0.02)


def test_the_new_parts_can_be_switched_off(v2_pieces):
    m = fit_noise(v2_pieces, FS, dc=False, steps=False)
    assert m.dc_offset == 0 and m.dc_profile is None and m.q_step == 0


def test_plain_gaussian_noise_gets_no_grid_and_no_offset(pieces):
    m = fit_noise(pieces, FS)
    assert m.q_step == 0
    assert abs(m.dc_offset) < 0.01


def test_data_card_describes_a_version_2_model(tmp_path):
    from swarmrf.validation import write_data_card
    lab = pd.DataFrame({"interdrone_present": [True], "source_pair": ["p"],
                        "rec_a": ["a"], "rec_b": ["b"]})
    model = tmp_path / "pooled.json"
    _v2_model().save(model)
    write_data_card(str(tmp_path), lab, pd.DataFrame(), 60e6,
                    Config(noise_type="fitted", noise_model_path=str(model)))
    card = (tmp_path / "DATA_CARD.md").read_text(encoding="utf-8")
    assert "0 Hz offset" in card and "converter (ADC) step" in card
    assert "leaves out any receiver spike at 0 Hz" not in card


# --- review fixes (PR #26) -------------------------------------------------------
def test_finish_with_no_noise_returns_the_example_unchanged():
    m = _v2_model()                                             # has a converter grid
    x = (np.arange(8) * (0.3 + 0.1j)).astype(np.complex64)
    y = m.finish(x, 0.0)
    assert np.all(np.isfinite(y))
    assert np.array_equal(y, x)
    z = m.generate_finished(1000, 0.0, np.random.default_rng(0))
    assert np.all(np.isfinite(z)) and np.all(z == 0)


def _card_for(tmp_path, model):
    from swarmrf.validation import write_data_card
    lab = pd.DataFrame({"interdrone_present": [True], "source_pair": ["p"],
                        "rec_a": ["a"], "rec_b": ["b"]})
    path = tmp_path / "pooled.json"
    model.save(path)
    write_data_card(str(tmp_path), lab, pd.DataFrame(), 60e6,
                    Config(noise_type="fitted", noise_model_path=str(path)))
    return (tmp_path / "DATA_CARD.md").read_text(encoding="utf-8")


def _with(model, **changes):
    d = model.to_dict()
    d.update(changes)
    return FittedNoise.from_dict(d)


@pytest.mark.parametrize("dc, steps", [(True, True), (True, False), (False, True), (False, False)])
def test_data_card_names_only_the_parts_in_use(tmp_path, dc, steps):
    changes = {}
    if not dc:
        changes.update(dc_offset=[0.0, 0.0], dc_jitter=0.0, dc_profile=None, dc_bin_hz=None)
    if not steps:
        changes.update(q_step=0.0)
    card = _card_for(tmp_path, _with(_v2_model(), **changes))
    copies_dc = "copies the receiver's 0 Hz offset" in card
    rounds = "Every noisy example is rounded onto" in card
    if dc or steps:
        assert copies_dc == dc
        assert rounds == steps
        assert ("does NOT copy the receiver's 0 Hz part" in card) == (not dc)
        assert ("NOT rounded onto converter (ADC) steps" in card) == (not steps)
    else:                                                       # reads as a version-1 model
        assert "leaves out any receiver spike at 0 Hz" in card and not rounds


# --- band signals (a switched-on band, e.g. a video link the burst detector misses) -----
from scipy import signal  # noqa: E402


def _coloured(rng, n):
    w = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    return (signal.lfilter([1, 0.5], [1, -0.3], w) * 0.05).astype(np.complex64)


def _band(rng, n, centre_hz, half_width_hz, power):
    h = signal.firwin(129, half_width_hz, fs=FS)
    v = signal.lfilter(h, 1, rng.standard_normal(n) + 1j * rng.standard_normal(n))
    v = v * np.exp(2j * np.pi * centre_hz / FS * np.arange(n))
    return v / np.sqrt(np.mean(np.abs(v) ** 2)) * np.sqrt(power)


def test_band_signal_is_cut_out_and_its_band_reported():
    from swarmrf.noise_model import remove_band_signals
    rng = np.random.default_rng(21)
    n = 600_000
    x = _coloured(rng, n)
    on = np.zeros(n, bool)
    on[100_000:250_000] = True
    on[400_000:500_000] = True
    y = x + (_band(rng, n, -1e6, 5e6, 2.0 * np.mean(np.abs(x) ** 2)) * on).astype(np.complex64)
    clean, st = remove_band_signals([y], FS)
    assert 0.40 < st["removed_fraction"] < 0.50                 # 42% on, plus a small margin
    assert st["n_band_events"] == 2
    lo, hi = [float(v) for v in st["band_mhz"].split(" to ")]
    assert -8 < lo < -4 and 2 < hi < 6                          # about -6 to +4 MHz
    kept = np.concatenate(clean)
    assert np.mean(np.abs(kept) ** 2) == pytest.approx(np.mean(np.abs(x) ** 2), rel=0.1)


def test_whole_band_level_changes_and_plain_noise_are_kept():
    from swarmrf.noise_model import remove_band_signals
    rng = np.random.default_rng(22)
    n = 600_000
    steps = np.where((np.arange(n) // 60_000) % 2 == 0, 1.0, 0.6).astype(np.float32)
    for pieces in ([_coloured(rng, n) * steps], [_coloured(rng, n) for _ in range(3)]):
        clean, st = remove_band_signals(pieces, FS)
        assert st["removed_fraction"] == 0.0 and st["band_mhz"] == ""
        assert len(clean) == len(pieces)


# --- uneven converter boxes (model version 3) ------------------------------------
def _uneven_adc_pieces(rng, edges, kmin, n_pieces=40, n=60_000, step_sigma=0.78):
    """Coloured noise rounded by a converter whose boxes near zero are uneven."""
    from swarmrf.noise_model import _round_on_grid
    base = FittedNoise(np.where(np.abs(np.fft.fftshift(np.fft.fftfreq(256))) < 0.4, 1.0, 0.1),
                       0.97, 0.02, 0.05, 0.06, FS)
    box = {"kmin": kmin, "edges": edges} if edges else None
    step = step_sigma * np.sqrt(0.5)                             # INS/MA1/MAV-like: 0.78 sigma
    out = []
    for _ in range(n_pieces):
        x = base.generate(n, 1.0, rng)
        out.append((_round_on_grid(x.real, step, 0.0, box)
                    + 1j * _round_on_grid(x.imag, step, 0.0, box)).astype(np.complex64))
    return out


def _kurt(v):
    v = v - v.mean()
    return float(np.mean(v ** 4) / np.mean(v ** 2) ** 2 - 3)


@pytest.mark.parametrize("edges, kurt_sign", [([-1.5, -0.025, 0.025, 1.5], -1),   # narrow zero box
                                              ([-1.5, -0.9, 0.9, 1.5], +1)])      # wide zero box
def test_fit_finds_uneven_converter_boxes_and_copies_the_tails(edges, kurt_sign):
    rng = np.random.default_rng(31)
    pieces = _uneven_adc_pieces(rng, edges, -2)
    real = np.concatenate(pieces)
    m = fit_noise(pieces, FS, boxes=True)
    assert m.q_boxes is not None
    e = np.asarray(m.q_boxes["i"]["edges"])
    k = m.q_boxes["i"]["kmin"] + 1 + np.arange(len(e))          # e[j] sits below grid value k[j]
    for kk, want in zip((-1, 0, 1, 2), edges):                   # the true uneven edges come back
        assert e[k == kk][0] == pytest.approx(want, abs=0.06)
    far = np.abs(k - 0.5) >= 2.5
    assert np.all(np.abs(e[far] - (k[far] - 0.5)) < 0.1)         # further out: even boxes
    gen = np.concatenate([m.generate_finished(60_000, 1.0, rng) for _ in range(40)])
    kr, kg = _kurt(real.real), _kurt(gen.real)
    assert np.sign(kr) == kurt_sign and abs(kr) > 0.5
    assert kg == pytest.approx(kr, abs=0.05)                     # the model copies the tails
    assert np.mean(np.abs(gen) ** 2) == pytest.approx(1.0, rel=0.01)   # power as asked


def test_even_converter_gives_even_boxes():
    rng = np.random.default_rng(32)
    m = fit_noise(_uneven_adc_pieces(rng, None, 0), FS, boxes=True)
    e = np.asarray(m.q_boxes["i"]["edges"])
    k = m.q_boxes["i"]["kmin"] + 1 + np.arange(len(e))
    assert np.all(np.abs(e - (k - 0.5)) < 0.06)
    assert m.q_pre_gain == pytest.approx(1.0, abs=0.01)
    gen = np.concatenate([m.generate_finished(60_000, 1.0, rng) for _ in range(20)])
    assert abs(_kurt(gen.real)) < 0.05


def test_uneven_boxes_keep_the_snr_and_leave_strong_signals_alone():
    rng = np.random.default_rng(33)
    m = fit_noise(_uneven_adc_pieces(rng, [-1.5, -0.025, 0.025, 1.5], -2), FS, boxes=True)
    for snr_db in (10, 0, -10):
        noisy = add_noise(np.zeros(2_000_000, np.complex64), snr_db, np.random.default_rng(34),
                          ref_power=1.0, model=m)
        assert abs(10 * np.log10(1.0 / np.mean(np.abs(noisy) ** 2)) - snr_db) < 0.1
    power = 0.01
    step = m.q_step * np.sqrt(power)
    big = (np.array([40.3, -55.7, 123.1]) + m.q_offset[0]) * step          # far outside the boxes
    out = m.finish(big + 0j, power).real
    even = (np.round(big / step - m.q_offset[0]) + m.q_offset[0]) * step
    assert np.allclose(out, even, rtol=1e-5)


def test_uneven_boxes_are_saved_and_version_2_files_still_load(tmp_path):
    rng = np.random.default_rng(35)
    m = fit_noise(_uneven_adc_pieces(rng, [-1.5, -0.025, 0.025, 1.5], -2, n_pieces=20), FS, boxes=True)
    m.save(tmp_path / "m.json")
    back = FittedNoise.load(tmp_path / "m.json")
    assert back.q_boxes["i"]["kmin"] == m.q_boxes["i"]["kmin"]
    assert np.allclose(back.q_boxes["i"]["edges"], m.q_boxes["i"]["edges"], atol=1e-4)
    assert back.q_pre_gain == pytest.approx(m.q_pre_gain, abs=1e-5)
    d = m.to_dict()
    d.update(model_version=2)
    for key in ("q_boxes", "q_pre_gain"):
        d.pop(key)
    old = FittedNoise.from_dict(d)
    assert old.q_boxes is None and old.q_pre_gain == 1.0
    x = np.array([0.01, -0.02, 0.3]) + 0j
    step = old.q_step * np.sqrt(0.01)
    assert np.allclose(old.finish(x, 0.01).real,
                       (np.round(x.real / step - old.q_offset[0]) + old.q_offset[0]) * step)
    with pytest.raises(ValueError):
        _with(m, q_boxes={"i": {"kmin": 0, "edges": [0.5, 0.2]}})          # edges must increase


def test_data_card_mentions_uneven_boxes_only_when_used(tmp_path):
    rng = np.random.default_rng(36)
    m = fit_noise(_uneven_adc_pieces(rng, [-1.5, -0.025, 0.025, 1.5], -2, n_pieces=10), FS, boxes=True)
    with_boxes = _card_for(tmp_path, m)
    assert "uneven boxes near zero" in with_boxes
    assert "which the model does not\n  copy" not in with_boxes
    without = _card_for(tmp_path, _with(m, q_boxes=None))
    assert "uneven boxes near zero" not in without
    assert "flatter or spikier tails" in without


def test_uneven_boxes_keep_the_spectrum_shape():
    rng = np.random.default_rng(37)
    f = np.fft.fftshift(np.fft.fftfreq(256))
    shape = np.where(np.abs(f) < 0.35, 1.0, 0.03) * (1 + 0.5 * np.cos(2 * np.pi * 4 * f))
    base = FittedNoise(shape, 0.97, 0.02, 0.05, 0.06, FS)
    from swarmrf.noise_model import _round_on_grid
    box = {"kmin": -2, "edges": [-1.5, -0.025, 0.025, 1.5]}
    step = 0.78 * np.sqrt(0.5)
    adc = lambda z: (_round_on_grid(z.real, step, 0.0, box) + 1j * _round_on_grid(z.imag, step, 0.0, box)).astype(np.complex64)
    pieces = [adc(base.generate(60_000, 1.0, rng)) for _ in range(60)]
    real = measure_noise(pieces, FS)["psd"]
    m = fit_noise(pieces, FS, boxes=True)
    got = measure_noise([m.generate_finished(60_000, 1.0, rng) for _ in range(60)], FS)["psd"]
    quiet = np.abs(f) > 0.4
    assert np.mean(np.abs(10 * np.log10(got / real))) < 0.1                 # whole band
    assert abs(np.mean(10 * np.log10(got[quiet] / real[quiet]))) < 0.2      # the quiet part is not lifted


def test_fine_steps_with_uneven_boxes_keep_the_power():
    """Fine converter steps: the measured boxes cover only a thin slice around zero, so the
    level before rounding must not change (it would change the noise power)."""
    rng = np.random.default_rng(38)
    ks = np.arange(-9, 9)
    edges = list(ks + 0.5 + np.where(ks % 2 == 0, 0.15, -0.15))           # alternating widths
    m = fit_noise(_uneven_adc_pieces(rng, edges, -9, n_pieces=30, step_sigma=0.04), FS, boxes=True)
    assert m.q_pre_gain == 1.0
    gen = np.concatenate([m.generate_finished(60_000, 1.0, rng) for _ in range(20)])
    assert np.mean(np.abs(gen) ** 2) == pytest.approx(1.0, rel=0.01)


# --- review of the band-signal cut: a band on (nearly) all the time --------------------
def _band_on_share(rng, share, db, n=1_200_000):
    """Coloured noise with a band `db` above the noise in its slice, on `share` of the time
    (one off stretch at the start), cut into 1 ms pieces."""
    x = _coloured(rng, n)
    b = _band(rng, n, -1e6, 5e6, 1.0)
    fq, px = signal.welch(x[:600_000], fs=FS, nperseg=256, return_onesided=False)
    _, pb = signal.welch(b[:600_000], fs=FS, nperseg=256, return_onesided=False)
    sl = np.abs(fq + 1e6) < 4e6
    k = (10 ** (db / 10) - 1) * np.median(px[sl]) / np.median(pb[sl])
    on = np.ones(n, bool)
    on[:int(round((1 - share) * n))] = False
    y = x + (np.sqrt(k) * b * on).astype(np.complex64)
    return [y[i:i + 60_000] for i in range(0, n, 60_000)], float(np.mean(np.abs(x) ** 2))


@pytest.mark.parametrize("share", [0.5, 0.9, 0.95])
@pytest.mark.parametrize("db", [3, 10])
def test_band_cut_holds_up_to_95_percent_on_time(share, db):
    from swarmrf.noise_model import remove_band_signals
    pieces, p_noise = _band_on_share(np.random.default_rng(41), share, db)
    clean, st = remove_band_signals(pieces, FS)
    assert st["removed_fraction"] == pytest.approx(share, abs=0.03)
    assert np.mean(np.abs(np.concatenate(clean)) ** 2) == pytest.approx(p_noise, rel=0.05)


def test_band_on_all_the_time_is_caught_by_comparing_recordings():
    """Inside its own recording a band on 100% of the time cannot be found (nothing to compare
    with); the fitted spectrum then stands above the other recordings' at the band."""
    from swarmrf.noise_model import remove_band_signals, spectrum_blocks
    rng = np.random.default_rng(42)
    pieces, _ = _band_on_share(rng, 1.0, 10)
    _, st = remove_band_signals(pieces, FS)
    assert st["removed_fraction"] == 0.0                     # not found inside the recording
    psds = {f"rec{i}": measure_noise([_coloured(rng, 300_000)], FS)["psd"] for i in range(4)}
    assert spectrum_blocks(psds, FS) == {}                   # same receiver, no band: nothing flagged
    psds["always_on"] = measure_noise(pieces, FS)["psd"]
    found = spectrum_blocks(psds, FS)
    assert list(found) == ["always_on"]
    lo, hi = [float(v) for v in found["always_on"].split(" to ")]
    assert -8 < lo < -4 and 2 < hi < 6


def test_cuts_keep_order_and_report_where_each_piece_came_from():
    from swarmrf.noise_model import remove_band_signals, chain_origin
    rng = np.random.default_rng(43)
    pieces, _ = _band_on_share(rng, 0.5, 10, n=600_000)
    short = _coloured(rng, 100)                              # too short to judge
    segs = pieces[:3] + [short] + pieces[3:]
    clean, st = remove_band_signals(segs, FS)
    assert st["n_unchecked"] == 1
    assert st["origin"] == sorted(st["origin"])              # original order kept
    assert any(np.array_equal(c, short) for c in clean)
    ev_clean, ev = remove_events(clean, FS)
    total = chain_origin(st["origin"], ev["origin"])
    assert len(total) == len(ev_clean) and all(0 <= o < len(segs) for o in total)


def test_split_half_by_stretch_never_splits_a_stretch():
    pieces = [np.full(10, i, np.complex64) for i in range(6)]
    origin = [0, 0, 1, 2, 2, 2]
    fit, held = split_half(pieces, origin)
    fit_o = {int(p[0].real) for p in fit}
    held_o = {int(p[0].real) for p in held}
    stretch = {0: 0, 1: 0, 2: 1, 3: 2, 4: 2, 5: 2}
    assert not ({stretch[i] for i in fit_o} & {stretch[i] for i in held_o})
    assert split_half(pieces) == (pieces[0::2], pieces[1::2])
    # stretches of very different lengths: the halves still get about the same amount
    sizes = [900, 100, 100, 100, 800, 100, 100, 700]
    pieces = [np.zeros(n, np.complex64) for n in sizes]
    fit, held = split_half(pieces, list(range(len(sizes))))
    a, b = sum(map(len, fit)), sum(map(len, held))
    assert abs(a - b) <= 0.2 * (a + b)


def test_checks_clean_real_noise_with_the_models_own_settings():
    from swarmrf.noise_model import clean_like_fit
    rng = np.random.default_rng(44)
    pieces, _ = _band_on_share(rng, 0.5, 4, n=600_000)
    m = FittedNoise(np.ones(256), 1.0, 0.0, 0.0, 0.06, FS)
    m.info = {"band_cut": True, "band_db": 3.0, "event_cut": False}
    _, _, bs3, ev = clean_like_fit(pieces, FS, m)
    assert bs3["removed_fraction"] > 0.4 and ev["removed_fraction"] == 0.0
    m.info["band_db"] = 8.0                                  # a band 4 dB up does not count at 8 dB
    _, _, bs8, _ = clean_like_fit(pieces, FS, m)
    assert bs8["removed_fraction"] < 0.05
    m.info["band_cut"] = False
    clean, origin, _, _ = clean_like_fit(pieces, FS, m)
    assert len(clean) == len(pieces) and origin == list(range(len(pieces)))


def test_a_flagged_recording_is_left_out_of_the_pooled_model(tmp_path):
    """Review: a recording whose band is on all the time is flagged by comparing recordings;
    it must not count as a plain held-out pass, nor go into the pooled model."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    import fit_noise_model
    from swarmrf import io as sio
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))
    cat = sio.read_catalog(catalog)
    path = cat.iloc[1]["conditioned_npz_path"]
    iq, mask, meta = sio.load_conditioned(path)
    rng = np.random.default_rng(45)
    fs = float(meta["fs_hz"])
    h = signal.firwin(129, 0.1e6, fs=fs)                         # 0.2 MHz wide, centred at +0.5 MHz
    b = signal.lfilter(h, 1, rng.standard_normal(len(iq)) + 1j * rng.standard_normal(len(iq)))
    b = b * np.exp(2j * np.pi * 0.5e6 / fs * np.arange(len(iq)))
    noise_slice = np.mean(np.abs(np.asarray(iq)[~np.asarray(mask)]) ** 2) * 0.2e6 / fs
    b = b / np.sqrt(np.mean(np.abs(b) ** 2)) * np.sqrt(noise_slice * (10 ** 0.9 - 1))   # 9 dB above, always on
    sio.save_conditioned(path, (np.asarray(iq) + b).astype(np.complex64), mask, meta)
    out = tmp_path / "model"
    fit_noise_model.main(["--catalog", catalog, "--out", str(out), "--nfft", "128"])
    rep = pd.read_csv(out / "fit_report.csv")
    own = rep[rep.model == "own"].set_index("recording")
    flagged = own.index[own.match == "flagged"].tolist()
    assert len(flagged) == 1 and "may be on all the time" in own.loc[flagged[0], "check"]
    pooled = FittedNoise.load(out / "pooled.json")
    assert flagged[0] in pooled.info.get("left_out", "")
    assert flagged[0] not in pooled.info["recording"].replace("pooled: ", "").split(", ")
    assert flagged[0] not in rep[rep.model == "pooled"].recording.tolist()


# --- review of PR 28: uneven boxes off by default ------------------------------------
# The rarely used codes of the real receivers are fixed codes across their whole range, not
# only near zero, and they belong to the 12-bit rounding step. The local uneven boxes also move
# the noise floor wherever a strong signal is (a clue a detector could learn), so they are
# experimental and off by default. Rules: the default model's floor outside a message's band
# moves by at most 0.1 dB with the message present (0 to 20 dB SNR); the same check on a model
# WITH the boxes must find a shift of more than 0.3 dB (so the check can fail).
def _floor_db(x):
    w = 256
    x = np.asarray(x)[:len(x) // w * w].reshape(-1, w)
    p = np.mean(np.abs(np.fft.fft(x * np.hanning(w), axis=1)) ** 2, axis=0)
    f = np.fft.fftfreq(w, 1 / FS) / 1e6
    away = (np.abs(f) >= 10) & (np.abs(f) <= 25)                     # well outside the message
    return 10 * np.log10(p[away].mean())


@pytest.mark.parametrize("edges", [[-1.5, -0.025, 0.025, 1.5],          # narrow zero box
                                   [-1.5, -0.9, 0.9, 1.5]])             # wide zero box
def test_a_message_does_not_move_the_noise_floor(edges):
    from swarmrf.synthesis import generate_packet
    rng = np.random.default_rng(40)
    pieces = _uneven_adc_pieces(rng, edges, -2, n_pieces=20)
    default, boxed = fit_noise(pieces, FS), fit_noise(pieces, FS, boxes=True)
    assert default.q_boxes is None and boxed.q_boxes is not None
    prng = np.random.default_rng(1)
    msg = np.concatenate([generate_packet(Config(), prng, FS)[0] for _ in range(40)])

    def shifts(m):
        return [_floor_db(add_noise(msg, snr, np.random.default_rng(5), model=m))
                - _floor_db(add_noise(np.zeros_like(msg), snr, np.random.default_rng(5), model=m))
                for snr in (0, 10, 20)]

    assert max(abs(v) for v in shifts(default)) <= 0.1
    assert max(abs(v) for v in shifts(boxed)) > 0.3


def test_default_fit_has_no_uneven_boxes():
    rng = np.random.default_rng(41)
    m = fit_noise(_uneven_adc_pieces(rng, [-1.5, -0.025, 0.025, 1.5], -2, n_pieces=20), FS)
    assert m.q_boxes is None and m.q_pre_gain == 1.0
    assert m.info["uneven_boxes"] is False and "psd_even" not in m.info
    assert m.q_step > 0                                              # the even grid stays


def test_even_box_copy_is_fair():
    from swarmrf.noise_model import even_box_copy
    rng = np.random.default_rng(42)
    pieces = _uneven_adc_pieces(rng, [-1.5, -0.025, 0.025, 1.5], -2, n_pieces=20)
    plain, boxed = fit_noise(pieces, FS), fit_noise(pieces, FS, boxes=True)
    even = even_box_copy(boxed)
    assert even.q_boxes is None and even.q_pre_gain == 1.0
    # the spectrum from before the box correction: the same as a fit without boxes
    assert np.allclose(even.psd, plain.psd, rtol=1e-5)
    assert not np.allclose(boxed.psd, plain.psd, rtol=1e-3)          # the corrected one differs
    assert even_box_copy(plain) is plain
    old = boxed.to_dict()
    old["info"] = {k: v for k, v in old["info"].items() if k != "psd_even"}
    with pytest.raises(ValueError, match="refit"):
        even_box_copy(FittedNoise.from_dict(old))

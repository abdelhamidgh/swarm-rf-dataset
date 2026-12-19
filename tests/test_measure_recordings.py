"""The measurement script (scripts/measure_recordings.py) end to end on a small fake catalog.

Pass rules (written before running):
  - every file passes check_measurements and loads with load_measurements; no NaN, no folder
    paths in any file; no default.json is written
  - the known values come back: the band (edges within 0.5 MHz, on-time within 0.05), the I/Q
    flaw (q_gain within 0.005, phase within 0.2 deg), the converter grid step (within 1%)
  - the band-times file holds exactly find_band's on-times
  - no signal near the centre: the main flaw keys null, with the reason
  - a band on all the time in one recording is flagged by the always-on check, and only there;
    its floor and floor_density then come back within 0.2 dB of the same recording without the
    band (the floor's own rule), its filter shape (flat part) and edge within 0.3 dB, its bursts'
    loudness within 0.2 dB; the measured values stay with _uncorrected; a second run (--only
    another recording) gives exactly the same files
  - the values equal those of the measuring functions called directly
"""
import importlib.util
import json
import os
import re
import shutil

import numpy as np
import pandas as pd
import pytest

from swarmrf.io import save_conditioned
from swarmrf.realism import testsignals as ts
from swarmrf.realism.measure import find_band, floor_details, measure_receiver_flaws
from swarmrf.realism.params import MEASUREMENT_KEYS, check_measurements, load_measurements

FS = 60e6
N = int(0.3 * FS)
HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "measure_recordings", os.path.join(os.path.dirname(HERE), "scripts", "measure_recordings.py"))
mr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mr)


def _recording(kind, seed, with_band=True):
    rng = np.random.default_rng(seed)
    noise = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    lo_b, hi_b = (8, 20) if kind == "far" else (-10, 10)
    x = noise
    if kind == "band":                                               # a switching band at 6-12 MHz
        x, _ = ts.add_band(noise, FS, 6, 12, 8, 0.5, rng)
    if kind == "always":                                             # a band on all the time
        band = ts.band_signal(N, FS, -12, -6, 6, 1 / FS, rng)
        x = noise + band if with_band else noise
    x = x + ts.random_bursts(N, FS, mask, lo_b, hi_b, 20, rng)
    x = ts.apply_iq_imbalance(x, 1.02, 1.0)
    if kind == "band":                                               # a converter grid, step 0.01
        x = (np.round(x.real / 0.01) * 0.01 + 1j * np.round(x.imag / 0.01) * 0.01).astype(np.complex64)
    return x.astype(np.complex64), mask


KINDS = {"REC_A_00": "band", "REC_B_00": "plain", "REC_C_00": "far", "REC_D_00": "always"}


@pytest.fixture(scope="module")
def measured(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    out = tmp_path_factory.mktemp("measured")
    rows, signals = [], {}
    for k, (name, kind) in enumerate(KINDS.items()):
        x, mask = _recording(kind, 20 + k)
        path = str(data / f"{name}.npz")
        save_conditioned(path, x, mask, {"fs_hz": FS})
        rows.append({"drone_model": name[:5], "condition": "test",
                     "source_file": str(data / "raw" / f"{name}.dat"),
                     "conditioned_npz_path": path, "fs_hz": FS})
        signals[name] = (x, mask)
    table = mr.run(pd.DataFrame(rows), str(out), log=lambda *a: None)
    return out, table, signals, str(data)


def _load(out, name):
    with open(os.path.join(out, f"{name}.json"), encoding="utf-8") as fh:
        text = fh.read()
    return text, json.loads(text)


def test_files_load_as_the_pipeline_loads_them(measured):
    out, table, _, data = measured
    files = sorted(os.listdir(out))
    assert "default.json" not in files
    assert {"summary.md", "summary.csv"} <= set(files)
    for name in KINDS:
        assert f"{name}.json" in files and f"{name}_band_times.csv" in files
        m = load_measurements(str(out), name)
        check_measurements(m)
        assert all(k in m for k in MEASUREMENT_KEYS)
        assert m["format_version"] == 1 and m["recording"] == name
        assert m["filter_shape_db"] and len(m["filter_shape_db"]) == len(m["filter_shape_mhz"])
    assert len(table) == len(KINDS)


def test_no_nan_and_no_paths(measured):
    out, _, _, data = measured
    for f in os.listdir(out):
        with open(os.path.join(out, f), encoding="utf-8") as fh:
            text = fh.read()
        assert "NaN" not in text and "Infinity" not in text
        assert data not in text and os.path.basename(data) not in text
        assert str(out) not in text
        assert not re.search(r"[A-Za-z]:\\\\|/tmp|/home|\\\\Users", text)
    for name in KINDS:
        _, m = _load(out, name)
        assert m["source_file"] == f"{name}.dat"


def test_known_values_come_back(measured):
    out, _, _, _ = measured
    _, a = _load(out, "REC_A_00")
    assert a["band_low_mhz"] == pytest.approx(6, abs=0.5)
    assert a["band_high_mhz"] == pytest.approx(12, abs=0.5)
    assert a["band_on_frac"] == pytest.approx(0.5, abs=0.05)
    assert a["adc_step"] == pytest.approx(0.01, rel=0.01)
    for name in ("REC_A_00", "REC_B_00", "REC_D_00"):
        _, m = _load(out, name)
        assert m["flaws_near_centre_measurable"] is True
        assert m["q_gain"] == pytest.approx(1.02, abs=0.005)
        assert m["iq_phase_deg"] == pytest.approx(1.0, abs=0.2)
        assert m["floor_power"] > 0
        assert m["burst_db_above_floor_p50"] > 10
    _, b = _load(out, "REC_B_00")
    assert b["band_low_mhz"] is None and b["band_on_frac"] == 0.0
    assert b["adc_step"] is None                                     # no grid in plain floats


def test_no_signal_near_the_centre_is_null(measured):
    out, table, _, _ = measured
    text, c = _load(out, "REC_C_00")
    assert c["q_gain"] is None and c["iq_phase_deg"] is None and c["image_rejection_db"] is None
    assert c["flaws_near_centre_measurable"] is False
    assert "mostly noise near the centre" in c["flaws_not_measurable_reason"]
    assert c["q_gain_wide"] == pytest.approx(1.02, abs=0.005)
    assert '"q_gain": null' in text


def test_band_times_match_find_band(measured):
    out, _, signals, _ = measured
    x, mask = signals["REC_A_00"]
    fb = find_band(x, mask, FS)
    bt = pd.read_csv(os.path.join(out, "REC_A_00_band_times.csv"))
    on = bt[bt["what"] == "on"]
    rebuilt = np.zeros(len(x), bool)
    for _, r in on.iterrows():
        rebuilt[int(r["start_sample"]):int(r["end_sample"])] = True
        assert r["start_s"] == pytest.approx(r["start_sample"] / FS, abs=1e-8)
    assert np.array_equal(rebuilt, fb["band_on_mask"])
    chk = np.zeros(len(x), bool)
    for _, r in bt[bt["what"] == "checked"].iterrows():
        chk[int(r["start_sample"]):int(r["end_sample"])] = True
    assert np.array_equal(chk, fb["band_checked_mask"])
    assert set(on["band"]) <= set(range(len(fb["bands"])))


def test_always_on_band_is_flagged_only_where_it_is(measured):
    out, table, _, _ = measured
    for name in KINDS:
        _, m = _load(out, name)
        ao = m["always_on_check"]
        assert ao["checked"] is True and ao["compared_with"] == 3
        if name == "REC_D_00":
            lo, hi = (float(v) for v in re.findall(r"[-+]\d+\.\d", ao["flagged_mhz"]))
            assert lo == pytest.approx(-12, abs=1.5) and hi == pytest.approx(-6, abs=1.5)
        else:
            assert ao["flagged_mhz"] is None
    _, d = _load(out, "REC_D_00")
    assert d["band_low_mhz"] is None                                 # find_band cannot see it


def test_values_equal_the_functions_called_directly(measured):
    out, _, signals, _ = measured
    x, mask = signals["REC_A_00"]
    fb = find_band(x, mask, FS)
    fd = floor_details(x, mask, fb["band_on_mask"], FS, fb["band_checked_mask"])
    fl = measure_receiver_flaws(x, mask, FS, fb["band_on_mask"], fb["band_checked_mask"])
    _, m = _load(out, "REC_A_00")
    assert m["floor_power"] == pytest.approx(fd["floor_power"], rel=1e-12)
    for k in ("q_gain", "iq_phase_deg", "image_rejection_db", "filter_edge_db", "q_gain_wide"):
        assert m[k] == fl[k]
    assert m["bands"] == json.loads(json.dumps(fb["bands"]))


def test_too_few_recordings_are_not_checked_for_always_on(tmp_path):
    rec = {"fs_hz": FS, "filter_shape_db": [0.0] * 64,
           "filter_shape_mhz": list(np.linspace(-30, 30, 64))}
    checks = mr.always_on({"a": rec, "b": rec, "c": rec})
    assert all(c["checked"] is False and c["flagged_mhz"] is None for c in checks.values())


def test_a_recording_named_default_is_refused(tmp_path):
    cat = pd.DataFrame([{"drone_model": "x", "source_file": "default.dat",
                         "conditioned_npz_path": "none.npz", "fs_hz": FS}])
    with pytest.raises(ValueError, match="default.json"):
        mr.run(cat, str(tmp_path), log=lambda *a: None)


def _db(a, b):
    return 10 * np.log10(a / b)


def test_always_on_band_is_corrected(measured):
    out, _, signals, _ = measured
    _, d = _load(out, "REC_D_00")
    ao = d["always_on_check"]
    assert ao["corrected"] is True and ao["not_corrected_reason"] is None
    lo, hi = ao["patched_mhz"]
    assert lo <= -11.5 and hi >= -6.5
    # the truth: the same recording without the band
    x0, mask = _recording("always", 23, with_band=False)
    x1, _ = signals["REC_D_00"]
    assert np.array_equal(mask, signals["REC_D_00"][1])
    fb = find_band(x0, mask, FS)
    fd = floor_details(x0, mask, fb["band_on_mask"], FS, fb["band_checked_mask"])
    fl = measure_receiver_flaws(x0, mask, FS, fb["band_on_mask"], fb["band_checked_mask"])
    assert _db(d["floor_power_uncorrected"], fd["floor_power"]) > 1.0      # the band lifted it
    assert _db(d["floor_power"], fd["floor_power"]) == pytest.approx(0, abs=0.2)
    assert _db(d["floor_density"], fd["floor_density"]) == pytest.approx(0, abs=0.2)
    f = np.array(d["filter_shape_mhz"])
    flat = (np.abs(f) >= 1) & (np.abs(f) <= 14)
    diff = np.array(d["filter_shape_db"]) - np.array(fl["filter_shape_db"])
    assert np.abs(diff[flat]).max() <= 0.3
    assert d["filter_edge_db"] == pytest.approx(fl["filter_edge_db"], abs=0.3)
    mr_ = mr.burst_loudness(x0, mask, fd["floor_power"])
    assert d["burst_db_above_floor_p50"] == pytest.approx(mr_["burst_db_above_floor_p50"], abs=0.2)
    for k in mr.CORRECTED_KEYS:
        assert k + "_uncorrected" in d
    for name in ("REC_A_00", "REC_B_00", "REC_C_00"):
        _, m = _load(out, name)
        assert m["always_on_check"]["corrected"] is False
        assert not any(k.endswith("_uncorrected") for k in m)


def test_a_second_run_gives_the_same_files(measured, tmp_path):
    out, _, signals, data = measured
    again = tmp_path / "again"
    shutil.copytree(out, again)
    rows = [{"drone_model": n[:5], "condition": "test", "source_file": f"{n}.dat",
             "conditioned_npz_path": os.path.join(data, f"{n}.npz"), "fs_hz": FS} for n in KINDS]
    mr.run(pd.DataFrame(rows), str(again), only=["REC_B_00"], log=lambda *a: None)
    for name in KINDS:
        a, b = _load(out, name)[1], _load(again, name)[1]
        a.pop("measured_on"), b.pop("measured_on")
        assert a == b, name


def test_correction_on_known_spectra():
    f = list(np.linspace(-29.648, 29.414, 64))
    flat = [0.0] * 64
    rec = {"filter_shape_mhz": f, "filter_shape_db": [0.0] * 64, "floor_power": 2.1,
           "floor_power_no_dc": 2.0, "floor_density": 0.05, "filter_edge_db": 1.0}
    fa = np.array(f)
    block = (fa >= -10) & (fa <= -5)
    raw = np.where(block, 6.0, 0.0)
    is_flat = (np.abs(fa) >= 1) & (np.abs(fa) <= 14)
    shift = 10 * np.log10(np.mean(10 ** (raw[is_flat] / 10)))   # as measured: flat part 0 dB on average
    rec["filter_shape_db"] = list(raw - shift)
    others = [{"filter_shape_mhz": f, "filter_shape_db": flat} for _ in range(3)]
    vals, patched = mr.correct_always_on(rec, others, -10, -5)
    assert np.allclose(vals["filter_shape_db"], 0.0, atol=0.02)   # flat again, at 0 dB
    lin = 10 ** (np.array(rec["filter_shape_db"]) / 10)
    want = 2.0 * (64 * 10 ** (-shift / 10)) / lin.sum()          # the block's extra power taken out
    assert vals["floor_power_no_dc"] == pytest.approx(want, rel=1e-9)
    assert vals["floor_density"] == pytest.approx(0.05 * 10 ** (-shift / 10), rel=1e-9)
    assert vals["filter_edge_db"] == pytest.approx(1.0 - shift, abs=0.01)
    assert vals["floor_power"] == pytest.approx(vals["floor_power_no_dc"] + 0.1, rel=1e-9)
    assert patched[0] <= -10 and patched[1] >= -5
    # a band over the whole flat part: nothing left to take the level from
    none, why = mr.correct_always_on(rec, others, -14.5, 14.5)
    assert none is None and "too little" in why
    assert mr.correct_always_on(dict(rec, floor_power=None), others, -10, -5)[0] is None
    # uncorrected() puts the measured values back
    r = {"floor_power": 1.0, "floor_power_uncorrected": 1.5, "always_on_check": {"corrected": True}}
    assert mr.uncorrected(r) == {"floor_power": 1.5, "always_on_check": None}

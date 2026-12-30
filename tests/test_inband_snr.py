"""In-band SNR per recording (scripts/inband_snr.py), on made-up noise shapes with a known answer.

Rules (written before running):
  - flat noise: the share in a band is its width / the span, so the extra dB is exactly
    10 log10(span / width) (+11.71 dB for 60 / 4.05 MHz), with or without the DC tone absent
  - noise louder inside the band: a larger share, a smaller extra dB; the whole span: share 1
  - a band covering part of a step counts that step's part (each step flat across its width)
  - the DC tone (floor_power - floor_power_no_dc) lowers the "with DC" value by the exact formula
  - bad input (unequal steps, a band outside the span) is refused
  - the script runs on a folder of measurement files and writes one row per usable file
"""
import importlib.util
import json
import os

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "inband_snr", os.path.join(os.path.dirname(HERE), "scripts", "inband_snr.py"))
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)

STEP = 60.0 / 64
MHZ = -30.0 + STEP / 2 + STEP * np.arange(64)          # 64 equal steps over -30..+30 MHz


def _meas(shape_db, floor=1.0, dc=0.0):
    return {"floor_power": floor + dc, "floor_power_no_dc": floor,
            "filter_shape_db": list(shape_db), "filter_shape_mhz": list(MHZ), "fs_hz": 60e6}


def test_flat_noise_gives_width_over_span():
    m = _meas(np.zeros(64))
    r = s.inband(m, 2.025)
    assert r["share"] == pytest.approx(4.05 / 60, rel=1e-12)
    assert r["extra_db_noise"] == pytest.approx(10 * np.log10(60 / 4.05), abs=1e-9)
    assert r["extra_db_noise"] == pytest.approx(11.71, abs=0.005)
    assert r["extra_db_with_dc"] == pytest.approx(r["extra_db_noise"], abs=1e-12)
    assert s.flat_extra_db(m, 2.025) == pytest.approx(r["extra_db_noise"], abs=1e-9)


def test_louder_inside_means_larger_share_smaller_extra():
    shape = np.zeros(64)
    shape[np.abs(MHZ) < 3] = 6.0
    flat, peaked = s.inband(_meas(np.zeros(64)), 2.025), s.inband(_meas(shape), 2.025)
    assert peaked["share"] > flat["share"]
    assert peaked["extra_db_noise"] < flat["extra_db_noise"]
    assert s.noise_share_in_band(shape, MHZ, -30, 30) == pytest.approx(1.0, abs=1e-12)


def test_part_of_a_step_counts_its_part():
    shape = np.full(64, -300.0)                        # all the noise in one step
    k = 40
    shape[k] = 0.0
    lo = MHZ[k] - STEP / 2
    assert s.noise_share_in_band(shape, MHZ, lo, lo + STEP / 4) == pytest.approx(0.25, abs=1e-9)
    assert s.noise_share_in_band(shape, MHZ, lo - 5, lo) == pytest.approx(0.0, abs=1e-9)


def test_dc_tone_exact_formula():
    floor, dc = 2.0, 0.5
    r = s.inband(_meas(np.zeros(64), floor=floor, dc=dc), 2.025)
    share = 4.05 / 60
    assert r["extra_db_noise"] == pytest.approx(10 * np.log10((floor + dc) / (floor * share)), abs=1e-9)
    assert r["extra_db_with_dc"] == pytest.approx(10 * np.log10((floor + dc) / (floor * share + dc)), abs=1e-9)
    assert r["extra_db_with_dc"] < r["extra_db_noise"]
    assert r["dc_share_of_floor"] == pytest.approx(dc / (floor + dc))


def test_bad_input_refused():
    with pytest.raises(ValueError):
        s.noise_share_in_band(np.zeros(3), [0.0, 1.0, 3.0], -0.5, 0.5)
    with pytest.raises(ValueError):
        s.noise_share_in_band(np.zeros(64), MHZ, -31, 0)
    with pytest.raises(ValueError):
        s.noise_share_in_band(np.zeros(64), MHZ, 1, 1)


def test_script_on_a_folder(tmp_path):
    for name, shape in (("REC_A", np.zeros(64)), ("REC_B", np.where(np.abs(MHZ) < 3, 3.0, 0.0))):
        m = _meas(shape, floor=1.0, dc=0.01)
        m["recording"] = name
        (tmp_path / f"{name}.json").write_text(json.dumps(m))
    (tmp_path / "NO_SHAPE.json").write_text(json.dumps({"recording": "NO_SHAPE", "floor_power": 1.0,
                                                        "floor_power_no_dc": 1.0, "filter_shape_db": [],
                                                        "filter_shape_mhz": [], "fs_hz": 60e6}))
    out = tmp_path / "inband.md"
    rows = s.main(["--measured", str(tmp_path), "--out", str(out), "--snr-db", "20"])
    assert [r["recording"] for r in rows] == ["REC_A", "REC_B"]
    assert rows[0]["inband_snr_noise"] == pytest.approx(20 + rows[0]["extra_db_noise"])
    assert rows[1]["extra_db_noise"] < rows[0]["extra_db_noise"]
    text = out.read_text()
    assert "REC_A" in text and "REC_B" in text and "NO_SHAPE" in text   # left out, and said so
    assert str(tmp_path) not in text                                     # no local paths in the report

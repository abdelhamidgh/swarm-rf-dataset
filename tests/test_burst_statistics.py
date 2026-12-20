"""B6 measurements: realism.measure.burst_statistics and its scripts, on made-up signals with a
known answer (short ones; the full known-truth check is scripts/gate_b6_bursts.py).

Rules (written before running):
  - pure noise: no burst
  - one Wi-Fi-like burst (16.6 MHz, 0.5 ms, 15 dB) and one Bluetooth-like hop (1 MHz, 0.3 ms,
    15 dB): each found once; start / end within 5 us; centre within 0.25 MHz; bandwidth within
    max(0.3 MHz, 5%); level within 1.5 dB; power over the floor = level + 10 log10(width / span)
  - the drone's activity: a burst inside it is not reported; one ending in it is flagged
  - summary: rate, duty cycle and shares as the table says; quiet_s as the mask says
  - noise from another recording (burst_noise_level) gives the same result as its own noise
  - pieces: _join_pieces joins a flickering burst, not a neighbour on other frequencies;
    _merge_duplicates and _union_s do what they say
  - the gate: rules first; match() pairs truth and finds; the summary script writes its files
"""
import importlib.util
import json
import os

import numpy as np
import pytest

from swarmrf.realism import measure as m
from swarmrf.realism import testsignals as ts

FS = 60e6
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _signal(bursts, dur=0.1, seed=1):
    rng = np.random.default_rng(seed)
    n = int(dur * FS)
    x = ts.receiver_noise(n, FS, rng)
    f = np.fft.fftfreq(n, 1 / FS)
    dens = float(np.mean(np.abs(np.fft.fft(x)[np.abs(f) < 20e6]) ** 2) / (n * FS))
    for t0, dur_s, centre, width, lvl in bursts:
        s, L = int(t0 * FS), int(dur_s * FS)
        x[s:s + L] += ts.burst_wave(L, FS, centre, width, lvl, dens, rng)
    return x


def test_pure_noise_has_no_burst():
    x = _signal([])
    table, s = m.burst_statistics(x, np.zeros(len(x), bool), FS)
    assert table == [] and s["n_bursts"] == 0 and s["duty_cycle"] == 0.0


@pytest.mark.parametrize("centre,width", [(-10.0, 16.6), (7.3, 1.0)])
def test_one_burst_comes_back(centre, width):
    x = _signal([(0.03, 0.4e-3 if width < 2 else 0.5e-3, centre, width, 15.0)])
    table, s = m.burst_statistics(x, np.zeros(len(x), bool), FS)
    assert len(table) == 1
    b = table[0]
    dur = 0.4e-3 if width < 2 else 0.5e-3
    assert abs(b["start_s"] - 0.03) * 1e6 <= 5 and abs(b["end_s"] - (0.03 + dur)) * 1e6 <= 5
    assert abs(b["centre_mhz"] - centre) <= 0.25
    assert abs(b["bandwidth_mhz"] - width) <= max(0.3, 0.05 * width)
    assert abs(b["level_db"] - 15.0) <= 1.5
    span = FS / 1e6                                                   # the whole span, MHz
    assert b["power_over_floor_db"] == pytest.approx(b["level_db"] + 10 * np.log10(b["bandwidth_mhz"] / span),
                                                     abs=1.0)
    assert not b["touches_activity"] and not b["at_edge"]
    assert s["rate_per_s"] == pytest.approx(1 / s["quiet_s"])
    assert s["duty_cycle"] == pytest.approx((b["end_s"] - b["start_s"]) / s["quiet_s"])
    assert (s["share_wide"] == 1.0) == (width > 10)


def test_activity_hides_and_flags():
    x = _signal([(0.02, 0.4e-3, 5.0, 1.0, 15.0), (0.06, 0.5e-3, -10.0, 16.6, 15.0)])
    mask = np.zeros(len(x), bool)
    mask[int(0.0195 * FS):int(0.0215 * FS)] = True             # covers the first burst
    mask[int(0.0603 * FS):int(0.0620 * FS)] = True             # cuts the second one's end
    table, s = m.burst_statistics(x, mask, FS)
    assert len(table) == 1
    b = table[0]
    assert b["centre_mhz"] == pytest.approx(-10.0, abs=0.25) and b["touches_activity"]
    assert b["end_s"] <= 0.0603 + 5e-6
    assert s["quiet_s"] == pytest.approx((~mask).sum() / FS, rel=0.01)
    assert s["activity_share"] == pytest.approx(mask.mean(), abs=0.01)


def test_noise_from_another_recording():
    x = _signal([(0.03, 0.5e-3, 0.0, 16.6, 12.0)], seed=2)
    quiet = ts.receiver_noise(len(x), FS, np.random.default_rng(9))
    nf = m.burst_noise_level(quiet, np.zeros(len(x), bool), FS)
    own, _ = m.burst_statistics(x, np.zeros(len(x), bool), FS)
    other, s = m.burst_statistics(x, np.zeros(len(x), bool), FS, noise=nf)
    assert s["noise_source"] == "given" and len(own) == len(other) == 1
    assert other[0]["level_db"] == pytest.approx(own[0]["level_db"], abs=0.5)


def test_join_pieces():
    from scipy import ndimage
    g = np.zeros((20, 30), bool)
    g[2:5, 10:12] = True        # a flickering burst: two pieces, same frequencies, 2 cells apart
    g[7:9, 10:12] = True
    g[7:9, 20:28] = True        # another radio at other frequencies at the same time
    lab, n = m._join_pieces(*ndimage.label(g))
    assert n == 2
    assert lab[3, 10] == lab[8, 10] != lab[8, 22]
    g[13:15, 10:12] = True      # too far after (5 cells): its own burst
    lab, n = m._join_pieces(*ndimage.label(g))
    assert n == 3


def test_merge_and_union():
    a = {"start_s": 0.0, "end_s": 1.0, "low_mhz": 0.0, "high_mhz": 1.0, "centre_mhz": 0.5, "bandwidth_mhz": 1.0,
         "duration_us": 1e6, "touches_activity": False, "at_edge": False, "level_db": 10.0}
    b = dict(a, start_s=0.5, end_s=1.5, duration_us=1e6)
    c = dict(a, low_mhz=10.0, high_mhz=11.0, centre_mhz=10.5)
    out = m._merge_duplicates([a, b, c])
    assert len(out) == 2 and out[0]["end_s"] == 1.5 and out[0]["duration_us"] == pytest.approx(1.5e6)
    assert m._union_s([a, b, c]) == pytest.approx(1.5)


def test_gate_match_and_rules_first(tmp_path):
    g = _load("gate_b6_bursts")
    t = [{"start_s": 0.0, "end_s": 1.0, "centre_mhz": 0.0, "bandwidth_mhz": 16.6}]
    f = [{"start_s": 0.1, "end_s": 0.9, "centre_mhz": 0.4}, {"start_s": 2.0, "end_s": 3.0, "centre_mhz": 0.0}]
    pairs, extra = g.match(t, f)
    assert pairs[0][1] is f[0] and extra == [f[1]]
    out = str(tmp_path / "rep.md")
    with pytest.raises(ValueError):                         # no rules file: no report
        g.gates.write_gate_report(g.STEP, {"rules": g.RULES, "rows": []}, out)
    g.main(["--write-rules", "--out", out])
    assert os.path.isfile(out)


def test_summary_script(tmp_path):
    from swarmrf.io import save_conditioned, write_catalog
    x = _signal([(0.03, 0.5e-3, 0.0, 16.6, 15.0)], dur=0.05)
    p = str(tmp_path / "AIR_0010_00_conditioned.npz")
    save_conditioned(p, x, np.zeros(len(x), bool), {"fs_hz": FS, "drone": "AIR"})
    write_catalog(str(tmp_path / "cat.csv"), [{"drone_model": "DJI_Air_2S", "condition": "clean",
                                                "source_file": "AIR_0010_00.dat", "conditioned_npz_path": p,
                                                "fs_hz": FS, "fc_hz": 2437.5e6, "duration_s": 0.05,
                                                "activity_fraction": 0.0}])
    ms = _load("measure_bursts")
    out = tmp_path / "bursts"
    rows = ms.main(["--catalog", str(tmp_path / "cat.csv"), "--out", str(out), "--measured", ""])
    assert len(rows) == 1 and rows[0]["n_bursts"] == 1
    name = rows[0]["recording"]
    assert (out / f"{name}_bursts.csv").is_file() and (out / "summary.md").is_file()
    s = json.loads((out / f"{name}_bursts.json").read_text())
    assert s["condition"] == "clean" and s["n_bursts"] == 1
    assert rows[0]["activity_share_clean_twin"] == pytest.approx(rows[0]["activity_share"])
    assert str(tmp_path) not in (out / "summary.md").read_text()
    assert ms.twin_key("AIR_0010_00") == "AIR_00" and ms.twin_key("odd name") is None


def test_dc_offset_wandering_is_not_a_burst_and_wifi_across_0_hz_stays_whole():
    rng = np.random.default_rng(5)
    n = int(0.1 * FS)
    x = ts.receiver_noise(n, FS, rng)
    dens = float(np.mean(np.abs(x) ** 2)) / FS
    x = x + ts.dc_wobble(n, FS, rng, level_db=8.0, noise_density=dens)
    table, _ = m.burst_statistics(x, np.zeros(n, bool), FS)
    assert table == []
    x[int(0.03 * FS):int(0.0305 * FS)] += ts.burst_wave(int(0.0005 * FS), FS, 0.0, 16.6, 15.0, dens, rng)
    table, _ = m.burst_statistics(x, np.zeros(n, bool), FS)
    assert len(table) == 1
    assert table[0]["centre_mhz"] == pytest.approx(0.0, abs=0.25)
    assert table[0]["bandwidth_mhz"] == pytest.approx(16.6, abs=0.5)


def test_known_band_labels():
    rng = np.random.default_rng(6)
    n = int(0.1 * FS)
    x = ts.receiver_noise(n, FS, rng)
    dens = float(np.mean(np.abs(x) ** 2)) / FS
    x, on = ts.add_band(x, FS, 20.0, 22.0, 12.0, 0.3, rng, noise_density=dens)
    s0 = int(0.05 * FS)
    x[s0:s0 + int(0.0004 * FS)] += ts.burst_wave(int(0.0004 * FS), FS, -8.0, 1.0, 15.0, dens, rng)
    bands = ts.band_times_of(on, FS, 20.0, 22.0)
    table, s = m.burst_statistics(x, np.zeros(n, bool), FS, bands=bands)
    own = [b for b in table if 20.0 <= b["centre_mhz"] <= 22.0]
    other = [b for b in table if abs(b["centre_mhz"] + 8.0) < 0.5]
    assert own and all(b["in_known_band"] is True for b in own)
    assert len(other) == 1 and other[0]["in_known_band"] is False
    assert s["bands_given"] and s["n_in_known_band"] == len(own)
    assert s["outside_known_bands"]["n_bursts"] == len(table) - len(own) - s["n_band_unknown"]
    without, s2 = m.burst_statistics(x, np.zeros(n, bool), FS)
    assert all(b["in_known_band"] is None for b in without) and not s2["bands_given"]

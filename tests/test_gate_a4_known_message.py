"""The A4 known-message fit (scripts/gate_a4_known_message.py) on made-up measurement files.

Rules (written before running):
  - the fit gives back the applied q_gain and phase exactly (float32 precision), both ways
    (from mu and from nu), on every protocol message type, with a leftover near zero
  - the three broken versions (no flaws, phase sign flipped, imbalance without the filter) fail V1
  - a file with q_gain exactly 1 is still caught by "no flaws" (the phase and the filter)
  - a file without flaw values is left out and named
  - on a folder of files: V1 PASS, V4a-c FAIL as required, verdict PASS; rules first: no report
    without the rules file
"""
import importlib.util
import json
import os

import numpy as np
import pytest

from swarmrf.config import Config

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "gate_a4_known_message", os.path.join(os.path.dirname(HERE), "scripts", "gate_a4_known_message.py"))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

FS = 60e6
MHZ = list(np.round(-30 + 60 / 64 / 2 + 60 / 64 * np.arange(64), 3))


def _file(name, gain=1.003, phase=0.7, seed=1):
    shape = list(np.round(-0.5 + np.random.default_rng(seed).normal(0, 0.8, 64), 2))
    return {"recording": name, "fs_hz": FS, "q_gain": gain, "iq_phase_deg": phase,
            "filter_shape_db": shape, "filter_shape_mhz": MHZ}


@pytest.fixture(scope="module")
def msgs():
    return g.make_messages(Config(), 1, 2)


def test_every_type_is_there(msgs):
    assert {t for t, _ in msgs} == {mt.value for mt in g.MsgType}


def test_recover_formulas():
    gain, phi = 0.995, np.radians(-1.3)
    mu, nu = (1 + gain * np.exp(1j * phi)) / 2, (1 - gain * np.exp(-1j * phi)) / 2
    for gg, pp in g.recover(mu, nu):
        assert gg == pytest.approx(gain, abs=1e-12)
        assert pp == pytest.approx(-1.3, abs=1e-10)


def test_fit_gives_back_the_applied_flaws(msgs):
    m = _file("REC")
    r = g.check_set(msgs, m, FS, m)
    assert r["v1"]
    assert r["gain_err"] < 1e-7 and r["phase_err_deg"] < 1e-5 and r["leftover"] < 1e-12


def test_broken_versions_fail(msgs):
    m = _file("REC")
    assert not g.check_set(msgs, m, FS, None)["v1"]
    flip = g.check_set(msgs, m, FS, dict(m, iq_phase_deg=-0.7))
    assert not flip["v1"] and flip["phase_err_deg"] == pytest.approx(1.4, abs=1e-3)
    nofilt = g.check_set(msgs, m, FS, {"q_gain": 1.003, "iq_phase_deg": 0.7, "dummy": True})
    assert not nofilt["v1"] and nofilt["leftover"] > 1e-4


def test_gain_exactly_one_still_caught(msgs):
    m = _file("REC", gain=1.0)
    assert g.check_set(msgs, m, FS, m)["v1"]
    assert not g.check_set(msgs, m, FS, None)["v1"]


def test_folder_run_and_rules_first(tmp_path):
    folder = tmp_path / "measured"
    folder.mkdir()
    for k, (name, gain, phase) in enumerate((("AAA_00", 1.003, 0.7), ("BBB_00", 0.996, 1.1))):
        (folder / f"{name}.json").write_text(json.dumps(_file(name, gain, phase, seed=k)))
    no = _file("CCC_00")
    no["q_gain"] = no["iq_phase_deg"] = None
    (folder / "CCC_00.json").write_text(json.dumps(no))
    out = tmp_path / "report.md"
    with pytest.raises(Exception):                      # no rules file yet: refused
        g.main(["--measured", str(folder), "--out", str(out), "--n-per-type", "1"])
    g.main(["--write-rules", "--out", str(out)])
    res = g.main(["--measured", str(folder), "--out", str(out), "--n-per-type", "1"])
    assert res["verdict"] == "PASS"
    text = out.read_text()
    assert "CCC_00" in text and str(tmp_path) not in text
    ev = json.loads((tmp_path / f"{g.STEP}_evidence.json").read_text())
    assert ev["left_out"] == ["CCC_00"] and set(ev["recordings"]) == {"AAA_00", "BBB_00"}

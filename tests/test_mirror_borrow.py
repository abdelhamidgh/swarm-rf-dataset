"""AIR_0010_00 borrows its near-centre mirror from AIR_0010_01 (realism.receiver.with_borrowed_mirror).

Pass rules: docs/validation/A4_receiver_flaws.md, section 6."""
import json
import os
import sys

import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.realism import receiver
from swarmrf.realism.params import load_measurements
from swarmrf.realism.receiver import MIRROR_KEYS, apply_receiver_flaws, with_borrowed_mirror

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
FS = 60e6
SHAPE = {"filter_shape_mhz": [-30.0, -10.0, 0.0, 10.0, 30.0], "filter_shape_db": [-20.0, -1.0, 0.0, -1.0, -20.0]}


def _file(q_gain, phase, irr, floor=1e-3, shape=SHAPE, **extra):
    return {"floor_power": floor, "band_low_mhz": None, "band_high_mhz": None, "band_on_frac": 0.0,
            "q_gain": q_gain, "iq_phase_deg": phase, "image_rejection_db": irr, "filter_edge_db": 20.0,
            **shape, **extra}


OWN_NULL = _file(None, None, None, floor=4.8e-3)
DONOR = _file(0.99735, 0.87, 42.261, floor=9.9e-3,
              shape={"filter_shape_mhz": [-30.0, 0.0, 30.0], "filter_shape_db": [-10.0, 0.0, -10.0]})


def _loader(files):
    return lambda name: files[name]


# --- rule 1: the listed recording gets the donor's mirror, and keeps everything else of its own ------
def test_the_listed_recording_gets_the_donor_mirror_and_keeps_its_own_filter_and_floor():
    out = with_borrowed_mirror(OWN_NULL, "AIR_0010_00", _loader({"AIR_0010_01": DONOR}))
    for k in MIRROR_KEYS:
        assert out[k] == DONOR[k]
    assert out["mirror_borrowed_from"] == "AIR_0010_01"
    for k in ("floor_power", "filter_shape_mhz", "filter_shape_db", "filter_edge_db"):
        assert out[k] == OWN_NULL[k]
    assert OWN_NULL["q_gain"] is None and "mirror_borrowed_from" not in OWN_NULL   # input not changed


# --- rule 2: every other recording comes back as the very same object (bit for bit) -----------------
@pytest.mark.parametrize("name", ["AIR_0010_01", "DIS_0010_00", "MA1_0010_01", "MIN_0010_00", "ANY"])
def test_every_other_recording_comes_back_unchanged(name):
    meas = _file(1.01, 0.5, 40.0)
    assert with_borrowed_mirror(meas, name, _loader({})) is meas
    assert with_borrowed_mirror(None, name, _loader({})) is None


# --- rule 3: a file with its own mirror values is never overwritten ---------------------------------
@pytest.mark.parametrize("own", [(1.015, -1.0), (1.015, None), (None, -1.0)])
def test_own_values_are_never_overwritten(own):
    """Made-up values (A4 V1e), a later re-measurement, or one value only: never borrowed."""
    meas = _file(*own, 40.0)
    assert with_borrowed_mirror(meas, "AIR_0010_00", _loader({"AIR_0010_01": DONOR})) is meas


# --- rule 4: a null mirror without a borrow entry still stops (V1d rule 5 unchanged) -----------------
@pytest.mark.parametrize("key", ["q_gain", "iq_phase_deg"])
def test_a_null_mirror_without_a_borrow_entry_still_stops(key):
    meas = {**_file(1.0, 0.0, 40.0), key: None}
    out = with_borrowed_mirror(meas, "DIS_0010_00", _loader({}))
    with pytest.raises(ValueError, match=key):
        apply_receiver_flaws(np.ones(64, np.complex64), out, FS)


# --- rule 5: a bad donor stops with a clear error ----------------------------------------------------
def test_a_donor_with_a_null_mirror_stops():
    with pytest.raises(ValueError, match="null too"):
        with_borrowed_mirror(OWN_NULL, "AIR_0010_00", _loader({"AIR_0010_01": _file(None, None, None)}))


def test_a_donor_of_another_drone_stops(monkeypatch):
    monkeypatch.setitem(receiver.MIRROR_BORROW, "AIR_0010_00", "DIS_0010_00")
    with pytest.raises(ValueError, match="same drone"):
        with_borrowed_mirror(OWN_NULL, "AIR_0010_00", _loader({"DIS_0010_00": DONOR}))


def test_a_missing_donor_file_stops(tmp_path):
    (tmp_path / "AIR_0010_00.json").write_text(json.dumps(OWN_NULL))
    with pytest.raises(FileNotFoundError):
        with_borrowed_mirror(OWN_NULL, "AIR_0010_00", lambda n: load_measurements(str(tmp_path), n))


# --- rule 6: the committed measurement files ---------------------------------------------------------
@pytest.mark.skipif(not os.path.isfile(os.path.join(MEASURED, "AIR_0010_00.json")), reason="no measurement files")
def test_the_committed_files_give_air_0010_01_mirror_with_air_0010_00_filter():
    own = load_measurements(MEASURED, "AIR_0010_00")
    donor = load_measurements(MEASURED, "AIR_0010_01")
    assert own["q_gain"] is None and own["iq_phase_deg"] is None        # why the borrowing exists
    out = with_borrowed_mirror(own, "AIR_0010_00", lambda n: load_measurements(MEASURED, n))
    assert (out["q_gain"], out["iq_phase_deg"]) == (donor["q_gain"], donor["iq_phase_deg"])
    x = np.exp(2j * np.pi * 3e6 * np.arange(6000) / FS).astype(np.complex64)
    expected = apply_receiver_flaws(x, {**own, "q_gain": donor["q_gain"],
                                        "iq_phase_deg": donor["iq_phase_deg"]}, FS)
    assert np.array_equal(apply_receiver_flaws(x, out, FS), expected)
    with pytest.raises(ValueError, match="q_gain"):                    # without the borrowing: stops
        apply_receiver_flaws(x, own, FS)


# --- rule 7: end to end through assembly.run_batch ----------------------------------------------------
def _demo_catalog(tmp_path):
    """The demo corpus, with its first recording renamed AIR_0010_00 (so its measurement file is used)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    from swarmrf.io import read_catalog
    path = make_demo_corpus.build(str(tmp_path / "corpus"))
    cat = read_catalog(path)
    cat.loc[0, "source_file"] = "AIR_0010_00.dat"
    cat.to_csv(path, index=False)
    return path


def _flaws_folder(tmp_path):
    folder = tmp_path / "flaws"
    folder.mkdir()
    (folder / "AIR_0010_00.json").write_text(json.dumps(OWN_NULL))
    (folder / "AIR_0010_01.json").write_text(json.dumps(DONOR))           # not in the catalog
    (folder / "default.json").write_text(json.dumps(_file(1.01, 0.5, 40.0)))
    return str(folder)


def _run(tmp_path, monkeypatch):
    """run_batch on the demo corpus; returns {pair id: flaws dict given to the message chain}."""
    from swarmrf import assembly
    from swarmrf.cli import DEMO_SPS
    from swarmrf.realism.chain import MessageChain
    seen, pair = {}, {}

    class Spy(MessageChain):
        def __init__(self, *a, flaws=None, **k):
            seen[pair["id"]] = flaws
            super().__init__(*a, flaws=flaws, **k)

    original_seed = assembly.pair_seed

    def note_pair(pair_id, seed):
        pair["id"] = pair_id
        return original_seed(pair_id, seed)

    monkeypatch.setattr(assembly, "MessageChain", Spy)
    monkeypatch.setattr(assembly, "pair_seed", note_pair)
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, receiver_flaws_dir=_flaws_folder(tmp_path),
                 apply_receiver_flaws=True)
    assembly.run_batch(_demo_catalog(tmp_path), cfg, str(tmp_path / "iq"))
    return seen


def test_run_batch_gives_air_0010_00_the_borrowed_mirror(tmp_path, monkeypatch):
    seen = _run(tmp_path, monkeypatch)
    as_a = {p: f for p, f in seen.items() if p.split("__")[0].startswith("DEMO_Air")}
    assert as_a, "the demo corpus must put AIR_0010_00 first in at least one pair"
    for flaws in as_a.values():
        assert flaws["q_gain"] == DONOR["q_gain"] and flaws["iq_phase_deg"] == DONOR["iq_phase_deg"]
        assert flaws["floor_power"] == OWN_NULL["floor_power"] and flaws["mirror_borrowed_from"] == "AIR_0010_01"
    for p, flaws in seen.items():
        if p not in as_a:
            assert "mirror_borrowed_from" not in flaws and flaws["q_gain"] == 1.01


def test_off_must_fail_without_the_borrow_entry_run_batch_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(receiver, "MIRROR_BORROW", {})
    with pytest.raises(ValueError, match="q_gain"):
        _run(tmp_path, monkeypatch)

"""End-to-end + regression tests for the 8 pipeline bug fixes (Stages 4-6)."""
import os
import subprocess
import sys
import numpy as np

from swarmrf.config import Config
from swarmrf.synthesis import synthesize_and_insert
from swarmrf.assembly import (pair_seed, recording_ids, assign_recording_splits,
                              cut_and_label_pair)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _stream_with_gap(noise=0.05):
    """Two active regions with a silent gap (holding only receiver noise) between."""
    rng = np.random.default_rng(0)
    n = 2_000_000
    iq = (noise * (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)).astype(np.complex64)
    for a, b in ((0, 400_000), (1_600_000, n)):
        iq[a:b] += (rng.standard_normal(b - a) + 1j * rng.standard_normal(b - a)).astype(np.complex64)
    gaps = [{"start_sample": 400_000, "end_sample": 1_600_000, "duration_s": 0.02}]
    return iq, gaps


# --- bug 1: reproducible across Python processes -----------------------------
def test_pair_seed_is_stable_across_processes():
    code = ("import sys; sys.path.insert(0, %r); "
            "from swarmrf.assembly import pair_seed; print(pair_seed('A__B', 7))"
            % os.path.join(ROOT, "src"))
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, env={**os.environ, "PYTHONHASHSEED": str(s)}).stdout
            for s in (1, 2, 3)}
    assert len(outs) == 1 and outs.pop().strip() == str(pair_seed("A__B", 7))


# --- bug 2: no recording in two splits; same-model recordings get distinct ids
def test_recording_split_has_no_overlap():
    import pandas as pd
    cat = pd.DataFrame({"drone_model": ["A", "B", "C", "D", "E", "Mavic", "Mavic"]})
    ids = recording_ids(cat)
    assert "Mavic#1" in ids and "Mavic#2" in ids and len(set(ids)) == 7
    split, _ = assign_recording_splits(ids, np.random.default_rng(0))
    for sp in set(split.values()):
        assert sum(v == sp for v in split.values()) >= 2   # each split can form a pair


def test_few_recordings_give_no_held_out_split():
    split, note = assign_recording_splits(["A", "B", "C"], np.random.default_rng(0))
    assert set(split.values()) == {"train"} and note


# --- packet slivers, message-type labels, real activity ----------------------
def _label(packets, mask1, mask2, cfg=Config(fs_hz=1000, example_ms=100.0)):
    N = 400                                                # 4 examples of 100 samples
    ins = [{"inserted": True, "pkt_start": a, "pkt_end": b, "msg_type": t} for a, b, t in packets]
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        return cut_and_label_pair(np.zeros(N, np.complex64), ins, mask1, mask2,
                                  1000, ["A", "B"], 0.1, d, "A__B", cfg)


def test_packet_sliver_is_partial_not_present():
    m = np.zeros(400, bool)
    rows = _label([(90, 130, "BEACON")], m, m)  # 25% in example 0, 75% in example 1
    assert not rows[0]["interdrone_present"] and rows[0]["interdrone_partial"]
    assert rows[1]["interdrone_present"] and not rows[1]["interdrone_partial"]
    assert abs(rows[1]["interdrone_overlap_frac"] - 0.75) < 1e-9


def test_message_types_are_labeled():
    m = np.zeros(400, bool)
    rows = _label([(110, 120, "BEACON"), (150, 160, "ACK")], m, m)
    assert rows[1]["num_packets"] == 2 and rows[1]["interdrone_msg_types"] == "BEACON;ACK"
    assert rows[0]["interdrone_msg_types"] == "none"


def test_activity_comes_from_the_masks_and_drones_can_overlap():
    m1 = np.zeros(400, bool); m1[0:2] = True    # D1 transmits 2 samples (2% of example 0)
    m2 = np.zeros(400, bool); m2[0:50] = True   # D2 transmits at the SAME time (overlap)
    rows = _label([], m1, m2)
    assert abs(rows[0]["drone_a_active_frac"] - 0.02) < 1e-9
    assert abs(rows[0]["drone_b_active_frac"] - 0.50) < 1e-9
    assert rows[0]["drones_active"] == "A;B"    # both active together: no turns for recordings
    assert rows[1]["drones_active"] == "none"


# --- clean insertion: no noise, one fixed message power -----------------------
def test_clean_insertion_adds_nothing_but_messages():
    cfg = Config(insert_prob=1.0, fs_hz=60_000_000, msg_power=2.0)
    iq, gaps = _stream_with_gap()
    gaps = [{"start_sample": a, "end_sample": a + 100_000, "duration_s": 0}
            for a in range(400_000, 1_500_000, 150_000)]          # several gaps
    out, ins = synthesize_and_insert(iq, gaps, cfg, np.random.default_rng(1), cfg.fs_hz)
    placed = [r for r in ins if r["inserted"]]
    assert len(placed) >= 2

    outside = np.ones(len(iq), bool)
    for r in placed:
        outside[r["pkt_start"]:r["pkt_end"]] = False
        added = out[r["pkt_start"]:r["pkt_end"]] - iq[r["pkt_start"]:r["pkt_end"]]
        assert abs(np.mean(np.abs(added) ** 2) - 2.0) < 1e-3      # exactly the fixed power
        assert r["msg_power"] == 2.0
    assert np.array_equal(out[outside], iq[outside])               # no noise anywhere else


def test_both_drones_send_with_reasons_and_sequence_numbers():
    cfg = Config(insert_prob=0.6, fs_hz=60_000_000)
    iq, _ = _stream_with_gap()
    gaps = [{"start_sample": a, "end_sample": a + 60_000, "duration_s": 0}
            for a in range(400_000, 1_550_000, 70_000)]
    gaps.append({"start_sample": 1_590_000, "end_sample": 1_595_000, "duration_s": 0})  # too short
    _, ins = synthesize_and_insert(iq, gaps, cfg, np.random.default_rng(3), cfg.fs_hz)
    placed = [r for r in ins if r["inserted"]]
    assert {r["src_id"] for r in placed} == {1, 2}                 # both directions exist
    assert all(r["dst_id"] != r["src_id"] for r in placed)
    for d in (1, 2):                                              # each drone counts 0, 1, 2, ...
        seqs = [r["seq_no"] for r in placed if r["src_id"] == d]
        assert seqs == list(range(len(seqs)))
    reasons = {r["skip_reason"] for r in ins if not r["inserted"]}
    assert reasons <= {"not_selected", "gap_too_short", "did_not_fit", "outside_slot"} and reasons


def test_messages_stay_inside_the_senders_own_slot():
    slot = int(Config().slot_ms * 1e-3 * 60_000_000)               # 120,000 samples
    iq, _ = _stream_with_gap()
    gaps = [{"start_sample": a, "end_sample": a + 60_000, "duration_s": 0}
            for a in range(400_000, 1_550_000, 70_000)]
    for seed in range(5):
        _, ins = synthesize_and_insert(iq, gaps, Config(insert_prob=1.0, fs_hz=60_000_000),
                                       np.random.default_rng(seed), 60_000_000)
        for r in [r for r in ins if r["inserted"]]:
            k = r["pkt_start"] // slot
            assert (r["pkt_end"] - 1) // slot == k                # never crosses into the next slot
            assert r["src_id"] == (1 if k % 2 == 0 else 2) == r["slot_owner"]   # sender owns the slot


def test_message_that_cannot_fit_its_slot_is_logged_outside_slot():
    # the gap's usable part is 10,000 samples in slot 0 + 10,000 in slot 1:
    # big enough for a ~12,500-sample message overall, but not inside one slot
    slot = 120_000
    gap = [{"start_sample": slot - 16_000, "end_sample": slot + 16_000, "duration_s": 0}]
    iq, _ = _stream_with_gap()
    for seed in range(5):
        _, ins = synthesize_and_insert(iq, gap, Config(insert_prob=1.0, fs_hz=60_000_000),
                                       np.random.default_rng(seed), 60_000_000)
        assert not ins[0]["inserted"] and ins[0]["skip_reason"] == "outside_slot"
        assert ins[0]["slot_owner"] in (1, 2)


def test_links_label_names_sender_and_receiver():
    m = np.zeros(400, bool)
    ins = [{"inserted": True, "pkt_start": 110, "pkt_end": 120, "msg_type": "ACK", "src_id": 2, "dst_id": 1}]
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        rows = cut_and_label_pair(np.zeros(400, np.complex64), ins, m, m, 1000,
                                  ["A", "B"], 0.1, d, "A__B", Config(fs_hz=1000))
    assert rows[1]["interdrone_links"] == "B->A" and rows[0]["interdrone_links"] == "none"


# --- end to end (+ bugs 7, 8 via the validation report) ----------------------
def test_full_demo_build(tmp_path):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))

    from swarmrf.assembly import run_batch
    from swarmrf.validation import validate
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS)
    iq_dir = str(tmp_path / "iq")
    labels, insertions, fs = run_batch(catalog, cfg, iq_dir)

    assert labels is not None and len(labels) > 0
    assert set(labels["split"]) == {"train", "val", "test"}
    for sp, g in labels.groupby("split"):            # no recording shared across splits
        others = labels[labels["split"] != sp]
        assert not (set(g["rec_a"]) | set(g["rec_b"])) & (set(others["rec_a"]) | set(others["rec_b"]))

    report, bal = validate(labels, iq_dir, fs, str(tmp_path), cfg)
    with open(report, encoding="utf-8") as report_file:
        text = report_file.read()
    assert "balanced acc" in text and "always-" in text and "t-interval" in text
    assert bal is not None


def _catalog(models):
    """A small catalog: drone_model and recording_id like the real one."""
    import pandas as pd
    from swarmrf.assembly import recording_ids
    cat = pd.DataFrame({"drone_model": models})
    cat["recording_id"] = recording_ids(cat)
    return cat


def test_split_keeps_two_models_in_every_split():
    """With a model map, every split holds two different drone models.
    Model names may contain '#' (the catalog column is used, not the id)."""
    cat = _catalog(["A#x", "A#x", "B", "B"])
    model_of = dict(zip(cat["recording_id"], cat["drone_model"]))
    for seed in range(20):
        split, _ = assign_recording_splits(list(cat["recording_id"]),
                                           np.random.default_rng(seed), model_of=model_of)
        for sp in set(split.values()):
            members = {model_of[r] for r, s in split.items() if s == sp}
            assert members == {"A#x", "B"}, (seed, split)


def test_select_pairs_never_pairs_same_model_when_disabled():
    """The pair filter behind run_batch: no pair has two recordings of the same
    model when allow_same_drone_pairs is False, and same-model pairs come back
    when it is True."""
    from swarmrf.assembly import select_pairs
    cat = _catalog(["A", "A", "B", "B"])
    model_of = dict(zip(cat["recording_id"], cat["drone_model"]))
    split, _ = assign_recording_splits(list(cat["recording_id"]),
                                       np.random.default_rng(7), model_of=model_of)
    cat["split"] = cat["recording_id"].map(split)
    pairs = select_pairs(cat, allow_same_drone_pairs=False)
    assert len(pairs) == 2                                   # one pair per split
    for i, j in pairs:
        assert cat.at[i, "drone_model"] != cat.at[j, "drone_model"]
        assert cat.at[i, "split"] == cat.at[j, "split"]
    cat["split"] = "train"                                   # everything in one split
    assert len(select_pairs(cat, allow_same_drone_pairs=True)) == 6
    assert len(select_pairs(cat, allow_same_drone_pairs=False)) == 4


def test_one_drone_model_gives_a_note_and_default_matches_yaml():
    """One drone model + no same-drone pairs: say so (not a silent 0 pairs).
    And the value in configs/default.yaml equals the Config default, so
    metadata.json shows what the team expects."""
    ids = ["A#1", "A#2", "A#3", "A#4"]
    split, note = assign_recording_splits(ids, np.random.default_rng(0),
                                          model_of={r: "A" for r in ids})
    assert note and "one drone model" in note
    here = os.path.dirname(os.path.abspath(__file__))
    yaml_cfg = Config.from_yaml(os.path.join(here, "..", "configs", "default.yaml"))
    assert yaml_cfg.allow_same_drone_pairs == Config().allow_same_drone_pairs


def test_select_pairs_caps_pairs_per_recording():
    import pandas as pd
    from collections import Counter
    from swarmrf.assembly import select_pairs
    cat = pd.DataFrame({"drone_model": list("ABCDEFAB"), "split": ["train"] * 8})
    full = select_pairs(cat, False)
    capped = select_pairs(cat, False, max_per_recording=2)
    assert set(capped) <= set(full) and len(capped) < len(full)
    use = Counter(i for p in capped for i in p)
    assert max(use.values()) <= 2
    assert select_pairs(cat, False, 0) == full                # 0 = every pair, as before
    assert select_pairs(cat, False, 2) == capped              # fixed: same pairs every time


def test_all_recordings_split_puts_every_example_in_one_split(tmp_path):
    """The extra test set: every recording, and so every example, in the test split; the check
    model has no train split there, and the pair-by-pair cross-check still runs."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_demo_corpus
    catalog = make_demo_corpus.build(str(tmp_path / "corpus"))
    from swarmrf.assembly import run_batch
    from swarmrf.validation import validate
    from swarmrf.cli import DEMO_SPS
    cfg = Config(fs_hz=2_000_000, example_ms=5.0, sps=DEMO_SPS, all_recordings_split="test")
    iq_dir = str(tmp_path / "iq")
    labels, insertions, fs = run_batch(catalog, cfg, iq_dir)
    assert len(labels) > 0 and set(labels["split"]) == {"test"}
    report, _ = validate(labels, iq_dir, fs, str(tmp_path), cfg)
    assert os.path.exists(report)


def test_all_recordings_split_rejects_unknown_split():
    import pytest
    with pytest.raises(ValueError):
        Config(all_recordings_split="extra")
    assert Config().all_recordings_split == ""                  # default: split by split_fracs

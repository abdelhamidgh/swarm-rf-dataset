"""Member 4: independent invariants and boundary/negative cases."""
import numpy as np
import pytest
from swarmrf.config import Config
from swarmrf.synthesis import generate_packet, synthesize_and_insert
from swarmrf.overlay import tdma_overlay
from swarmrf.assembly import cut_and_label_pair
from swarmrf.clean_checks import runs, channel_statistics, check_insertions, check_labels


@pytest.mark.parametrize("power", [0.05, 1.0, 2.0])
@pytest.mark.parametrize("seed", [0, 7, 31])
def test_clean_packets_respect_gaps_power_and_unchanged_samples(power, seed):
    # Real messages are a FIXED number of samples (bits x sps), so they only last
    # ~0.2 ms at the real 60 MS/s. At 2 MS/s they would be ~6.5 ms, longer than a
    # 2 ms slot, and could never be inserted. Hence the realistic rate here.
    fs = 60_000_000
    cfg = Config(fs_hz=fs, msg_power=power, insert_prob=1)
    rng = np.random.default_rng(900)
    n = 2_000_000                                   # 33 ms
    before = (0.03*(rng.normal(size=n)+1j*rng.normal(size=n))).astype(np.complex64)
    original = before.copy()
    activity = np.ones(n, bool)
    gaps = [{"start_sample": s, "end_sample": s+480_000} for s in (100_000, 700_000, 1_300_000)]   # 8 ms each
    for g in gaps:
        activity[g["start_sample"]:g["end_sample"]] = False
    after, log = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(seed), fs)
    count = check_insertions(before, after, gaps, log, activity, power, fs, slot_ms=cfg.slot_ms)
    assert count == sum(r["inserted"] for r in log) and count >= 1, "checker count must match the log, and not be vacuous"
    assert np.array_equal(before, original), "input mutated"
    again, log2 = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(seed), fs)
    assert np.array_equal(after, again) and log == log2


def test_real_message_duration_at_60MSps():
    """Specification: every real message lasts 0.2-0.26 ms at 60 MS/s."""
    cfg = Config()
    rng = np.random.default_rng(0)
    seen = set()
    for _ in range(300):
        packet, name = generate_packet(cfg, rng, cfg.fs_hz, 1, 2, 0)
        seen.add(name)
        assert 0.0002 <= len(packet) / cfg.fs_hz <= 0.00026, name
        assert np.isclose(np.mean(np.abs(packet) ** 2), 1.0, rtol=1e-3), "packet must have unit power"
    assert len(seen) == 5, "all five message types should appear"


@pytest.mark.parametrize("length,prob,reason", [(100, 0, "not_selected"), (400, 1, "gap_too_short"), (401, 1, "did_not_fit")])
def test_each_skip_reason(length, prob, reason):
    cfg = Config(fs_hz=2_000_000, insert_prob=prob)
    before = np.zeros(10000, np.complex64)
    gaps = [{"start_sample": 100, "end_sample": 100+length}]
    after, log = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(0), cfg.fs_hz)
    assert log[0]["skip_reason"] == reason and not log[0]["inserted"]
    assert check_insertions(before, after, gaps, log, np.zeros(10000, bool), cfg.msg_power, cfg.fs_hz) == 0
    assert np.array_equal(before, after)


def test_no_gaps_changes_nothing():
    x = np.ones(20, np.complex64)
    y, log = synthesize_and_insert(x, [], Config(), np.random.default_rng(0), 2_000_000)
    assert log == [] and np.array_equal(x, y)


# Slot geometry: fs=10 kHz, slot_ms=2 -> slots of 20 samples; margin=int(0.1 ms*fs)=1.
# usable window of a gap (s,e) is [s+1, e-1). A message must fit inside ONE slot.
@pytest.mark.parametrize("gap,plen,outcome,owner", [
    ((0, 21), 19, "inserted", 1),        # exact fit: usable [1,20) == 19 samples
    ((0, 21), 18, "inserted", 1),        # one sample to spare
    ((0, 21), 20, "did_not_fit", None),  # one sample too long for the whole gap
    ((0, 22), 20, "outside_slot", None), # fits the gap (20) but no slot window has 20
    ((20, 41), 19, "inserted", 2),       # slot 1 belongs to drone 2
    ((20, 42), 20, "outside_slot", None),
])
def test_slot_geometry_exact_fit_and_one_sample_boundary(monkeypatch, gap, plen, outcome, owner):
    monkeypatch.setattr("swarmrf.synthesis.generate_packet",
                        lambda *args: (np.ones(plen, np.complex64), "ACK"))
    cfg = Config(fs_hz=10000, insert_prob=1, slot_ms=2.0, msg_power=1.0)
    before = np.zeros(100, np.complex64)
    gaps = [{"start_sample": gap[0], "end_sample": gap[1]}]
    after, log = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(1), 10000)
    rec = log[0]
    expected_count = int(outcome == "inserted")
    assert check_insertions(before, after, gaps, log, np.zeros(100, bool), 1, 10000,
                            slot_ms=cfg.slot_ms) == expected_count
    if outcome == "inserted":
        assert rec["inserted"] and rec["src_id"] == owner and rec["dst_id"] == 3 - owner
        assert rec["pkt_end"] - rec["pkt_start"] == plen
    else:
        assert not rec["inserted"] and rec["skip_reason"] == outcome
        assert np.array_equal(before, after)


@pytest.mark.parametrize("damage", ["crosses_slot", "wrong_owner", "fake_outside_slot", "outside_slot_tiny_gap"])
def test_checker_rejects_slot_violations(damage):
    fs, slot_ms = 10000, 2.0
    before = np.zeros(100, np.complex64)
    rec = {"gap_id": 0, "gap_start": 0, "gap_end": 60, "inserted": True, "skip_reason": "",
           "pkt_start": 21, "pkt_end": 40, "msg_power": 1, "slot_index": 1, "slot_owner": 2,
           "src_id": 2, "dst_id": 1}
    gaps = [{"start_sample": 0, "end_sample": 60}]
    after = before.copy(); after[21:40] = 1
    check_insertions(before, after, gaps, [dict(rec)], np.zeros(100, bool), 1, fs, slot_ms=slot_ms)  # valid baseline
    if damage == "crosses_slot":
        rec.update(pkt_start=15, pkt_end=34, slot_index=0, slot_owner=1, src_id=1, dst_id=2)
        after = before.copy(); after[15:34] = 1
    elif damage == "wrong_owner":
        rec.update(src_id=1, dst_id=2, slot_owner=1)
    elif damage == "fake_outside_slot":      # slot window == whole usable gap -> must be did_not_fit, not outside_slot
        gaps = [{"start_sample": 0, "end_sample": 21}]
        rec.update(gap_end=21, inserted=False, skip_reason="outside_slot", slot_index=0, slot_owner=1)
        after = before.copy()
    else:                                     # gap too short for any message
        gaps = [{"start_sample": 0, "end_sample": 2}]
        rec.update(gap_end=2, inserted=False, skip_reason="outside_slot", slot_index=0, slot_owner=1)
        after = before.copy()
    with pytest.raises(AssertionError):
        check_insertions(before, after, gaps, [rec], np.zeros(100, bool), 1, fs, slot_ms=slot_ms)


@pytest.mark.parametrize("value", [False, True])
def test_statistics_entirely_idle_or_busy(value):
    mask = np.full(10,value,bool)
    st = channel_statistics(mask,mask,10)
    assert st["channel_usage_fraction"] == int(value)
    assert st["overlap_fraction"] == int(value)
    assert st["gap_lengths_samples"] == ([] if value else [10])
    assert st["channel_burst_lengths_samples"] == ([10] if value else [])


def test_statistics_random_masks_against_sample_by_sample_oracle():
    rng = np.random.default_rng(12)
    a,b = rng.random(1000)<.3,rng.random(1000)<.4
    st = channel_statistics(a,b,200)
    occupied = [bool(x or y) for x,y in zip(a,b)]
    lengths = {True:[],False:[]}
    current, length = occupied[0], 0
    for state in occupied:
        if state != current:
            lengths[current].append(length)
            current,length = state,0
        length += 1
    lengths[current].append(length)
    assert st["channel_burst_lengths_samples"] == lengths[True]
    assert st["gap_lengths_samples"] == lengths[False]
    assert sum(lengths[True])+sum(lengths[False]) == 1000
    assert st["channel_usage_fraction"] == sum(occupied)/1000
    assert st["overlap_fraction"] == sum(bool(x and y) for x,y in zip(a,b))/1000


def test_optimized_python_cannot_report_false_success():
    import subprocess
    import sys
    result = subprocess.run([sys.executable,"-O","-c","import swarmrf.clean_checks"],
                            capture_output=True,text=True)
    assert result.returncode != 0 and "without -O" in result.stderr


@pytest.mark.parametrize("start,end,present,partial", [
    (51,151,False,True), (50,150,True,False), (49,149,True,False),
    (100,120,False,False), (0,20,True,False), (80,100,True,False)])
def test_label_boundary_49_50_51_and_touching_edges(tmp_path, start, end, present, partial):
    packets = [{"inserted": True, "pkt_start": start, "pkt_end": end,
                "msg_type": "ACK", "src_id": 1, "dst_id": 2}]
    mask = np.zeros(200, bool)
    rows = cut_and_label_pair(np.zeros(200, np.complex64), packets,
        mask, mask, 1000, ["A", "B"], .1, str(tmp_path), "pair", Config())
    assert rows[0]["interdrone_present"] == present
    assert rows[0]["interdrone_partial"] == partial
    check_labels(rows, packets, ["A", "B"])
    if start == 50:
        assert [r["num_packets"] for r in rows] == [1, 1]
    rows[0]["num_packets"] += 1
    with pytest.raises(AssertionError, match="num_packets"):
        check_labels(rows, packets, ["A", "B"])


def test_full_and_partial_packet_in_same_window(tmp_path):
    packets = [{"inserted": True, "pkt_start": a, "pkt_end": b,
                "msg_type": t, "src_id": s, "dst_id": 3-s}
               for a,b,t,s in [(10,30,"ACK",2), (90,130,"BEACON",1)]]
    mask = np.zeros(200, bool)
    rows = cut_and_label_pair(np.zeros(200,np.complex64), packets, mask, mask,
        1000,["A","B"],.1,str(tmp_path),"pair",Config())
    assert rows[0]["num_packets"] == 1 and not rows[0]["interdrone_partial"]
    assert rows[0]["interdrone_links"] == "B->A"
    check_labels(rows, packets, ["A","B"])


def test_statistics_known_overlap_and_boundary_runs():
    a = np.array([1,1,0,0,1,1,0,0,0,0],bool)
    b = np.array([0,1,1,0,0,1,1,0,0,1],bool)
    st = channel_statistics(a,b,10)
    assert st["a_burst_lengths_samples"] == [2,2]
    assert st["b_burst_lengths_samples"] == [2,2,1]
    assert st["channel_burst_lengths_samples"] == [3,3,1]
    assert st["gap_lengths_samples"] == [1,2]
    assert st["channel_usage_fraction"] == .7
    assert st["overlap_fraction"] == .2 and st["idle_fraction"] == .3
    assert st["a_usage_fraction"] == .4 and st["b_usage_fraction"] == .5
    assert st["duration_s"] == 1
    assert runs(np.zeros(3,bool)) == []
    assert runs(np.ones(3,bool)) == [(0,3)]


def test_overlay_gap_boundaries_and_post_overlay_activity():
    cfg = Config(fs_hz=10000, slot_ms=2, min_gap_ms=.5)
    a = np.zeros(120,bool); b = a.copy()
    a[0:4] = True; b[65:68] = True
    meta = {"fs_hz":10000,"fc_hz":1,"drone":"A"}
    _, slots, gaps, _ = tdma_overlay(np.ones(120,np.complex64),a,meta,
        np.ones(120,np.complex64),b,{**meta,"drone":"B"},cfg)
    assert [(g["start_sample"],g["end_sample"]) for g in gaps] == [(20,60),(80,120)]
    assert all(g["duration_s"] == .004 for g in gaps)
    active = np.zeros(120,bool)
    for slot in slots:
        s,e = slot["start_sample"],slot["end_sample"]
        active[s:e] = (a if slot["owner"] == "D1" else b)[s:e]
    assert all(not active[g["start_sample"]:g["end_sample"]].any() for g in gaps)


@pytest.mark.parametrize("damage", ["outside", "power", "burst", "position", "reason"])
def test_checker_rejects_corrupted_results(damage):
    before = np.zeros(100,np.complex64); after = before.copy(); after[20:30]=1
    gaps = [{"start_sample":10,"end_sample":90}]
    log = [{"gap_id":0,"gap_start":10,"gap_end":90,"inserted":True,
            "skip_reason":"","pkt_start":20,"pkt_end":30,"msg_power":1}]
    activity = np.zeros(100,bool)
    if damage == "outside": after[0]=1
    elif damage == "power": after[20:30]=2
    elif damage == "burst": activity[25]=True
    elif damage == "position": log[0]["pkt_start"]=0
    else: log[0].update(inserted=False,skip_reason="unknown")
    with pytest.raises(AssertionError):
        check_insertions(before,after,gaps,log,activity,1,1000)

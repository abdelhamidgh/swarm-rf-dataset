"""Member 4: independent invariants and boundary/negative cases."""
import numpy as np
import pytest
from swarmrf.config import Config
from swarmrf.synthesis import synthesize_and_insert
from swarmrf.overlay import tdma_overlay
from swarmrf.assembly import cut_and_label_pair
from swarmrf.clean_checks import runs, channel_statistics, check_insertions, check_labels


@pytest.mark.parametrize("power", [0.05, 1.0, 2.0])
@pytest.mark.parametrize("seed", [0, 7, 31])
def test_clean_packets_respect_gaps_power_and_unchanged_samples(power, seed):
    cfg = Config(fs_hz=2_000_000, msg_power=power, insert_prob=1)
    rng = np.random.default_rng(900)
    before = (0.03*(rng.normal(size=120000)+1j*rng.normal(size=120000))).astype(np.complex64)
    original = before.copy()
    activity = np.ones(len(before), bool)
    gaps = [{"start_sample": s, "end_sample": s+25000} for s in (5000, 40000, 80000)]
    for g in gaps:
        activity[g["start_sample"]:g["end_sample"]] = False
    after, log = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(seed), cfg.fs_hz)
    assert check_insertions(before, after, gaps, log, activity, power, cfg.fs_hz) == 3
    assert np.array_equal(before, original), "input mutated"
    again, log2 = synthesize_and_insert(before, gaps, cfg, np.random.default_rng(seed), cfg.fs_hz)
    assert np.array_equal(after, again) and log == log2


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


@pytest.mark.parametrize("spare,inserted", [(0, True), (-1, False), (1, True)])
def test_exact_fit_and_one_sample_boundary(monkeypatch, spare, inserted):
    # Fixed unit-power test packet makes the geometric boundary unambiguous.
    monkeypatch.setattr("swarmrf.synthesis.generate_packet",
                        lambda *args: (np.ones(20, np.complex64), "ACK"))
    cfg = Config(fs_hz=10000, insert_prob=1)
    before = np.zeros(100, np.complex64)
    gaps = [{"start_sample":10,"end_sample":32+spare}]
    after, log = synthesize_and_insert(before,gaps,cfg,np.random.default_rng(1),10000)
    assert log[0]["inserted"] == inserted
    assert check_insertions(before,after,gaps,log,np.zeros(100,bool),1,10000) == int(inserted)
    if not inserted:
        assert log[0]["skip_reason"] == "did_not_fit"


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
        [{"start_sample": 0, "end_sample": 200, "owner": "D1"}],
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
    rows = cut_and_label_pair(np.zeros(200,np.complex64), packets,
        [{"start_sample": 0,"end_sample": 200,"owner": "D1"}], mask,mask,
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

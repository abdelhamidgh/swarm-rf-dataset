"""Traffic simulation tests (Stage B: who sends what, to whom, and when)."""
import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.protocol.messages import MsgType, AckFields, BROADCAST_ID, GCS_ID
from swarmrf.traffic import simulate_traffic, usable_intervals, packet_samples

FS = 60_000_000


# --- Stage B: the traffic simulation ---------------------------------------------
def _scene(seconds=2.0):
    """A clean stream (exact zeros) with silent gaps between 2 ms 'bursts'."""
    n = int(seconds * FS)
    iq = np.zeros(n, np.complex64)
    gaps, s = [], 0
    while s < n:
        burst = int(0.002 * FS)
        iq[s:s + burst] = 1.0
        g0, g1 = s + burst, min(s + burst + int(0.006 * FS), n)
        if g1 - g0 >= int(0.0005 * FS):
            gaps.append({"start_sample": g0, "end_sample": g1, "duration_s": (g1 - g0) / FS})
        s = g1
    return iq, gaps


def _run(**kw):
    cfg = Config(traffic_mode="simulated", fs_hz=FS, **kw)
    iq, gaps = _scene()
    out, log = simulate_traffic(iq, gaps, cfg, np.random.default_rng(5), FS)
    return cfg, iq, gaps, out, [r for r in log if r["inserted"]], log


@pytest.mark.parametrize("mac", ["tdma", "csma"])
def test_messages_only_in_gaps_never_overlap_and_nothing_else_changes(mac):
    cfg, iq, gaps, out, sent, _ = _run(mac=mac, task_assign_per_min=300, collision_warning_per_min=120)
    assert len(sent) > 20
    iv = usable_intervals(gaps, FS)
    touched = np.zeros(len(iq), bool)
    last_end = 0
    for r in sorted(sent, key=lambda r: r["pkt_start"]):
        s, e = r["pkt_start"], r["pkt_end"]
        assert any(a <= s and e <= b for a, b in iv)                  # inside a usable gap
        assert s >= last_end                                          # never two on air
        assert e - s == packet_samples(MsgType[r["msg_type"]], cfg)
        added = out[s:e] - iq[s:e]
        assert abs(np.mean(np.abs(added) ** 2) - cfg.msg_power) < 1e-3   # fixed power
        touched[s:e], last_end = True, e
    assert np.array_equal(out[~touched], iq[~touched])               # clean: nothing else added


def test_tdma_each_node_sends_only_in_its_own_slot_including_the_gcs():
    cfg, *_, sent, _ = _run(mac="tdma", task_assign_per_min=300)
    slot = int(cfg.slot_ms * 1e-3 * FS)
    nodes = [1, 2, GCS_ID]
    for r in sent:
        k = r["pkt_start"] // slot
        assert (r["pkt_end"] - 1) // slot == k                         # never crosses a slot
        assert r["src_id"] == nodes[k % 3] == r["slot_owner"]
    assert {r["src_id"] for r in sent} == {1, 2, GCS_ID}


def test_beacons_about_once_per_second_per_node():
    _, *_, sent, _ = _run(mac="tdma")
    for node in (1, 2, GCS_ID):
        n = sum(r["msg_type"] == "BEACON" and r["src_id"] == node for r in sent)
        assert 1 <= n <= 3                                            # 2 s at ~1 Hz (+-25% jitter)


@pytest.mark.parametrize("mac", ["tdma", "csma"])
def test_every_command_gets_its_acks_when_nothing_is_lost(mac):
    _, *_, sent, _ = _run(mac=mac, task_assign_per_min=300, collision_warning_per_min=120)
    by_id = {r["msg_id"]: r for r in sent if r["msg_type"] != "ACK"}
    acks = [r for r in sent if r["msg_type"] == "ACK"]
    end = 2.0 * FS                                                    # the scene is 2 s long
    for r in by_id.values():
        # a command in the last 50 ms may have its ACK cut off by the end of the
        # recording (ACK delay 1-5 ms + waiting for a slot), which is not a loss
        if r["msg_type"] in ("TASK_ASSIGN", "COLLISION_WARNING") and r["pkt_end"] < end - 0.05 * FS:
            expected = {1, 2, GCS_ID} - {r["src_id"]} if r["dst_id"] == BROADCAST_ID else {r["dst_id"]}
            got = {a["src_id"] for a in acks if a["ref_msg_id"] == r["msg_id"]}
            assert got == expected
    for a in acks:                                                    # each ACK answers a real message
        orig = by_id[a["ref_msg_id"]]
        assert a["dst_id"] == orig["src_id"] and a["ref_seq_no"] == orig["seq_no"]
        assert a["pkt_start"] > orig["pkt_end"]                       # a reply comes after the command
    assert not any(r["retry"] for r in sent)                          # nothing lost -> no resends


def test_lost_packets_cause_resends_with_the_same_seq_no():
    _, *_, sent, _ = _run(mac="tdma", task_assign_per_min=600, loss_prob=0.5, max_retries=3)
    resends = [r for r in sent if r["retry"] > 0]
    assert resends
    for r in resends:
        first = next(o for o in sent if o["msg_id"] == r["msg_id"] and o["retry"] == 0)
        assert r["seq_no"] == first["seq_no"] and r["pkt_start"] > first["pkt_end"]
        assert r["retry"] <= 3


def test_same_seed_same_traffic():
    a = _run(mac="csma", task_assign_per_min=300)[4]
    b = _run(mac="csma", task_assign_per_min=300)[4]
    assert [(r["pkt_start"], r["msg_type"], r["src_id"]) for r in a] == \
           [(r["pkt_start"], r["msg_type"], r["src_id"]) for r in b]


def test_timer_jitter_follows_rfc5148_shorten_only():
    """RFC 5148: each interval = MESSAGE_INTERVAL minus 0..1/4 of it, never more.
    MESSAGE_INTERVAL = period / (1 - 0.25/2) = 0.2286 s for 5 Hz."""
    interval = 0.2 / (1 - 0.25 / 2)
    _, *_, sent, _ = _run(mac="tdma", beacon_hz=0, task_assign_per_min=0, collision_warning_per_min=0)
    for node in (1, 2):
        t = sorted(r["ready_sample"] for r in sent
                   if r["src_id"] == node and r["msg_type"] == "POSITION_REPORT")
        gaps = np.diff(t) / FS
        assert len(gaps) >= 5
        assert (gaps >= interval * 0.75 - 1e-6).all() and (gaps <= interval + 1e-6).all()


@pytest.mark.parametrize("rate_hz", [1.0, 5.0])
def test_jitter_keeps_the_average_rate_at_the_sourced_rate(rate_hz):
    """Shorten-only jitter on the nominal period would give 1.14 Hz instead of 1 Hz;
    the average over a long run must be the sourced rate (within 1%)."""
    from swarmrf.traffic import periodic_times
    t = periodic_times(rate_hz, 2000.0, 0.25, np.random.default_rng(3))
    gaps = np.diff(t)
    assert abs(1.0 / gaps.mean() - rate_hz) / rate_hz < 0.01
    interval = 1.0 / rate_hz / (1 - 0.25 / 2)
    assert gaps.min() >= interval * 0.75 - 1e-9 and gaps.max() <= interval + 1e-9
    assert periodic_times(0.0, 10.0, 0.25, np.random.default_rng(3)) == []


def test_simple_scenario_config_has_only_beacons_and_positions():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config.from_yaml(os.path.join(root, "configs", "simple_beacon_position.yaml"))
    cfg.fs_hz = FS
    iq, gaps = _scene()
    _, log = simulate_traffic(iq, gaps, cfg, np.random.default_rng(1), FS)
    sent = [r for r in log if r["inserted"]]
    assert {r["msg_type"] for r in sent} == {"BEACON", "POSITION_REPORT"}
    assert {r["src_id"] for r in sent} == {1, 2}                      # drones only, no GCS
    assert all(r["dst_id"] == BROADCAST_ID for r in sent)


def test_collision_warning_goes_to_one_drone_only_no_ack_storm():
    """Review fix 1: TCAS-style, the warning goes to the drone at risk, not to all."""
    _, *_, sent, _ = _run(mac="tdma", collision_warning_per_min=600, loss_prob=0.5)
    warnings = [r for r in sent if r["msg_type"] == "COLLISION_WARNING"]
    assert warnings
    for w in warnings:
        assert w["dst_id"] in (1, 2) and w["dst_id"] != w["src_id"]        # one drone, not ALL
        acks = [a for a in sent if a["msg_type"] == "ACK" and a.get("ref_msg_id") == w["msg_id"]]
        assert {a["src_id"] for a in acks} <= {w["dst_id"]}               # only that drone answers


def test_on_air_ack_payload_names_the_answered_message():
    """Review fix 5: the ACK itself (not only the log) says what it answers."""
    _, *_, sent, _ = _run(mac="csma", task_assign_per_min=300)
    by_id = {r["msg_id"]: r for r in sent if r["msg_type"] != "ACK"}
    acks = [r for r in sent if r["msg_type"] == "ACK"]
    assert acks
    for a in acks:
        f = AckFields.unpack(bytes.fromhex(a["payload_hex"]))
        orig = by_id[a["ref_msg_id"]]
        assert f.ref_msg_type.value == orig["msg_type"] and f.ref_seq_no == orig["seq_no"]
        assert f.time_boot_ms == int(a["pkt_start"] / FS * 1000)

"""gap_start (Member 1, W2b fix): where a message blocked by a recorded burst starts in the next gap.

"first" (default) keeps the old behaviour; "random" starts it anywhere in that gap where it fits, within its wait
limit, so messages do not line up with the ends of the recording's bursts (whole-dataset check W2b)."""
import numpy as np
import pytest

from swarmrf.config import Config
from swarmrf.traffic import _Channel, simulate_traffic, usable_intervals

FS = 60_000_000
IV = [(100, 200), (1000, 2000), (5000, 9000)]       # usable intervals (samples)


def _chan(gap_start, seed=0, mac="tdma"):
    cfg = Config(traffic_mode="simulated", mac=mac, gap_start=gap_start, slot_ms=1000.0)   # one long slot
    return _Channel(IV, [1], cfg, FS, np.random.default_rng(seed))


def test_default_is_first_and_bad_values_are_refused():
    assert Config().gap_start == "first"
    with pytest.raises(ValueError):
        Config(gap_start="middle")


def test_first_starts_at_the_next_gap_start():
    assert _chan("first").earliest(1, 50, 300, 10 ** 6) == 1000


def test_random_starts_anywhere_in_the_next_gap_where_it_fits():
    starts = np.array([_chan("random", seed=k).earliest(1, 50, 300, 10 ** 6) for k in range(400)])
    assert starts.min() >= 1000 and starts.max() <= 2000 - 50          # inside the gap, the packet fits
    assert starts.max() - starts.min() > 800                            # spread over the gap, not at its start
    assert abs(starts.mean() - (1000 + 950 / 2)) < 60                   # uniform: about the middle


def test_random_keeps_the_wait_limit():
    starts = [_chan("random", seed=k).earliest(1, 50, 300, 1100) for k in range(200)]
    assert all(1000 <= s <= 1100 for s in starts)


def test_random_moves_to_the_gap_after_if_the_packet_does_not_fit():
    starts = [_chan("random", seed=k).earliest(1, 1500, 300, 10 ** 6) for k in range(100)]
    assert all(5000 <= s <= 9000 - 1500 for s in starts)


def test_a_message_that_can_start_now_is_never_moved():
    for mode in ("first", "random"):
        c = _chan(mode)
        assert c.earliest(1, 50, 1200, 10 ** 6) == 1200
        assert c.can_start(1, 50, 1200)
        assert not c.can_start(1, 50, 300)                              # inside a burst: no


def _scene(seconds=1.0):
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


def _sent(gap_start, mac="tdma"):
    cfg = Config(traffic_mode="simulated", fs_hz=FS, mac=mac, gap_start=gap_start, task_assign_per_min=300,
                 collision_warning_per_min=120)
    iq, gaps = _scene()
    out, log = simulate_traffic(iq, gaps, cfg, np.random.default_rng(5), FS)
    return cfg, iq, gaps, out, [r for r in log if r["inserted"]]


@pytest.mark.parametrize("mac", ["tdma", "csma"])
def test_random_traffic_stays_in_gaps_never_overlaps_and_keeps_the_wait_limit(mac):
    cfg, iq, gaps, out, sent = _sent("random", mac)
    assert len(sent) > 20
    iv = usable_intervals(gaps, FS)
    max_wait = int(cfg.max_queue_delay_ms * 1e-3 * FS)
    last_end = 0
    for r in sorted(sent, key=lambda r: r["pkt_start"]):
        assert any(a <= r["pkt_start"] and r["pkt_end"] <= b for a, b in iv)
        assert r["pkt_start"] >= last_end
        assert r["pkt_start"] - r["ready_sample"] <= max_wait
        last_end = r["pkt_end"]


def test_random_no_longer_starts_messages_right_after_bursts():
    """Known truth on a scene of 2 ms bursts and 6 ms gaps: the share of messages starting within 0.05 ms of a
    gap's usable start drops from 'first' to 'random'."""
    def share_at_gap_start(gap_start):
        _, _, gaps, _, sent = _sent(gap_start)
        starts = np.array([a for a, _ in usable_intervals(gaps, FS)])
        near = [np.min(np.abs(starts - r["pkt_start"])) <= int(0.05e-3 * FS) for r in sent]
        return float(np.mean(near))
    first, random = share_at_gap_start("first"), share_at_gap_start("random")
    assert first > 0.2 and random < first / 2


def test_the_default_is_first():
    """The default config builds the same traffic as gap_start 'first' (it draws no extra random numbers)."""
    a = _sent("first")
    cfg = Config(traffic_mode="simulated", fs_hz=FS, task_assign_per_min=300, collision_warning_per_min=120)
    iq, gaps = _scene()
    out, log = simulate_traffic(iq, gaps, cfg, np.random.default_rng(5), FS)
    assert np.array_equal(a[3], out)
    assert [r["pkt_start"] for r in a[4]] == [r["pkt_start"] for r in log if r["inserted"]]

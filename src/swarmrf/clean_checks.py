"""Independent clean-stage checks. No signal generation or mutation here.

Intervals are half-open [start, end). Activity is the post-overlay controller
activity mask, not the original un-gated recordings. Natural receiver noise
is permitted; this checks that insertion adds only the logged packets.
"""
import numpy as np

if not __debug__:
    raise RuntimeError("Validation requires assertions; run Python without -O or -OO")


def runs(mask):
    """Return exact half-open True runs, including runs touching either edge."""
    mask = np.asarray(mask, dtype=bool)
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(np.int8)))
    return [(int(s), int(e)) for s, e in edges.reshape(-1, 2)]


def channel_statistics(mask_a, mask_b, fs):
    a, b = np.asarray(mask_a, bool), np.asarray(mask_b, bool)
    if a.ndim != 1 or a.shape != b.shape or not len(a) or fs <= 0:
        raise ValueError("matching nonempty one-dimensional masks and positive fs required")
    occupied = a | b
    return {
        "n_samples": len(a), "duration_s": len(a) / fs,
        "a_burst_lengths_samples": [e-s for s, e in runs(a)],
        "b_burst_lengths_samples": [e-s for s, e in runs(b)],
        "channel_burst_lengths_samples": [e-s for s, e in runs(occupied)],
        "gap_lengths_samples": [e-s for s, e in runs(~occupied)],
        "a_usage_fraction": float(a.mean()), "b_usage_fraction": float(b.mean()),
        "channel_usage_fraction": float(occupied.mean()),
        "overlap_fraction": float((a & b).mean()),
        "idle_fraction": float((~occupied).mean()),
    }


SKIP_REASONS = {"not_selected", "gap_too_short", "did_not_fit", "outside_slot"}


def check_insertions(before, after, gaps, log, activity, msg_power, fs, slot_ms=None):
    """Raise AssertionError on invalid placement, power, log or skip reason.

    Pass slot_ms (cfg.slot_ms) to also verify the message-TDMA rules: slot k
    belongs to drone 1 when k is even and drone 2 when odd, a packet must lie
    inside ONE slot, and every "outside_slot" skip must be geometrically real.
    Without slot_ms the slot rules are not checked (older callers keep working).
    """
    assert before.shape == after.shape == activity.shape, "shape mismatch"
    assert np.isfinite(before).all() and np.isfinite(after).all(), "nonfinite IQ"
    assert len(gaps) == len(log), "one log entry required per gap"
    assert msg_power > 0 and fs > 0
    covered = np.zeros(len(before), bool)
    margin = int(0.0001 * fs)
    slot_len = int(slot_ms * 1e-3 * fs) if slot_ms is not None else None
    assert slot_len is None or slot_len > 0, "slot_ms too small"
    previous_end = 0
    count = 0
    for i, (gap, record) in enumerate(zip(gaps, log)):
        s, e = int(gap["start_sample"]), int(gap["end_sample"])
        assert 0 <= s < e <= len(before) and s >= previous_end, "invalid/overlapping gaps"
        previous_end = e
        assert not activity[s:e].any(), "gap contains drone activity"
        assert (record["gap_id"], record["gap_start"], record["gap_end"]) == (i, s, e)
        if not record["inserted"]:
            reason = record.get("skip_reason")
            assert reason in SKIP_REASONS, "invalid skip_reason"
            if reason == "gap_too_short":
                assert e-s <= 2*margin, "incorrect gap_too_short"
            if reason in ("did_not_fit", "outside_slot"):
                assert e-s > 2*margin, f"incorrect {reason}"
            if reason == "outside_slot" and slot_len is not None:
                k = record["slot_index"]
                a, b = s+margin, e-margin
                lo, hi = max(a, k*slot_len), min(b, (k+1)*slot_len)
                assert lo < hi, "outside_slot: slot does not intersect the usable gap"
                assert hi-lo < b-a, "outside_slot claimed, but the slot spans the whole usable gap"
                assert record["slot_owner"] == (1 if k % 2 == 0 else 2), "outside_slot: wrong slot owner"
            continue
        assert record.get("skip_reason") == ""
        p, q = record["pkt_start"], record["pkt_end"]
        assert s+margin <= p < q <= e-margin, "packet outside usable gap"
        assert not covered[p:q].any(), "overlapping packets"
        assert not activity[p:q].any(), "packet overlaps drone burst"
        if slot_len is not None:
            k = p // slot_len
            assert (q-1) // slot_len == k, "packet crosses a slot boundary"
            owner = 1 if k % 2 == 0 else 2
            assert record["slot_index"] == k, "logged slot_index wrong"
            assert record["slot_owner"] == owner == record["src_id"], "packet sent in the wrong drone's slot"
            assert record["dst_id"] == 3 - owner, "dst_id must be the other drone"
        covered[p:q] = True
        assert record["msg_power"] == msg_power, "logged power mismatch"
        added = after[p:q].astype(np.complex128) - before[p:q]
        power = float(np.mean(np.abs(added)**2))
        assert np.isclose(power, msg_power, rtol=1e-4, atol=1e-8), "measured power mismatch"
        count += 1
    assert np.array_equal(before[~covered], after[~covered]), "samples outside packets changed"
    return count


def check_labels(rows, log, drones, threshold=0.5):
    """Recompute message labels solely from logged intervals, not label code.

    Partial means ONLY subthreshold packet pieces, with no counted packet.
    Exactly 50% counts in each adjacent window when threshold is 0.5.
    """
    packets = [r for r in log if r["inserted"]]
    for row in rows:
        start, end = row["start_sample"], row["end_sample"]
        fractions, counted = [], []
        for p in packets:
            assert p["pkt_end"] > p["pkt_start"]
            overlap = max(0, min(end, p["pkt_end"]) - max(start, p["pkt_start"]))
            if overlap:
                f = overlap / (p["pkt_end"] - p["pkt_start"])
                fractions.append(f)
                if f >= threshold:
                    counted.append(p)
        expected = {
            "interdrone_present": bool(counted), "num_packets": len(counted),
            "interdrone_partial": bool(fractions) and not bool(counted),
            "interdrone_msg_types": ";".join(p.get("msg_type", "UNKNOWN") for p in counted) or "none",
            "interdrone_links": ";".join(
                f"{drones[p['src_id']-1]}->{drones[p['dst_id']-1]}"
                for p in counted if "src_id" in p) or "none",
        }
        for key, value in expected.items():
            assert row[key] == value, f"{row.get('id')}: incorrect {key}"
        assert np.isclose(row["interdrone_overlap_frac"], max(fractions, default=0)), "overlap fraction mismatch"

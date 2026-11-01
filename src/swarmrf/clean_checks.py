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


def check_insertions(before, after, gaps, log, activity, msg_power, fs):
    """Raise AssertionError on invalid placement, power, log or skip reason."""
    assert before.shape == after.shape == activity.shape, "shape mismatch"
    assert np.isfinite(before).all() and np.isfinite(after).all(), "nonfinite IQ"
    assert len(gaps) == len(log), "one log entry required per gap"
    assert msg_power > 0 and fs > 0
    covered = np.zeros(len(before), bool)
    margin = int(0.0001 * fs)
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
            assert reason in {"not_selected", "gap_too_short", "did_not_fit"}, "invalid skip_reason"
            if reason == "gap_too_short":
                assert e-s <= 2*margin, "incorrect gap_too_short"
            if reason == "did_not_fit":
                assert e-s > 2*margin, "incorrect did_not_fit"
            continue
        assert record.get("skip_reason") == ""
        p, q = record["pkt_start"], record["pkt_end"]
        assert s+margin <= p < q <= e-margin, "packet outside usable gap"
        assert not covered[p:q].any(), "overlapping packets"
        assert not activity[p:q].any(), "packet overlaps drone burst"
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

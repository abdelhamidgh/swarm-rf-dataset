"""Stage 2 — TDMA overlay + gap identification  (originally Member B / task-2).

Force two conditioned streams to take strict, non-overlapping turns on one
channel, sum them into a single stream, and find the silent gaps left behind.
(Previously this logic only existed inside task2.md; it is real code now.)
"""
import numpy as np


def raised_cosine_taper(n, edge=50):
    """Short taper at slot edges so hard on/off cuts don't cause spectral clicks."""
    edge = min(edge, n // 2)
    w = np.ones(n, dtype=np.float32)
    if edge > 0:
        ramp = 0.5 * (1 - np.cos(np.linspace(0, np.pi, edge)))
        w[:edge] = ramp
        w[-edge:] = ramp[::-1]
    return w


def tdma_overlay(iq1, mask1, meta1, iq2, mask2, meta2, cfg):
    """Combine two conditioned streams -> (combined_iq, slot_map, gap_list, meta).

    Odd slots belong to drone A, even slots to drone B. Gaps are intervals where
    the slot's rightful owner was not actually transmitting (per the real mask).
    """
    assert meta1["fs_hz"] == meta2["fs_hz"], "sample rates differ"
    assert meta1["fc_hz"] == meta2["fc_hz"], "center frequencies differ"
    fs = meta1["fs_hz"]

    N = min(len(iq1), len(iq2))
    iq1, mask1, iq2, mask2 = iq1[:N], mask1[:N], iq2[:N], mask2[:N]

    slot_len = int(cfg.slot_ms * 1e-3 * fs)
    slot_map, pos, turn = [], 0, 0
    while pos < N:
        end = min(pos + slot_len, N)
        slot_map.append({"start_sample": pos, "end_sample": end,
                         "owner": "D1" if turn == 0 else "D2"})
        pos, turn = end, 1 - turn

    a = np.zeros(N, dtype=np.complex64)
    b = np.zeros(N, dtype=np.complex64)
    for slot in slot_map:
        s, e = slot["start_sample"], slot["end_sample"]
        w = raised_cosine_taper(e - s)
        if slot["owner"] == "D1":
            a[s:e] = iq1[s:e] * w
        else:
            b[s:e] = iq2[s:e] * w
    combined = a + b

    gap_list, in_gap, gstart = [], False, 0
    min_gap = int(cfg.min_gap_ms * 1e-3 * fs)
    for slot in slot_map:
        s, e = slot["start_sample"], slot["end_sample"]
        real_mask = mask1 if slot["owner"] == "D1" else mask2
        silent = not real_mask[s:e].any()
        if silent and not in_gap:
            in_gap, gstart = True, s
        elif not silent and in_gap:
            in_gap = False
            if s - gstart >= min_gap:
                gap_list.append({"start_sample": gstart, "end_sample": s,
                                 "duration_s": (s - gstart) / fs})
    if in_gap and N - gstart >= min_gap:
        gap_list.append({"start_sample": gstart, "end_sample": N,
                         "duration_s": (N - gstart) / fs})

    meta = {"fs_hz": fs, "fc_hz": meta1["fc_hz"], "tdma_slot_s": slot_len / fs,
            "drones": [meta1["drone"], meta2["drone"]]}
    return combined, slot_map, gap_list, meta


# ---------------------------------------------------------------------------
# Overlap mode (Week plan: "drones can overlap in time, like real drones")
# ---------------------------------------------------------------------------
def find_joint_gaps(mask1, mask2, fs, min_gap_ms):
    """Gaps for the overlap model: stretches where NEITHER drone is transmitting.

    A gap is a run of samples where mask1 and mask2 are both False, at least
    `min_gap_ms` long. Returns a sorted list of dicts with start_sample,
    end_sample (end exclusive) and duration_s.
    """
    n = min(len(mask1), len(mask2))
    quiet = ~(np.asarray(mask1[:n], dtype=bool) | np.asarray(mask2[:n], dtype=bool))
    # pad with False so every run of True has a clear start and end
    edges = np.diff(np.concatenate(([False], quiet, [False])).astype(np.int8))
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    min_len = int(min_gap_ms * 1e-3 * fs)
    return [{"start_sample": int(s), "end_sample": int(e), "duration_s": (e - s) / fs}
            for s, e in zip(starts, ends) if e - s >= min_len]


def overlap_overlay(iq1, mask1, meta1, iq2, mask2, meta2, cfg):
    """Combine two conditioned streams WITHOUT forcing turns -> (combined_iq, gap_list, meta).

    Each drone keeps only the samples where its own activity mask is on, so the
    quiet stretches are exactly zero (no added or recorded noise: Level 0).
    The two drones are simply added, so where both transmit at once their bursts
    overlap, as real drones can.

    meta["overlap_fraction"] is the share of the recording where both drones
    are on at the same time.
    """
    assert meta1["fs_hz"] == meta2["fs_hz"], "sample rates differ"
    assert meta1["fc_hz"] == meta2["fc_hz"], "center frequencies differ"
    fs = meta1["fs_hz"]

    n = min(len(iq1), len(iq2))
    m1 = np.asarray(mask1[:n], dtype=bool)
    m2 = np.asarray(mask2[:n], dtype=bool)

    combined = (np.where(m1, iq1[:n], 0) + np.where(m2, iq2[:n], 0)).astype(np.complex64)
    gap_list = find_joint_gaps(m1, m2, fs, cfg.min_gap_ms)

    meta = {"fs_hz": fs, "fc_hz": meta1["fc_hz"],
            "drones": [meta1["drone"], meta2["drone"]],
            "overlap_fraction": float((m1 & m2).mean()),
            "mode": "overlap"}
    return combined, gap_list, meta

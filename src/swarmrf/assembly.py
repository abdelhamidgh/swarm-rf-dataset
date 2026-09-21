"""Stage 5 — Batch assembly  (Member 3).

Loop over every drone pair in the catalog, run overlay + synthesis on each,
cut into fixed-length labeled examples, merge into one dataset with source
tracking, and split WHOLE pairs into train/val/test (never randomly).
"""
import itertools
import os
import numpy as np
import pandas as pd

from .io import load_conditioned, read_catalog
from .overlay import tdma_overlay
from .synthesis import synthesize_and_insert


def build_activity_tracks(N, slot_map, gap_list):
    """Per-drone active mask rebuilt from slot_map + gap_list (the contract data)."""
    owner = np.full(N, "", dtype=object)
    for s in slot_map:
        owner[int(s["start_sample"]):int(s["end_sample"])] = s["owner"]
    silent = np.zeros(N, dtype=bool)
    for g in gap_list:
        silent[int(g["start_sample"]):int(g["end_sample"])] = True
    return {d: (owner == d) & (~silent) for d in ("D1", "D2")}


def cut_and_label_pair(iq, insertions, slot_map, gap_list, fs, drones,
                       example_len_s, iq_dir, pair_id):
    """Slice one pair's injected stream into labeled examples in the shared dir."""
    N = len(iq)
    ex_len = int(example_len_s * fs)
    active = build_activity_tracks(N, slot_map, gap_list)
    packets = [r for r in insertions if r["inserted"]]

    rows, idx = [], 0
    for start in range(0, N - ex_len + 1, ex_len):
        end = start + ex_len
        idx += 1
        ex_id = f"{pair_id}_ex{idx:05d}"

        names = [drones[0] if d == "D1" else drones[1]
                 for d in ("D1", "D2") if active[d][start:end].any()]

        present, snr = False, np.nan
        for p in packets:
            if min(end, p["pkt_end"]) > max(start, p["pkt_start"]):
                present, snr = True, p["snr_db"]
                break

        np.save(os.path.join(iq_dir, ex_id + ".npy"), iq[start:end].astype(np.complex64))
        rows.append({"id": ex_id, "source_pair": pair_id,
                     "drone_a": drones[0], "drone_b": drones[1],
                     "start_sample": start, "end_sample": end,
                     "duration_s": example_len_s,
                     "drones_active": ";".join(names) if names else "none",
                     "num_drones_active": len(names),
                     "interdrone_present": present, "interdrone_snr_db": snr})
    return rows


def assign_splits(pair_ids, rng, fracs=(0.6, 0.2, 0.2)):
    """Assign WHOLE pairs to train/val/test so no pair is split across sets."""
    pairs = sorted(pair_ids)
    rng.shuffle(pairs)
    n = len(pairs)
    if n < 3:
        return {p: "train" for p in pairs}
    n_tr = min(max(1, round(fracs[0] * n)), n - 2)
    n_va = max(1, round(fracs[1] * n))
    out = {}
    for i, p in enumerate(pairs):
        out[p] = "train" if i < n_tr else ("val" if i < n_tr + n_va else "test")
    return out


def run_batch(catalog_path, cfg, iq_dir, max_pairs=0):
    """Full Stage 5. Writes example .npy files into iq_dir.
    Returns (labels_df, insertions_df, fs)."""
    os.makedirs(iq_dir, exist_ok=True)
    catalog = read_catalog(catalog_path)
    combos = list(itertools.combinations(range(len(catalog)), 2))
    if max_pairs > 0:
        combos = combos[:max_pairs]

    all_rows, all_ins, fs = [], [], None

    for i, j in combos:
        ra, rb = catalog.iloc[i], catalog.iloc[j]
        pair_id = f"{ra['drone_model']}__{rb['drone_model']}"
        iq1, m1, meta1 = load_conditioned(ra["conditioned_npz_path"])
        iq2, m2, meta2 = load_conditioned(rb["conditioned_npz_path"])

        combined, slot_map, gap_list, meta = tdma_overlay(iq1, m1, meta1, iq2, m2, meta2, cfg)
        fs = meta["fs_hz"]
        rng = np.random.default_rng(abs(hash(pair_id)) % (2**32) ^ cfg.seed)
        injected, insertions = synthesize_and_insert(combined, gap_list, cfg, rng, fs)

        rows = cut_and_label_pair(injected, insertions, slot_map, gap_list, fs,
                                  meta["drones"], cfg.example_ms / 1000.0, iq_dir, pair_id)
        all_rows += rows
        for r in insertions:
            r["source_pair"] = pair_id
        all_ins += insertions
        n_ins = sum(1 for r in insertions if r["inserted"])
        print(f"  [{pair_id}] {len(gap_list)} gaps, {n_ins} inserted, {len(rows)} examples")

    if not all_rows:
        return None, None, fs

    labels = pd.DataFrame(all_rows)
    split = assign_splits(labels["source_pair"].unique(), np.random.default_rng(cfg.seed),
                          cfg.split_fracs)
    labels["split"] = labels["source_pair"].map(split)
    return labels, pd.DataFrame(all_ins), fs

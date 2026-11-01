"""
gap_file.py  (Member 1)

Takes two conditioned drone recordings, runs the overlay, then
  1. writes the gap file  (gaps.csv)
  2. checks the gaps       (prints PASS / FAIL for each check)
  3. saves a picture       (gaps_check.png)

Run from the repo's  src  folder, with the venv active:

    python ../scripts/gap_file.py corpus/DJI_Mavic_Air_conditioned.npz corpus/DJI_Inspire_2_conditioned.npz

Optional:  --out-dir gaps_out
           --mode overlap  (default) drones may overlap as recorded; a gap = BOTH drones quiet
           --mode tdma     strict turns, as in the old pipeline (for comparison)
"""
import argparse
import csv
import os
import sys

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from swarmrf.config import Config
from swarmrf.io import load_conditioned
from swarmrf.overlay import tdma_overlay, overlap_overlay

COLUMNS = ["gap_id", "drone_1", "drone_2", "first_slot", "last_slot", "n_slots",
           "start_sample", "end_sample", "length_samples", "length_ms"]


def build_rows(gap_list, slot_map, meta, fs):
    starts = np.array([s["start_sample"] for s in slot_map])
    ends = np.array([s["end_sample"] for s in slot_map])
    rows = []
    for i, g in enumerate(gap_list):
        first = int(np.searchsorted(starts, g["start_sample"]))
        last = int(np.searchsorted(ends, g["end_sample"]))
        n = int(g["end_sample"] - g["start_sample"])
        rows.append({
            "gap_id": i, "drone_1": meta["drones"][0], "drone_2": meta["drones"][1],
            "first_slot": first, "last_slot": last, "n_slots": last - first + 1,
            "start_sample": int(g["start_sample"]), "end_sample": int(g["end_sample"]),
            "length_samples": n, "length_ms": round(1000 * n / fs, 4),
        })
    return rows


OVERLAP_COLUMNS = ["gap_id", "drone_1", "drone_2", "start_sample", "end_sample",
                   "length_samples", "length_ms"]


def build_rows_overlap(gap_list, meta, fs):
    rows = []
    for i, g in enumerate(gap_list):
        n = int(g["end_sample"] - g["start_sample"])
        rows.append({"gap_id": i, "drone_1": meta["drones"][0], "drone_2": meta["drones"][1],
                     "start_sample": int(g["start_sample"]), "end_sample": int(g["end_sample"]),
                     "length_samples": n, "length_ms": round(1000 * n / fs, 4)})
    return rows


def run_checks_overlap(gap_list, mask1, mask2, cfg, fs, n_total):
    """Checks for the overlap model. Returns a list of (name, passed, detail)."""
    res = []
    min_gap = int(cfg.min_gap_ms * 1e-3 * fs)
    res.append(("there is at least one gap", len(gap_list) > 0, f"{len(gap_list)} gaps"))
    ordered = all(gap_list[i]["end_sample"] <= gap_list[i + 1]["start_sample"]
                  for i in range(len(gap_list) - 1))
    res.append(("gaps are sorted and never overlap each other", ordered, ""))
    inside = all(0 <= g["start_sample"] < g["end_sample"] <= n_total for g in gap_list)
    res.append(("every gap lies inside the recording", inside, ""))
    short = [g for g in gap_list if g["end_sample"] - g["start_sample"] < min_gap]
    res.append((f"every gap is at least {cfg.min_gap_ms} ms", not short, f"{len(short)} too short"))

    # no gap may contain ANY activity of EITHER drone (cumulative sums: fast on 120M samples)
    c1 = np.concatenate(([0], np.cumsum(mask1, dtype=np.int64)))
    c2 = np.concatenate(([0], np.cumsum(mask2, dtype=np.int64)))
    bad = sum(1 for g in gap_list
              if (c1[g["end_sample"]] - c1[g["start_sample"]]) > 0
              or (c2[g["end_sample"]] - c2[g["start_sample"]]) > 0)
    res.append(("no gap contains activity of either drone", bad == 0, f"{bad} gaps with activity"))

    # the gaps must be ALL the quiet time: no quiet stretch >= min_gap may be missed
    quiet = ~(mask1 | mask2)
    edges = np.diff(np.concatenate(([False], quiet, [False])).astype(np.int8))
    runs = [(a, b) for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))
            if b - a >= min_gap]
    found = {(g["start_sample"], g["end_sample"]) for g in gap_list}
    missed = [r for r in runs if (int(r[0]), int(r[1])) not in found]
    res.append(("no quiet stretch was missed", not missed, f"{len(missed)} missed"))
    return res


def run_checks(gap_list, slot_map, mask1, mask2, cfg, fs, n_total):
    """Return a list of (name, passed, detail)."""
    res = []
    min_gap = int(cfg.min_gap_ms * 1e-3 * fs)
    starts = {s["start_sample"] for s in slot_map}
    ends = {s["end_sample"] for s in slot_map}

    res.append(("there is at least one gap", len(gap_list) > 0, f"{len(gap_list)} gaps"))

    ordered = all(gap_list[i]["end_sample"] <= gap_list[i + 1]["start_sample"]
                  for i in range(len(gap_list) - 1))
    res.append(("gaps are sorted and never overlap each other", ordered, ""))

    inside = all(0 <= g["start_sample"] < g["end_sample"] <= n_total for g in gap_list)
    res.append(("every gap lies inside the recording", inside, ""))

    short = [g for g in gap_list if g["end_sample"] - g["start_sample"] < min_gap]
    res.append((f"every gap is at least {cfg.min_gap_ms} ms", not short,
                f"{len(short)} too short"))

    unaligned = [g for g in gap_list
                 if g["start_sample"] not in starts or g["end_sample"] not in ends]
    res.append(("every gap starts and ends on a slot edge", not unaligned,
                f"{len(unaligned)} not aligned"))

    # no gap may sit on a real burst of the drone that owns that slot
    bad = 0
    for g in gap_list:
        for s in slot_map:
            if s["start_sample"] >= g["start_sample"] and s["end_sample"] <= g["end_sample"]:
                m = mask1 if s["owner"] == "D1" else mask2
                if m[s["start_sample"]:s["end_sample"]].any():
                    bad += 1
    res.append(("no gap sits on a burst of the slot's owner", bad == 0, f"{bad} slots with a burst"))
    return res


def make_plot(path, mask1, mask2, slot_map, gap_list, fs, meta, zoom_ms=40):
    def trace(m, step):
        return m[: (len(m) // step) * step].reshape(-1, step).mean(axis=1)

    step = int(fs * 0.0005)  # 0.5 ms bins
    t = np.arange(len(trace(mask1, step))) * step / fs
    fig, ax = plt.subplots(2, 1, figsize=(12, 6))
    for k, (title, xmax) in enumerate([("Whole recording", None),
                                      (f"First {zoom_ms} ms (zoom)", zoom_ms / 1000)]):
        a = ax[k]
        a.plot(t, trace(mask1, step) + 1.2, label=meta["drones"][0] + " (activity)")
        a.plot(t, trace(mask2, step), label=meta["drones"][1] + " (activity)")
        for g in gap_list:
            if xmax is None or g["start_sample"] / fs < xmax:
                a.axvspan(g["start_sample"] / fs, g["end_sample"] / fs, color="tab:green", alpha=0.25)
        if xmax is not None:
            for s in (slot_map or []):
                if s["start_sample"] / fs < xmax:
                    a.axvline(s["start_sample"] / fs, color="gray", lw=0.4)
            a.set_xlim(0, xmax)
        a.set_title(title + "  (green = gap)")
        a.set_xlabel("time (s)")
        a.set_yticks([])
        a.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def process_pair(npz1, npz2, out_dir, mode="overlap", cfg=None):
    """Find the gaps for one pair of conditioned recordings, write the gap file,
    run the checks, save the picture. Returns a summary dict (see keys below)."""
    cfg = cfg or Config()
    iq1, m1, meta1 = load_conditioned(npz1)
    iq2, m2, meta2 = load_conditioned(npz2)
    if mode == "tdma":
        _, slot_map, gap_list, meta = tdma_overlay(iq1, m1, meta1, iq2, m2, meta2, cfg)
    else:
        _, gap_list, meta = overlap_overlay(iq1, m1, meta1, iq2, m2, meta2, cfg)
        slot_map = None
    fs = meta["fs_hz"]
    n_total = min(len(iq1), len(iq2))
    m1, m2 = m1[:n_total], m2[:n_total]
    del iq1, iq2                                   # free memory (each is ~1 GB)

    os.makedirs(out_dir, exist_ok=True)
    if mode == "tdma":
        rows, columns = build_rows(gap_list, slot_map, meta, fs), COLUMNS
    else:
        rows, columns = build_rows_overlap(gap_list, meta, fs), OVERLAP_COLUMNS
    csv_path = os.path.join(out_dir, "gaps.csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)

    total_ms = sum(r["length_ms"] for r in rows)
    gap_pct = 100 * total_ms / (1000 * n_total / fs)
    print(f"Drones: {meta['drones'][0]} + {meta['drones'][1]}")
    if mode == "tdma":
        print(f"Mode: tdma. Recording: {n_total / fs:.3f} s, {len(slot_map)} slots of {cfg.slot_ms} ms")
    else:
        print(f"Mode: overlap. Recording: {n_total / fs:.3f} s, "
              f"both drones on at once for {100 * meta['overlap_fraction']:.1f}% of the time")
    print(f"Gaps: {len(rows)}  (total {total_ms:.1f} ms = {gap_pct:.1f}% of the recording)")
    if rows:
        lens = [r["length_ms"] for r in rows]
        print(f"Gap length ms: min {min(lens):.2f}  median {np.median(lens):.2f}  max {max(lens):.2f}")
    print("Wrote gaps.csv\n")

    if mode == "tdma":
        results = run_checks(gap_list, slot_map, m1, m2, cfg, fs, n_total)
    else:
        results = run_checks_overlap(gap_list, m1, m2, cfg, fs, n_total)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))

    png = os.path.join(out_dir, "gaps_check.png")
    make_plot(png, m1, m2, slot_map, gap_list, fs, meta)
    print("\nWrote gaps_check.png")
    return {"drone_1": meta["drones"][0], "drone_2": meta["drones"][1], "mode": mode,
            "n_gaps": len(rows), "gap_percent": round(gap_pct, 2),
            "overlap_percent": round(100 * meta.get("overlap_fraction", 0.0), 2),
            "all_checks_passed": all(ok for _, ok, _ in results)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("npz1")
    p.add_argument("npz2")
    p.add_argument("--out-dir", default="gaps_out")
    p.add_argument("--mode", choices=["tdma", "overlap"], default="overlap")
    args = p.parse_args()
    summary = process_pair(args.npz1, args.npz2, args.out_dir, args.mode)
    sys.exit(0 if summary["all_checks_passed"] else 1)


if __name__ == "__main__":
    main()

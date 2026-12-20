#!/usr/bin/env python3
"""The drone's own bursts, one by one, per recording (Member 1; for Member 2's B3 fading check).

Runs realism.measure.own_burst_levels on every recording of a catalog (as conditioned: the samples
and the drone's activity mask) and writes:

  <out>/<recording>_own_bursts.csv   one row per burst of the drone itself, in time order:
                                     start_s, end_s, duration_us, core_us, level_db (power over
                                     the noise floor, the meaning of msg_snr_db), gap_before_ms,
                                     trimmed, at_edge
  <out>/summary.csv, summary.md      one row per recording: counts, level percentiles and the
                                     burst-to-burst jumps (own_burst_summary)

The floor is A0's floor_power from the recording's measurement file (--measured); when there is
none, it is measured here with measure.floor_details (and the summary says so). Reported, not
judged: the jumps include fading, the drone's own power changes and anything else inside the mask.
Leave out bursts with trimmed False or at_edge True (the summary's jumps already do).

  python ../scripts/measure_own_bursts.py                          (from src; catalog corpus_catalog.csv)
  python ../scripts/measure_own_bursts.py --catalog other.csv --out ../configs/realism/own_bursts
"""
import argparse
import csv
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                   # noqa: E402
from swarmrf.noise_model import model_file_name, recording_model_names  # noqa: E402
from swarmrf.realism.measure import floor_details, own_burst_levels, own_burst_summary  # noqa: E402

COLUMNS = ["start_s", "end_s", "duration_us", "core_us", "level_db", "gap_before_ms", "trimmed", "at_edge"]


def floor_of(measured, name, iq, mask, fs):
    """(floor_power, where it came from): the measurement file's floor_power, else measured here."""
    path = os.path.join(measured, model_file_name(name)) if measured else ""
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            v = json.load(fh).get("floor_power")
        if v is not None and v > 0:
            return float(v), "measurement file"
    return float(floor_details(iq, mask, fs=fs)["floor_power"]), "measured here"


def _cell(v):
    if isinstance(v, float):
        return round(v, 6)
    return "" if v is None else v


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3g}"
    return str(v)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"),
                    help="folder of the A0 measurement files (floor_power); '' to measure the floor here")
    ap.add_argument("--out", default=os.path.join("..", "configs", "realism", "own_bursts"))
    a = ap.parse_args(argv)
    cat = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(cat)
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for i, r in cat.iterrows():
        t0 = time.time()
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta.get("fs_hz", r.get("fs_hz", 60e6)))
        name, cond = names[i], str(r.get("condition", "") or "")
        floor, source = floor_of(a.measured, name, iq, mask, fs)
        bursts = own_burst_levels(iq, mask, fs, floor)
        fn = name.replace("#", "_")
        with open(os.path.join(a.out, f"{fn}_own_bursts.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLUMNS)
            w.writeheader()
            for b in bursts:
                w.writerow({k: _cell(b[k]) for k in COLUMNS})
        s = own_burst_summary(bursts)
        rows.append({"recording": name, "condition": cond, "floor_power": floor, "floor_from": source, **s})
        print(f"  {name} ({cond or '-'}): {s['n_bursts']} bursts, {s['n_used']} used, median level "
              f"{_fmt(s['level_db_p50'])} dB, median jump {_fmt(s['jump_abs_db_p50'])} dB "
              f"(floor from {source}, {time.time() - t0:.0f} s)")
    keys = list(rows[0].keys()) if rows else []
    with open(os.path.join(a.out, "summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("# The drone's own bursts per recording (Member 1, for the B3 fading check)\n\n"
                 "Made by `scripts/measure_own_bursts.py` (realism.measure.own_burst_levels). Runs of the "
                 "drone's activity mask, power over the burst's core (0.1 ms left out at each end) over the "
                 "receiver noise floor, in dB. Jumps: level differences of consecutive usable bursts (trimmed, "
                 "not at the edge, above the floor). Reported, not judged.\n\n")
        fh.write("| " + " | ".join(keys) + " |\n|" + "---|" * len(keys) + "\n")
        for r in rows:
            fh.write("| " + " | ".join(_fmt(r[k]) for k in keys) + " |\n")
    print(f"Written: {len(rows)} recordings, summary.csv, summary.md")
    return rows


if __name__ == "__main__":
    main()

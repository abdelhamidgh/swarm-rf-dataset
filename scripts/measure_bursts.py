#!/usr/bin/env python3
"""B6 measurements on real recordings: other radios' bursts per recording (Member 1).

Runs realism.measure.burst_statistics on every recording of a catalog (as conditioned: the
samples and the drone's activity mask) and writes, per recording, the table of bursts and its
summary, plus one summary table for all of them:

  <out>/<recording>_bursts.csv     one row per burst (start, duration, centre, bandwidth, level, ...)
  <out>/<recording>_bursts.json    the summary (rate, duty cycle, occupancy, percentiles, ...)
  <out>/summary.csv, summary.md    one row per recording

The numbers are reported here, not judged: the B6 gate (Member 4) compares them between held-out
BLUE / WIFI / BOTH recordings, and CLEAN vs BLUE. The method's known truth: gate_b6_bursts.py.
The catalog's "condition" column (clean / blue / wifi / both) is carried into the summary, and
for every recording the activity share is set next to the CLEAN recording of the same drone and
run, when the catalog has it: a much larger share means other radios are being counted as the
drone's own transmissions by the activity mask (they then hide in the "busy" time).

  python ../scripts/measure_bursts.py                          (from src; catalog corpus_catalog.csv)
  python ../scripts/measure_bursts.py --catalog other.csv --out ../configs/realism/bursts
"""
import argparse
import csv
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                   # noqa: E402
from swarmrf.noise_model import recording_model_names                   # noqa: E402
from swarmrf.realism.measure import burst_statistics, json_ready        # noqa: E402
from swarmrf.realism.overlap import load_band_times                      # noqa: E402

COLUMNS = ["start_s", "end_s", "duration_us", "low_mhz", "high_mhz", "centre_mhz", "bandwidth_mhz", "level_db",
           "power_over_floor_db", "touches_activity", "at_edge", "in_known_band"]


def twin_key(name):
    """The drone and run of a recording name (e.g. AIR_0010_00 -> AIR_00), to find its CLEAN twin;
    None when the name does not look like that."""
    m = re.match(r"^([A-Z0-9]+)_\d+_(\d+)$", name)
    return f"{m.group(1)}_{m.group(2)}" if m else None


def summary_row(name, condition, s):
    def p50(d, key):
        v = d.get(key)
        return None if v is None else v[1]
    o = s.get("outside_known_bands") or {}
    return {"recording": name, "condition": condition, "quiet_s": s["quiet_s"], "activity_share": s["activity_share"],
            "n_bursts": s["n_bursts"], "rate_per_s": s["rate_per_s"], "duty_cycle": s["duty_cycle"],
            "occupancy": s["occupancy"], "duration_us_median": p50(s, "duration_us_p10_50_90"),
            "bandwidth_mhz_median": p50(s, "bandwidth_mhz_p10_50_90"), "level_db_median": p50(s, "level_db_p10_50_90"),
            "share_narrow": s["share_narrow"], "share_wide": s["share_wide"],
            "n_in_known_band": s.get("n_in_known_band"), "n_band_unknown": s.get("n_band_unknown"),
            "outside_n": o.get("n_bursts"), "outside_rate_per_s": o.get("rate_per_s"),
            "outside_duty_cycle": o.get("duty_cycle"), "outside_bandwidth_mhz_median": p50(o, "bandwidth_mhz_p10_50_90"),
            "outside_share_narrow": o.get("share_narrow"), "outside_share_wide": o.get("share_wide")}


def _fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3g}"
    return str(v)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default=os.path.join("..", "configs", "realism", "bursts"))
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"),
                    help="the measurement files with each recording's band times (find_band); '' = none")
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
        bands = load_band_times(a.measured, name) if a.measured else None
        table, summ = burst_statistics(iq, mask, fs, bands=bands)
        fn = name.replace("#", "_")
        with open(os.path.join(a.out, f"{fn}_bursts.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLUMNS)
            w.writeheader()
            for b in table:
                w.writerow({k: (round(b[k], 6) if isinstance(b[k], float) else b[k]) for k in COLUMNS})
        with open(os.path.join(a.out, f"{fn}_bursts.json"), "w", encoding="utf-8") as fh:
            json.dump(json_ready({"recording": name, "condition": cond, **summ}), fh, indent=1, allow_nan=False)
            fh.write("\n")
        rows.append(summary_row(name, cond, summ))
        out_n = (summ.get("outside_known_bands") or {}).get("n_bursts")
        print(f"  {name} ({cond or '-'}): {summ['n_bursts']} bursts in {summ['quiet_s']:.2f} s of quiet time, "
              f"{'no band times' if bands is None else f'{out_n} outside its own bands'} ({time.time() - t0:.0f} s)")
    clean = {twin_key(r["recording"]): r["activity_share"] for r in rows if r["condition"].lower() == "clean"}
    for r in rows:
        c = clean.get(twin_key(r["recording"]))
        r["activity_share_clean_twin"] = c
    keys = list(rows[0].keys()) if rows else []
    with open(os.path.join(a.out, "summary.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, keys)
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("# Burst statistics per recording (B6 measurements, Member 1)\n\n"
                 "Made by `scripts/measure_bursts.py` (realism.measure.burst_statistics). Bursts in the quiet time "
                 "(+-0.5 MHz around 0 Hz not judged); reported, not judged (the B6 gate judges them). The outside_* "
                 "columns: only the bursts outside the recording's own bands (find_band's band times; in a CLEAN "
                 "recording, the bands are the drone's own weak signal). Durations in us, bandwidths in MHz, levels "
                 "in dB over the noise per Hz.\n\n")
        fh.write("| " + " | ".join(keys) + " |\n|" + "---|" * len(keys) + "\n")
        for r in rows:
            fh.write("| " + " | ".join(_fmt(r[k]) for k in keys) + " |\n")
    print(f"Written: {len(rows)} recordings, summary.csv, summary.md")
    return rows


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check measure_floor on the real recordings (Member 1, Phase A step A0). Read-only on the
data: it reads the catalog and the conditioned .npz files and writes a small report.

  A. known truth in REAL noise: the floor of one recording with (almost) no band of its own
     (DIS_0010_00 by default, its first 0.3 s) is measured alone, then again with fake bands
     added (each following the real noise's spectrum). Pass rule (the plan's): every floor,
     and every floor_density, within 0.2 dB of the floor measured alone.
  B. all recordings: find_band, then floor_details: the floor, the density, the DC offset (and
     the Level 1 noise model's, if given), how steady the floor is (each half), and the floor
     the other ways (whole windows; a plain mean; no band mask) to show what they would read.
  C. two recordings of the same drone (start of V3).

Each recording is normalised to an average power of 1, bursts included, so a floor is the
noise level relative to that recording's average: between recordings it differs mostly with
how strong and how frequent the drone's bursts are, not with the receiver. floor_density is
the noise per MHz over the receiver's flat part (1-14 MHz), so it does not depend on the
receiver's filter edge, which differs between recordings.

Usage (from the src folder, like run_all.py):
    python ../scripts/check_floor.py --catalog corpus_catalog.csv --out floor_check
    (add --noise-model noise_model_v7 to compare the DC offset with the Level 1 noise model)
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                  # noqa: E402
from swarmrf.noise_model import recording_model_names                 # noqa: E402
from swarmrf.realism import testsignals as ts                         # noqa: E402
from swarmrf.realism.measure import find_band, floor_details           # noqa: E402

CASES = [  # low, high (MHz), level above the noise (dB), on share, mean burst length (ms)
    (2, 12, 10, 0.6, 1.0), (2, 12, 6, 0.9, 1.0), (-17, -15, 8, 0.3, 1.0), (-5, 5, 6, 0.6, 1.0),
    (-17, -15, 0, 0.3, 0.1), (2, 12, 0, 0.3, 0.1),
]


def db(a, b):
    return float(10 * np.log10(a / b)) if a > 0 and b > 0 else float("nan")


def md_table(df):
    """A markdown table (no extra package needed)."""
    def cell(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return ""
        return f"{v:.4g}" if isinstance(v, float) else str(v)
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(cell(r[c]) for c in cols) + " |")
    return "\n".join(out)


def floor_of(iq, mask, fs):
    r = find_band(iq, mask, fs)
    return r, floor_details(iq, mask, r["band_on_mask"], fs, r["band_checked_mask"])


def part_a(iq, mask, fs, seconds, seed):
    n = min(len(iq), int(seconds * fs))
    x0, m0 = np.array(iq[:n], dtype=np.complex64), np.asarray(mask[:n], bool)
    _, alone = floor_of(x0, m0, fs)
    profile = ts.quiet_profile(x0, m0, fs)
    rows = [{"case": "nothing added", "floor_vs_alone_db": 0.0, "density_vs_alone_db": 0.0,
             "clean_ms": alone["floor_clean_ms"], "result": "reference"}]
    for k, (low, high, level, frac, burst_ms) in enumerate(CASES):
        rng = np.random.default_rng(seed + k)
        x, _ = ts.add_band(x0, fs, low, high, level, frac, rng, profile=profile, mean_on_ms=burst_ms)
        _, d = floor_of(x, m0, fs)
        e_floor = db(d["floor_power"], alone["floor_power"])
        e_dens = db(d["floor_density"], alone["floor_density"])
        ok = abs(e_floor) <= 0.2 and abs(e_dens) <= 0.2
        rows.append({"case": f"{low:+.1f} to {high:+.1f} MHz, {level} dB, on {frac:.0%}, bursts {burst_ms} ms",
                     "floor_vs_alone_db": round(e_floor, 3), "density_vs_alone_db": round(e_dens, 3),
                     "clean_ms": d["floor_clean_ms"], "result": "PASS" if ok else "FAIL"})
        print(f"  {rows[-1]['case']}: {rows[-1]['result']} ({e_floor:+.3f} dB)")
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="floor_check")
    ap.add_argument("--noise-model", default="", help="folder of a Level 1 noise fit (e.g. noise_model_v7)")
    ap.add_argument("--inject", default="DIS_0010_00", help="recording whose real noise gets the fake bands")
    ap.add_argument("--inject-seconds", type=float, default=0.3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only-known-truth", action="store_true",
                    help="run part A only (loads only the --inject recording)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    catalog = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(catalog)

    rows, part_a_table = [], None
    for name, (_, r) in zip(names, catalog.iterrows()):
        if a.only_known_truth and name != a.inject:
            continue
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        if name == a.inject:
            print(f"A. fake bands in the real noise of {name} (first {a.inject_seconds} s)")
            part_a_table = part_a(iq, mask, fs, a.inject_seconds, a.seed)
            part_a_table.to_csv(os.path.join(a.out, "floor_check_known_truth.csv"), index=False)
            if a.only_known_truth:
                print(md_table(part_a_table))
                return
        res, d = floor_of(iq, mask, fs)
        plain = floor_details(iq, mask, fs=fs)                  # no band mask
        del iq, mask
        row = {"recording": name,
               "floor_power": d["floor_power"], "floor_db": round(db(d["floor_power"], 1.0), 2),
               "floor_density": d["floor_density"],
               "density_db_per_mhz": round(db(d["floor_density"], 1.0), 2),
               "floor_power_no_dc": d["floor_power_no_dc"],
               "dc_offset_db": round(d["dc_offset_db"], 1),
               "dc_first_half_db": round(d["dc_first_half_db"], 1),
               "dc_second_half_db": round(d["dc_second_half_db"], 1),
               "clean_ms": d["floor_clean_ms"],
               "halves_diff_db": round(db(d["floor_second_half"], d["floor_first_half"]), 3),
               "window_based_vs_floor_db": round(db(d["floor_window_based"], d["floor_power"]), 3),
               "plain_mean_vs_floor_db": round(db(d["floor_plain_mean"], d["floor_power"]), 3),
               "no_band_mask_vs_floor_db": round(db(plain["floor_power"], d["floor_power"]), 3),
               "dropped_share": d["floor_dropped_share"],
               "band_on_frac": res["band_on_frac"]}
        if a.noise_model:
            path = os.path.join(a.noise_model, f"{name}.json")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    row["noise_model_dc_offset_db"] = round(json.load(fh)["info"]["dc_offset_db"], 1)
        rows.append(row)
        print(f"B. {name}: floor {row['floor_db']:+.2f} dB, density {row['density_db_per_mhz']:+.2f} dB/MHz, "
              f"clean {row['clean_ms']} ms, halves {row['halves_diff_db']:+.3f} dB, DC {row['dc_offset_db']} dB")

    table = pd.DataFrame(rows)
    table.to_csv(os.path.join(a.out, "floor_check.csv"), index=False)
    pairs = []
    table["drone"] = table["recording"].str[:3]
    for drone, g in table.groupby("drone"):
        if len(g) != 2:
            continue
        r1, r2 = g.iloc[0], g.iloc[1]
        pairs.append({"drone": drone, "recordings": f"{r1['recording']} vs {r2['recording']}",
                      "floor_diff_db": round(r2["floor_db"] - r1["floor_db"], 2),
                      "density_diff_db": round(r2["density_db_per_mhz"] - r1["density_db_per_mhz"], 2),
                      "dc_diff_db": round(r2["dc_offset_db"] - r1["dc_offset_db"], 1)})
    pairs = pd.DataFrame(pairs)

    lines = ["# measure_floor check (Phase A, step A0)", "",
             "The floor is taken where no band is on (find_band's mask, every band and short packets, "
             "16 us margins), in 8 us windows, frequency by frequency (median / ln 2 per bin, so other "
             "radios' packets nothing flagged do not lift it). floor_db: the floor relative to the "
             "recording's average power (each recording is normalised to 1, bursts included). "
             "density_db_per_mhz: the noise per MHz over the receiver's flat part (1-14 MHz), the same "
             "scale. dc_*: the DC offset's power relative to the floor, taken per clean stretch "
             "(it drifts, and its size changes along a recording).", ""]
    if part_a_table is not None:
        lines += [f"## A. Known truth: fake bands in the real noise of {a.inject} "
                  f"(first {a.inject_seconds} s)", "",
                  "Pass rule (fixed before running): every floor and floor_density within 0.2 dB of "
                  "the floor measured with nothing added.", "", md_table(part_a_table), ""]
    lines += ["## B. All recordings", "",
              "halves_diff_db: the floor in the second half of the recording vs the first. "
              "window_based_vs_floor_db: the floor from whole windows (leaving out windows far above "
              "the typical one); plain_mean_vs_floor_db: the plain mean of the clean windows; "
              "no_band_mask_vs_floor_db: the floor without find_band's mask. All three would be "
              "higher where something nothing flagged, or a band, is in the clean time. "
              "noise_model_dc_offset_db: the Level 1 noise fit's DC offset (its first ~1 s of quiet "
              "time).", "", md_table(table.drop(columns="drone")), "",
              "## C. Same drone, two recordings (start of V3)", "",
              "Between recordings the floor differs mostly with the drone's bursts (the normalisation), "
              "so floor_diff_db is not a receiver difference.", "",
              md_table(pairs) if len(pairs) else "(no pairs)", ""]
    with open(os.path.join(a.out, "floor_check.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\nReport written: {os.path.join(a.out, 'floor_check.md')}")


if __name__ == "__main__":
    main()

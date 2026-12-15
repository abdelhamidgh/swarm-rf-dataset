#!/usr/bin/env python3
"""Check find_band on the real recordings (Member 1, Phase A step A0). Read-only on the
data: it reads the catalog and the conditioned .npz files and writes a small report.

  A. known truth in REAL noise: fake bands (known place, on-time, strength) are added to
     the quiet noise of one recording with (almost) no band of its own (DIS_0010_00 by
     default) and must be found again. Each fake band follows the real noise's spectrum, so it
     is the stated level above the noise at every frequency. Pass rules as in tests/test_measure.py:
     edges within 0.5 MHz, on-time within 0.05, moments right >= 95% at >= 6 dB (>= 90%
     below), strength within 0.5 dB, and timing_reliable never true where fewer than 95% of
     the moments are right. Short weak bursts (like MAV's band) are included.
  B. all recordings: every band found, with its strength and how sure we are, next to
     what the Level 1 noise fit (v7) reported. The fit's "band cut %" adds a safety block
     on each side and drops short leftovers, and looked only at the first ~1 s of quiet
     time, so find_band's on-time is expected a bit BELOW the cut %.
     To compare like with like, the merged band cut is also run on the SAME (whole) quiet
     time without its safety blocks (cut_same_time), and find_band's on-time is given for the
     first and the second half of the recording (does the band change over time?).
  C. two recordings of the same drone: how much their bands differ (start of V3).

Usage (from the src folder, like run_all.py):
    python ../scripts/check_find_band.py --catalog corpus_catalog.csv --out band_check
    (add --fit-report noise_model_v7/fit_report.csv to compare with the v7 fit)
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                  # noqa: E402
from swarmrf.noise_model import (quiet_segments, recording_model_names,  # noqa: E402
                                 remove_band_signals)
from swarmrf.realism import testsignals as ts                         # noqa: E402
from swarmrf.realism.measure import find_band                          # noqa: E402

CASES = [  # low, high (MHz), level above the noise (dB), on share, mean burst length (ms)
    (2, 12, 10, 0.6, 1.0), (2, 12, 6, 0.3, 1.0), (2, 12, 6, 0.9, 1.0), (-17, -15, 8, 0.3, 1.0),
    (-2.9, -1.1, 8, 0.3, 1.0), (-5, 5, 6, 0.6, 1.0), (2, 12, 3, 0.6, 1.0),
    # short weak bursts, like MAV's band (a level of 0 dB = the band as strong as the noise:
    # on/off rise 3 dB)
    (-17, -15, 0, 0.3, 0.1), (-17, -15, 0, 0.1, 0.05), (-17, -15, 3, 0.3, 0.1), (2, 12, 0, 0.3, 0.1),
]


def part_a(iq, mask, fs, seconds, seed):
    n = min(len(iq), int(seconds * fs))
    x0, m0 = np.array(iq[:n], dtype=np.complex64), np.asarray(mask[:n], bool)
    rows = []
    own = find_band(x0, m0, fs)
    rows.append({"case": "nothing added", "found": _edges(own), "on_frac": own["band_on_frac"],
                 "truth_on_frac": 0.0, "moments_right": None, "band_db": None, "truth_db": None,
                 "result": "PASS" if own["band_low_mhz"] is None else "FAIL (band found)"})
    profile = ts.quiet_profile(x0, m0, fs)                      # the real noise's shape
    for k, (low, high, level, frac, burst_ms) in enumerate(CASES):
        rng = np.random.default_rng(seed + k)
        x, on = ts.add_band(x0, fs, low, high, level, frac, rng, profile=profile, mean_on_ms=burst_ms)
        r = find_band(x, m0, fs)
        truth_frac = float(on[r["band_checked_mask"]].mean())
        truth_db = float(10 * np.log10(1 + 10 ** (level / 10)))
        row = {"case": f"{low:+.1f} to {high:+.1f} MHz, {level} dB, on {frac:.0%}, bursts {burst_ms} ms",
               "found": _edges(r), "on_frac": r["band_on_frac"], "truth_on_frac": round(truth_frac, 4),
               "truth_db": round(truth_db, 2)}
        match = [b for b in r["bands"] if b["low_mhz"] < high and b["high_mhz"] > low]
        if not match:
            row.update(moments_right=None, band_db=None, result="FAIL (not found)")
        else:
            b = match[0]
            c = r["band_checked_mask"]
            acc = float((r["band_on_mask"][c] == on[c]).mean())
            fails = []
            if abs(b["low_mhz"] - low) > 0.5 or abs(b["high_mhz"] - high) > 0.5:
                fails.append("edges")
            if abs(b["on_frac"] - truth_frac) > 0.05:
                fails.append("on-time")
            if acc < (0.95 if level >= 6 else 0.90):
                fails.append("moments")
            if abs(b["band_db"] - truth_db) > 0.5:
                fails.append("strength")
            if b["timing_reliable"] and acc < 0.95:
                fails.append("flag says reliable")
            row.update(moments_right=round(acc, 3), band_db=b["band_db"],
                       timing_error_est=b["timing_error_est"], timing_reliable=b["timing_reliable"],
                       result="PASS" if not fails else "FAIL (" + ", ".join(fails) + ")")
        rows.append(row)
        print(f"  {row['case']}: {row['result']}")
    return pd.DataFrame(rows)


EMPTY_MHZ = ((-10.0, -3.0), (2.0, 5.0))   # a stretch empty in our recordings unless a band says otherwise
FILTER_TEST_MHZ = (20.0, 25.0)            # a narrow receiver filter is more than ...
NARROW_DB = -5.0                          # ... 5 dB down here (ours: -9 to -20, or about -1)


def mean_spectrum(iq, mask, fs, nfft=4096, max_frames=20000):
    """The mean power spectrum of a recording's quiet time (fftshift order, MHz axis)."""
    win = np.hanning(nfft)
    acc, cnt = np.zeros(nfft), 0
    for s, e in quiet_segments(mask, fs):
        L = ((e - s) // nfft) * nfft
        if L == 0:
            continue
        p = np.abs(np.fft.fft(np.asarray(iq[s:s + L]).reshape(-1, nfft) * win, axis=1)) ** 2
        acc += p.sum(axis=0)
        cnt += p.shape[0]
        if cnt >= max_frames:
            break
    return np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) / 1e6, np.fft.fftshift(acc / max(cnt, 1))


def spectrum_vs_empty(f, p, bands):
    """The spectrum relative to its own empty stretch (EMPTY_MHZ minus the recording's bands)."""
    empty = np.zeros(len(f), bool)
    for a, b in EMPTY_MHZ:
        empty |= (f >= a) & (f <= b)
    for d in bands:
        empty &= ~((f >= d["low_mhz"] - 0.5) & (f <= d["high_mhz"] + 0.5))
    return p / p[empty].mean() if empty.any() else p / np.median(p)


def independent_on_frac(spectra, bands_by_rec, filters):
    """On-time from mean power, without the timing model: all recordings of one receiver
    setting share the noise shape, so a band's extra mean power over the others (each relative
    to its own empty stretch) is on_frac x (rise - 1), rise = 10^(band_db / 10). The reference
    is the median of the recordings with the same filter and no band there."""
    out = {}
    for name, bands in bands_by_rec.items():
        f, rel = spectra[name]
        for k, d in enumerate(bands):
            sel = (f >= d["low_mhz"]) & (f <= d["high_mhz"])
            refs = []
            for other, (fo, relo) in spectra.items():
                if other == name or filters[other] != filters[name]:
                    continue
                if any(o["low_mhz"] < d["high_mhz"] + 0.5 and o["high_mhz"] > d["low_mhz"] - 0.5
                       for o in bands_by_rec[other]):
                    continue
                refs.append(relo[sel].mean())
            if not refs:
                out[(name, k)] = (None, 0, "no reference")
                continue
            x = rel[sel].mean() / np.median(refs)
            rise = 10 ** (d["band_db"] / 10)
            out[(name, k)] = (round(float((x - 1) / (rise - 1)), 3) if rise > 1 else None, len(refs),
                              "filter edge: rough" if abs((d["low_mhz"] + d["high_mhz"]) / 2) > 15 else "")
    return out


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


def _edges(r):
    if r["band_low_mhz"] is None:
        return "-"
    return f"{r['band_low_mhz']:+.2f} to {r['band_high_mhz']:+.2f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="band_check")
    ap.add_argument("--fit-report", default="", help="fit_report.csv of a noise fit, to compare with")
    ap.add_argument("--inject", default="DIS_0010_00", help="recording whose real noise gets the fake bands")
    ap.add_argument("--inject-seconds", type=float, default=0.3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only-known-truth", action="store_true",
                    help="run part A only (loads only the --inject recording)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    catalog = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(catalog)
    fit = None
    if a.fit_report and os.path.isfile(a.fit_report):
        fit = pd.read_csv(a.fit_report)
        fit = fit[fit["model"] == "own"].set_index("recording")

    rows, bands_all, part_a_table = [], [], None
    spectra, bands_by_rec = {}, {}
    for name, (_, r) in zip(names, catalog.iterrows()):
        if a.only_known_truth and name != a.inject:
            continue
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        if name == a.inject:
            print(f"A. fake bands in the real noise of {name} (first {a.inject_seconds} s)")
            part_a_table = part_a(iq, mask, fs, a.inject_seconds, a.seed)
            if a.only_known_truth:
                out = os.path.join(a.out, "band_check_known_truth.csv")
                part_a_table.to_csv(out, index=False)
                print(md_table(part_a_table))
                return
        res = find_band(iq, mask, fs)
        spectra[name] = mean_spectrum(iq, mask, fs)
        bands_by_rec[name] = res["bands"]
        chk, on = res["band_checked_mask"], res["band_on_mask"]
        checked_ms = float(chk.sum()) / fs * 1e3
        half = len(chk) // 2
        segs = [iq[s:e] for s, e in quiet_segments(mask, fs)]       # views, no copies
        _, st = remove_band_signals(segs, fs, pad_blocks=0, min_windows=1)
        del iq, mask, segs
        row = {"recording": name, "checked_ms": round(checked_ms, 1), "n_bands": len(res["bands"]),
               "band_mhz": _edges(res), "on_frac": res["band_on_frac"]}
        if res["bands"]:
            b = res["bands"][0]
            row.update(band_db=b["band_db"], kind=b["kind"], n_levels=b["n_levels"],
                       timing_reliable=b["timing_reliable"],
                       timing_error_est=b["timing_error_est"], on_run_ms=b["on_run_ms"],
                       n_switches=b["n_switches"], separation_db=b["separation_db"],
                       separation_spreads=b["separation_spreads"], found_by=b["found_by"],
                       on_frac_blocks=b["on_frac_blocks"],
                       on_first_half=round(float(on[:half][chk[:half]].mean()), 4) if chk[:half].any() else None,
                       on_second_half=round(float(on[half:][chk[half:]].mean()), 4) if chk[half:].any() else None)
        row.update(cut_same_time_pct=round(100 * st["removed_fraction"], 1),
                   cut_same_time_band=st["band_mhz"] or "-")
        if fit is not None and name in fit.index:
            row.update(fit_band_mhz=fit.loc[name, "band_signal_mhz"],
                       fit_cut_pct=fit.loc[name, "band_signal_cut_pct"])
        rows.append(row)
        for k, b in enumerate(res["bands"]):
            bands_all.append({"recording": name, "band": k + 1, **b})
        print(f"B. {name}: {row['band_mhz']} on {row['on_frac']:.1%} ({len(res['bands'])} band(s))")

    # receiver setting (filter) and the independent on-time
    filters = {}
    for name in spectra:
        f, p = spectra[name]
        rel = spectrum_vs_empty(f, p, bands_by_rec[name])
        spectra[name] = (f, rel)
        edge = (np.abs(f) >= FILTER_TEST_MHZ[0]) & (np.abs(f) <= FILTER_TEST_MHZ[1])
        edge_db = float(10 * np.log10(rel[edge].mean()))
        filters[name] = "narrow" if edge_db < NARROW_DB else "wide"
        for r in rows:
            if r["recording"] == name:
                r["filter"] = filters[name]
                r["level_20_25mhz_db"] = round(edge_db, 1)
    indep = independent_on_frac(spectra, bands_by_rec, filters)
    for r in rows:
        v, nref, note = indep.get((r["recording"], 0), (None, 0, ""))
        r["on_frac_from_mean_power"] = v
        r["n_reference_recordings"] = nref
        r["mean_power_note"] = note
    for b in bands_all:
        v, nref, note = indep.get((b["recording"], b["band"] - 1), (None, 0, ""))
        b["on_frac_from_mean_power"] = v
        b["mean_power_note"] = note
    table = pd.DataFrame(rows)
    bands = pd.DataFrame(bands_all)
    table.to_csv(os.path.join(a.out, "band_check.csv"), index=False)
    if part_a_table is not None:
        part_a_table.to_csv(os.path.join(a.out, "band_check_known_truth.csv"), index=False)
    if len(bands):
        bands.to_csv(os.path.join(a.out, "bands_all.csv"), index=False)

    # C. same drone, two recordings
    pairs = []
    table["drone"] = table["recording"].str[:3]
    for drone, g in table.groupby("drone"):
        if len(g) != 2:
            continue
        r1, r2 = g.iloc[0], g.iloc[1]
        row = {"drone": drone, "recordings": f"{r1['recording']} vs {r2['recording']}",
               "bands": f"{r1['band_mhz']} / {r2['band_mhz']}"}
        b1 = bands[bands["recording"] == r1["recording"]] if len(bands) else []
        b2 = bands[bands["recording"] == r2["recording"]] if len(bands) else []
        if len(b1) and len(b2):
            x1, x2 = b1.iloc[0], b2.iloc[0]
            row.update(low_diff_mhz=round(abs(x1["low_mhz"] - x2["low_mhz"]), 2),
                       high_diff_mhz=round(abs(x1["high_mhz"] - x2["high_mhz"]), 2),
                       on_frac_diff=round(abs(x1["on_frac"] - x2["on_frac"]), 3),
                       band_db_diff=round(abs(x1["band_db"] - x2["band_db"]), 2))
        pairs.append(row)
    pairs = pd.DataFrame(pairs)

    lines = ["# find_band check (Phase A, step A0)", "",
             "Bands are offsets from the centre frequency (MHz). on_frac = share of the CHECKED "
             "quiet time the band is on (quiet stretches, 0.3 ms trimmed next to bursts; bursts are "
             "not checked), from the fine timing (8 us windows, two-state model). band_db = power in "
             "the band when on vs off. timing_error_est = the model's expected share of wrong windows; "
             "timing_reliable = below 5%. on_run_ms = median on run. separation = on vs off level per "
             "window (dB, and in spreads). n_switches = separate on runs. found_by: bright (lifts "
             "whole blocks), together (its bins move together), both. on_frac_blocks = the old "
             "block-by-block on-time, for comparison. n_levels: 2 (off, on) or 3 (off and two "
             "on-levels). kind: band, or short packets (at most 2.5 MHz wide, on at most 0.5 ms at "
             "a time and at most 10% of the time: likely another radio, e.g. Bluetooth advertising "
             "on 2426 MHz = -11.5 MHz).", ""]
    if part_a_table is not None:
        lines += [f"## A. Known truth: fake bands in the real noise of {a.inject} "
                  f"(first {a.inject_seconds} s)", "",
                  "Pass rules (fixed before running): edges within 0.5 MHz, on-time within 0.05, "
                  "moments right >= 95% at >= 6 dB and >= 90% below, strength within 0.5 dB of "
                  "10*log10(1 + 10^(level/10)), and timing_reliable never true where fewer than 95% "
                  "of the moments are right; no band when nothing is added.", "",
                  md_table(part_a_table), ""]
    lines += ["## B. All recordings", "",
              "The v7 fit's cut % (fit_cut_pct) adds a safety block on each side and drops short "
              "leftovers, and looked only at the first ~1 s of quiet time, so on_frac is expected a "
              "bit below it. cut_same_time_pct is the merged band cut on the same whole quiet time "
              "without safety blocks (it also cuts anything else that lights a few bins, such as "
              "other radios' packets). on_first_half / on_second_half: the first and second half of "
              "the recording. filter: the receiver setting (narrow = more than 5 dB down at 20-25 MHz, "
              "relative to the empty stretch -10..-3 and +2..+5 MHz). on_frac_from_mean_power: the "
              "on-time WITHOUT the timing model, from the band's extra mean power over the recordings "
              "with the same filter and no band there (on_frac x (rise - 1)); n_reference_recordings "
              "of them. It needs the noise shape to agree between recordings, so it is rough on the "
              "filter edge (bands beyond 15 MHz: mean_power_note), where the filters of one setting "
              "differ (AIR_0010_00 vs DIS_0010_00: -10 vs -20 dB at 20-25 MHz).", "",
              md_table(table.drop(columns="drone")), ""]
    if len(bands) and (bands.groupby("recording").size() > 1).any():
        lines += ["Every band (recordings with more than one):", "",
                  bands[bands["recording"].isin(bands.groupby("recording").size()
                                                .loc[lambda s: s > 1].index)].pipe(md_table), ""]
    lines += ["## C. Same drone, two recordings (start of V3)", "",
              md_table(pairs) if len(pairs) else "(no pairs)", "",
              "Known limit: a band on (nearly) all the time cannot be found inside one recording "
              "(nothing switches; it is caught by comparing recordings, in the measurement step)."]
    with open(os.path.join(a.out, "band_check.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\nReport written: {os.path.join(a.out, 'band_check.md')}")


if __name__ == "__main__":
    main()

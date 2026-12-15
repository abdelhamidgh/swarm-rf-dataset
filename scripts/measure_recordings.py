#!/usr/bin/env python3
"""Measure every recording and write the measurement files (Member 1, Phase A step A0).

For each recording of the catalog, one file <name>.json (format: swarmrf.realism.params; the
name as load_measurements looks it up), one file <name>_band_times.csv (when each band is on,
and the time that was judged), and for all of them summary.md / summary.csv. Point the
pipeline's receiver_flaws_dir at the output folder. Read-only on the data.

Each recording is loaded once; find_band runs once and its masks are used by measure_floor
(floor_details) and measure_receiver_flaws, so every value equals the check scripts' reports.

The always-on check: a band on (nearly) all the time cannot be found inside one recording, so
each recording's noise spectrum (filter_shape_db) is compared with the median of the others
(noise_model.spectrum_blocks) inside the receiver's flat part (+-14 MHz, where the receivers'
filters do not differ). It uses every measurement file in the output folder of the same sample
rate, so a run with --only still compares with the others measured before. Such a band also
sits in that recording's floor (find_band cannot see it), so for a flagged recording the noise
under the band is taken as the others' shape at this recording's own level beside it, and
floor_power, floor_power_no_dc, floor_density, filter_shape_db, filter_edge_db and the bursts'
loudness above the floor are worked out again; the measured values stay with _uncorrected, and
always_on_check says what was patched. Not corrected: the floor's halves and other-way values,
and the noise method of the flaws (kept as measured). It cannot find a band in every recording
at once, one outside +-14 MHz, or anything with fewer than 4 recordings of a sample rate.

No folder paths are written into any file: the source file appears by its file name only.
Missing values are written as null (json_ready, allow_nan=False), never NaN.

Usage (from the src folder, like run_all.py):
    python ../scripts/measure_recordings.py --catalog corpus_catalog.csv --out ../configs/realism/measured
    (add --only AIR_0010_00 MIN_0010_01 to measure just these)
"""
import argparse
import csv
import datetime
import json
import os
import re
import subprocess
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src"))
from swarmrf.io import load_conditioned, read_catalog                  # noqa: E402
from swarmrf.noise_model import (measure_steps, model_file_name,       # noqa: E402
                                 quiet_segments, recording_model_names, spectrum_blocks)
from swarmrf.realism.measure import (DENSITY_MHZ, NFFT, _clip_level,   # noqa: E402
                                     _runs, find_band, floor_details, json_ready,
                                     measure_receiver_flaws)
from swarmrf.realism.params import (MEASUREMENT_KEYS, check_measurements,  # noqa: E402
                                    load_measurements)

FORMAT_VERSION = 1
ADC_MAX_SAMPLES = 4_000_000     # the converter grid is read from at most this many quiet samples
ALWAYS_ON_MHZ = DENSITY_MHZ[1]  # the always-on check: +-14 MHz (the flat part of the receivers)
ALWAYS_ON_BINS = 64


CODE_PATHS = ("src/swarmrf", "scripts/measure_recordings.py")   # the code the values come from


def code_version():
    """The git commit of the code (and whether the measuring code has uncommitted changes)."""
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                                text=True, timeout=20).stdout.strip() or None
        # only the measuring code counts (other local changes, e.g. in run_all.py, do not)
        # (changed, new or deleted files: git status, so a file not yet committed counts too)
        status = subprocess.run(["git", "status", "--porcelain", "--", *CODE_PATHS], cwd=REPO,
                                capture_output=True, text=True, timeout=20)
        dirty = bool(status.stdout.strip()) if status.returncode == 0 else None
        return commit, (dirty if commit else None)
    except (OSError, subprocess.SubprocessError):
        return None, None


def main_band(fb):
    """The team's three band keys: the biggest band that is not 'short packets' (another
    radio's), or none."""
    for b in fb["bands"]:
        if b["kind"] == "band":
            return b["low_mhz"], b["high_mhz"], b["on_frac"]
    return None, None, 0.0


def adc_grid(iq, mask, fs, floor_power):
    """The converter grid of the recording (noise_model.measure_steps on quiet samples): step
    in the recording's units (and per noise rms), offsets of I and Q as a share of a step, and
    the clip level when it clips. step 0 when no regular grid is found."""
    segs, total = [], 0
    for a, b in quiet_segments(mask, fs):
        take = min(b - a, ADC_MAX_SAMPLES - total)
        if take <= 0:
            break
        segs.append(np.asarray(iq[a:a + take]))
        total += take
    clip = _clip_level(iq)
    out = {"adc_step": None, "adc_step_per_noise_rms": None, "adc_offset_i": None,
           "adc_offset_q": None, "adc_samples_used": int(total),
           "clip_level_i": clip[0] if clip else None, "clip_level_q": clip[1] if clip else None}
    if not segs:
        return out
    step, off_i, off_q = measure_steps(segs)
    if step > 0:
        x = np.concatenate(segs).astype(np.complex128)
        rms = float(np.sqrt(np.mean(np.abs(x) ** 2)))
        out.update(adc_step=float(step * rms), adc_step_per_noise_rms=round(float(step), 6),
                   adc_offset_i=round(float(off_i), 4), adc_offset_q=round(float(off_q), 4))
    return out


def burst_loudness(iq, mask, floor_power):
    """How far the real bursts sit above the noise floor: per burst (>= 256 samples), its power
    less the floor, over the floor, in dB; the 10th, 50th and 90th percentile over the bursts."""
    out = {"n_bursts": 0, "burst_db_above_floor_p10": None, "burst_db_above_floor_p50": None,
           "burst_db_above_floor_p90": None}
    if not floor_power or not floor_power > 0:
        return out
    vals = []
    for a, b in _runs(np.asarray(mask, bool)):
        if b - a < NFFT:
            continue
        x = np.asarray(iq[a:b]).astype(np.complex128)
        p = float(np.mean(np.abs(x) ** 2))
        vals.append(10 * np.log10(max(p - floor_power, 1e-12 * floor_power) / floor_power))
    if vals:
        p10, p50, p90 = np.percentile(vals, [10, 50, 90])
        out.update(n_bursts=len(vals), burst_db_above_floor_p10=round(float(p10), 2),
                   burst_db_above_floor_p50=round(float(p50), 2),
                   burst_db_above_floor_p90=round(float(p90), 2))
    return out


def band_time_rows(fb, fs):
    """Rows of the band-times file: every on-time of every band, and every judged stretch."""
    rows = []
    for i, (b, runs) in enumerate(zip(fb["bands"], fb["band_on_runs"])):
        for a, e in runs:
            rows.append({"what": "on", "band": i, "low_mhz": b["low_mhz"], "high_mhz": b["high_mhz"],
                         "kind": b["kind"], "start_sample": int(a), "end_sample": int(e),
                         "start_s": round(a / fs, 9), "end_s": round(e / fs, 9)})
    for a, e in _runs(fb["band_checked_mask"]):
        rows.append({"what": "checked", "band": "", "low_mhz": "", "high_mhz": "", "kind": "",
                     "start_sample": int(a), "end_sample": int(e),
                     "start_s": round(a / fs, 9), "end_s": round(e / fs, 9)})
    return rows


BAND_TIME_FIELDS = ["what", "band", "low_mhz", "high_mhz", "kind", "start_sample", "end_sample",
                    "start_s", "end_s"]


def measure_one(iq, mask, fs, name, source_file, commit, dirty):
    """The measurement record of one recording, and its band-time rows."""
    n = len(iq)
    mask = np.asarray(mask, bool)[:n]
    fb = find_band(iq, mask, fs)
    on, checked = fb["band_on_mask"], fb["band_checked_mask"]
    fd = floor_details(iq, mask, on, fs, checked)
    fl = measure_receiver_flaws(iq, mask, fs, on, checked)
    low, high, frac = main_band(fb)
    rec = {
        "format_version": FORMAT_VERSION,
        "recording": name,
        "source_file": os.path.basename(str(source_file).replace("\\", "/")) if source_file else None,
        "measured_on": datetime.date.today().isoformat(),
        "code_version": commit, "code_uncommitted_changes": dirty,
        "fs_hz": float(fs), "duration_s": round(n / fs, 6),
        # the team's keys (realism.params.MEASUREMENT_KEYS)
        "floor_power": fd["floor_power"],
        "band_low_mhz": low, "band_high_mhz": high, "band_on_frac": frac,
        "q_gain": fl["q_gain"], "iq_phase_deg": fl["iq_phase_deg"],
        "image_rejection_db": fl["image_rejection_db"], "filter_edge_db": fl["filter_edge_db"],
    }
    rec.update({k: v for k, v in fd.items() if k not in rec})
    rec["bands"] = fb["bands"]
    rec.update({k: v for k, v in fl.items() if k not in rec})
    rec.update(adc_grid(iq, mask, fs, fd["floor_power"]))
    rec.update(burst_loudness(iq, mask, fd["floor_power"]))
    rec["always_on_check"] = None                                  # filled once all are measured
    return rec, band_time_rows(fb, fs)


def write_json(path, rec):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(rec), fh, indent=1, allow_nan=False)
        fh.write("\n")


def always_on(records):
    """always_on_check for every record (same sample rate, >= 4 recordings with a spectrum)."""
    out = {}
    by_fs = {}
    for name, r in records.items():
        if r.get("filter_shape_db") and r.get("filter_shape_mhz"):
            by_fs.setdefault(r["fs_hz"], []).append(name)
    for name, r in records.items():
        group = by_fs.get(r["fs_hz"], []) if r.get("filter_shape_db") else []
        out[name] = {"checked": len(group) >= 4, "compared_with": max(len(group) - 1, 0),
                     "range_mhz": ALWAYS_ON_MHZ, "flagged_mhz": None}
    for fs, group in by_fs.items():
        if len(group) < 4:
            continue
        f64 = np.fft.fftshift(np.fft.fftfreq(ALWAYS_ON_BINS, 1 / fs)) / 1e6
        psds = {}
        for name in group:
            r = records[name]
            db = np.interp(f64, r["filter_shape_mhz"], r["filter_shape_db"])
            psds[name] = 10 ** (db / 10)
        flagged = spectrum_blocks(psds, fs, nbins=ALWAYS_ON_BINS, edge_mhz=ALWAYS_ON_MHZ)
        for name in group:
            out[name]["flagged_mhz"] = flagged.get(name)
    return out


# The always-on correction: the receivers' flat part (+-14 MHz) has the same shape in every
# recording (within about 0.5 dB), so where one recording's noise spectrum holds a band that is
# on all the time, its noise there is taken as the others' median shape at this recording's own
# level (measured beside the band). The floor, its density, the filter shape and edge and the
# bursts' loudness above the floor are worked out again from that; the measured values are kept
# with _uncorrected. Always computed from the uncorrected values, so running again (e.g. with
# --only) gives the same result, and a band no longer flagged gets its measured values back.
CORRECTED_KEYS = ("floor_power", "floor_power_no_dc", "floor_density", "filter_shape_db",
                  "filter_edge_db", "burst_db_above_floor_p10", "burst_db_above_floor_p50",
                  "burst_db_above_floor_p90")
MIN_REFERENCE_BINS = 4     # the level beside the band needs at least this many unflagged flat bins


def uncorrected(rec):
    """A copy of a record with the measured values back in place (no correction)."""
    rec = dict(rec)
    for k in CORRECTED_KEYS:
        if k + "_uncorrected" in rec:
            rec[k] = rec.pop(k + "_uncorrected")
    rec["always_on_check"] = None
    return rec


def correct_always_on(rec, others, low_mhz, high_mhz):
    """The corrected values of one record whose noise holds a band on all the time between
    low_mhz and high_mhz, from the others' (uncorrected) spectra. Returns (values, patched range
    in MHz) or (None, reason)."""
    if rec.get("floor_power") is None or rec.get("floor_power_no_dc") is None:
        return None, "no floor measured"
    f = np.asarray(rec["filter_shape_mhz"], float)
    db = np.asarray(rec["filter_shape_db"], float)
    binw = float(np.median(np.diff(f)))
    flat = (np.abs(f) >= DENSITY_MHZ[0]) & (np.abs(f) <= DENSITY_MHZ[1])
    patch = (f >= low_mhz - binw / 2) & (f <= high_mhz + binw / 2)  # the edge bins hold part of it
    ref = flat & ~patch
    if ref.sum() < MIN_REFERENCE_BINS:
        return None, "too little flat spectrum beside the band"
    shapes = []
    for o in others:
        od = np.interp(f, o["filter_shape_mhz"], o["filter_shape_db"])
        shapes.append(od - np.median(od[ref]))
    med = np.median(np.array(shapes), axis=0)
    level = float(np.median(db[ref] - med[ref]))                    # this recording's level
    new = db.copy()
    new[patch] = med[patch] + level
    old_lin, new_lin = 10 ** (db / 10), 10 ** (new / 10)
    keep_all = float(new_lin.sum() / old_lin.sum())                  # equal-width bins: power ratio
    c = float(new_lin[flat].mean() / old_lin[flat].mean())           # the flat part's level ratio
    dc = rec["floor_power"] - rec["floor_power_no_dc"]
    no_dc = rec["floor_power_no_dc"] * keep_all
    vals = {"floor_power_no_dc": no_dc, "floor_power": no_dc + dc,
            "floor_density": rec["floor_density"] * c,
            "filter_shape_db": [round(float(v), 2) for v in new - 10 * np.log10(c)],
            "filter_edge_db": (round(float(rec["filter_edge_db"] + 10 * np.log10(c)), 2)
                               if rec.get("filter_edge_db") is not None else None)}
    lo, hi = float(f[patch].min() - binw / 2), float(f[patch].max() + binw / 2)
    return vals, [round(lo, 2), round(hi, 2)]


def apply_always_on(records, checks, load):
    """The records with always_on_check filled in and, where a band is flagged, corrected.
    records: {name: uncorrected record}; checks: always_on(records); load(name) -> (iq, mask)
    to work out the bursts' loudness again."""
    out = {}
    for name, rec in records.items():
        rec = dict(rec)
        ao = dict(checks[name], corrected=False, patched_mhz=None, not_corrected_reason=None)
        if ao["checked"] and ao["flagged_mhz"]:
            low, high = (float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", ao["flagged_mhz"])[:2])
            others = [r for n, r in records.items() if n != name and r.get("filter_shape_db")
                      and r["fs_hz"] == rec["fs_hz"]]
            vals, info = correct_always_on(rec, others, low, high)
            if vals is None:
                ao["not_corrected_reason"] = info
            else:
                for k in CORRECTED_KEYS:
                    if k in rec:
                        rec[k + "_uncorrected"] = rec[k]
                rec.update(vals)
                iq, mask = load(name)
                rec.update(burst_loudness(iq, mask, rec["floor_power"]))
                del iq, mask
                ao.update(corrected=True, patched_mhz=info)
        rec["always_on_check"] = ao
        out[name] = rec
    return out


SUMMARY_COLS = ["recording", "floor_power", "floor_density", "dc_offset_db", "band_low_mhz",
                "band_high_mhz", "band_on_frac", "n_bands", "q_gain", "iq_phase_deg",
                "image_rejection_db", "flaws_near_centre_measurable", "flaws_not_measurable_reason",
                "q_gain_wide", "iq_phase_deg_wide", "image_rejection_db_wide", "filter_edge_db",
                "adc_step_per_noise_rms", "clipped_share", "burst_db_above_floor_p50",
                "always_on_flagged_mhz"]


def summary_row(r):
    row = {k: r.get(k) for k in SUMMARY_COLS}
    row["n_bands"] = len(r.get("bands") or [])
    ao = r.get("always_on_check") or {}
    row["always_on_flagged_mhz"] = ao.get("flagged_mhz") if ao.get("checked") else "not checked"
    if ao.get("corrected"):
        row["always_on_flagged_mhz"] += " (corrected)"
    elif ao.get("not_corrected_reason"):
        row["always_on_flagged_mhz"] += f" (not corrected: {ao['not_corrected_reason']})"
    return row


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


def run(catalog, out, only=None, log=print):
    """Measure the catalog's recordings into the folder `out`. Returns the summary table."""
    os.makedirs(out, exist_ok=True)
    catalog = catalog.reset_index(drop=True)
    names = recording_model_names(catalog)
    for name in names:
        if model_file_name(name) == "default.json":
            raise ValueError(f"a recording named {name!r} would be written as default.json, "
                             "which the pipeline uses for every recording without its own file")
    if only:
        unknown = sorted(set(only) - set(names))
        if unknown:
            raise ValueError(f"not in the catalog: {unknown}")
    commit, dirty = code_version()
    for name, (_, r) in zip(names, catalog.iterrows()):
        if only and name not in only:
            continue
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta.get("fs_hz", r.get("fs_hz")))
        rec, rows = measure_one(iq, mask, fs, name, r.get("source_file"), commit, dirty)
        del iq, mask
        write_json(os.path.join(out, model_file_name(name)), rec)
        with open(os.path.join(out, model_file_name(name)[:-5] + "_band_times.csv"), "w",
                  newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=BAND_TIME_FIELDS)
            w.writeheader()
            w.writerows(rows)
        log(f"{name}: floor {rec['floor_power']:.4g}, band {rec['band_low_mhz']} to "
            f"{rec['band_high_mhz']} MHz on {rec['band_on_frac']}, q_gain {rec['q_gain']}, "
            f"phase {rec['iq_phase_deg']} deg"
            + ("" if rec["flaws_near_centre_measurable"]
               else f" (near centre not measurable: {rec['flaws_not_measurable_reason']})"))
    # the always-on check over every file of this catalog in the folder
    records = {}
    for name in names:
        path = os.path.join(out, model_file_name(name))
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                records[name] = uncorrected(json.load(fh))
    paths = dict(zip(names, catalog["conditioned_npz_path"]))

    def load(name):
        iq, mask, _ = load_conditioned(paths[name])
        return iq, np.asarray(mask, bool)[:len(iq)]

    records = apply_always_on(records, always_on(records), load)
    rows = []
    for name, rec in records.items():
        write_json(os.path.join(out, model_file_name(name)), rec)
        # read back exactly as the pipeline will
        back = load_measurements(out, name)
        check_measurements(back, where=model_file_name(name))
        missing = [k for k in MEASUREMENT_KEYS if k not in back]
        assert not missing, missing
        rows.append(summary_row(back))
    table = pd.DataFrame(rows, columns=SUMMARY_COLS)
    table.to_csv(os.path.join(out, "summary.csv"), index=False)
    not_measured = [r["recording"] for r in rows if not r["flaws_near_centre_measurable"]]
    flagged = [f"{r['recording']} ({r['always_on_flagged_mhz']} MHz)" for r in rows
               if r["always_on_flagged_mhz"] not in (None, "not checked")]
    lines = ["# Measurement files (Phase A, step A0)", "",
             f"{len(rows)} recordings, file format {FORMAT_VERSION}, code {commit or 'unknown'}"
             + (" (with uncommitted changes)" if dirty else "") + ".", "",
             "Main keys: the floor (band-off time only), the biggest switching band (not other "
             "radios' short packets), the I/Q mirror near the centre (0.6-5 MHz, where our "
             "messages sit; null when not measurable, with the reason) and the filter's drop at "
             "20-25 MHz. Every file also holds filter_shape_db / filter_shape_mhz, the wide-band "
             "and noise flaw values, all bands, the DC offset, the converter grid and the bursts' "
             "loudness above the floor; <name>_band_times.csv holds when each band is on.", "",
             "Near centre not measurable: " + (", ".join(not_measured) if not_measured else "none"), "",
             f"Always-on check (each noise spectrum vs the others' median, +-{ALWAYS_ON_MHZ:g} MHz): "
             + ("; ".join(flagged) if flagged else "nothing flagged"), "",
             md_table(table), ""]
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default=os.path.join("..", "configs", "realism", "measured"))
    ap.add_argument("--only", nargs="*", default=None, help="recording names to measure (default: all)")
    a = ap.parse_args()
    run(read_catalog(a.catalog), a.out, a.only)
    print(f"\nWritten: one file per recording, band times, summary.md (folder {os.path.basename(os.path.abspath(a.out))})")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Fit the Level 1 background-noise model from the quiet parts of the recordings
(Member 1). Read-only on the data: it only reads the catalog and the conditioned
.npz files, and writes small JSON model files and a report with numbers.

For every recording in the catalog:
  1. take the quiet stretches (mask off, 0.3 ms trimmed next to every burst, >= 2 ms long)
  2. split them alternately into a FIT half and a HELD-OUT half
  3. fit a model on the fit half, generate noise from it, and compare that noise
     with the held-out half (spectrum, I/Q, power wobble, kurtosis)
It also fits one POOLED model on the fit halves of all recordings and checks it
against every recording's held-out half. The per-recording numbers show whether
one pooled recipe is enough (the open team question).

Usage (from the src folder, like run_all.py):
    python ../scripts/fit_noise_model.py --catalog corpus_catalog.csv --out noise_model
Then build with:  noise_type: fitted, noise_model_path: noise_model
(a folder: each pair uses its own two recordings' models; a single .json file
makes every pair use that one model, for example pooled.json)
"""
import argparse
import os
import re
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                       # noqa: E402
from swarmrf.noise_model import (quiet_segments, fit_noise, measure_noise,  # noqa: E402
                                 compare, split_half, generate_like, remove_events, remove_band_signals,
                                 spectrum_blocks, chain_origin,
                                 recording_model_names, model_file_name, FittedNoise)

# What counts as a match on the held-out half (a judgement, stated in the report)
# The wobble differs from stretch to stretch, so it is compared as a spread: the
# median and the 90th percentile of the per-stretch wobble (CV of 0.06 ms window power).
# A wobble difference also passes when it is tiny in absolute terms (calm noise has
# wobble around 0.02, where a percentage rule is unfair).
LIMITS = {"psd_mean_abs_diff_db": 1.0, "q_over_i_std_diff": 0.02, "iq_corr_diff": 0.02,
          "wobble_median_rel_diff": 0.25, "wobble_p90_rel_diff": 0.35,
          "wobble_median_abs_diff": 0.03, "wobble_p90_abs_diff": 0.05}


def _range(model):
    v = model.wobble_sigmas
    if not v:
        return f"{model.wobble_sigma:.3f}"
    return f"{min(v):.3f}-{max(v):.3f} (median {np.median(v):.3f}, {len(v)} stretches)"


def pieces_of(iq, mask, fs, max_ms):
    segs = quiet_segments(mask, fs)
    out, total, cap = [], 0, int(max_ms * 1e-3 * fs)
    for s, e in segs:
        out.append(np.array(iq[s:e], dtype=np.complex64))
        total += e - s
        if total >= cap:
            break
    return out


def capped(pieces, fs, max_ms):
    """The first max_ms of the (clean) pieces."""
    out, total, cap = [], 0, int(max_ms * 1e-3 * fs)
    for p in pieces:
        if total >= cap:
            break
        out.append(p[:cap - total])
        total += len(out[-1])
    return out


def check(real, gen):
    c = compare(real, gen)
    rel = lambda a, b: abs(b - a) / max(a, 1e-9)
    c["wobble_median_rel_diff"] = rel(c["piece_cv_median_real"], c["piece_cv_median_generated"])
    c["wobble_p90_rel_diff"] = rel(c["piece_cv_p90_real"], c["piece_cv_p90_generated"])
    ok = (c["psd_mean_abs_diff_db"] <= LIMITS["psd_mean_abs_diff_db"]
          and abs(c["q_over_i_std_diff"]) <= LIMITS["q_over_i_std_diff"]
          and abs(c["iq_corr_diff"]) <= LIMITS["iq_corr_diff"]
          and (c["wobble_median_rel_diff"] <= LIMITS["wobble_median_rel_diff"]
               or abs(c["piece_cv_median_generated"] - c["piece_cv_median_real"]) <= LIMITS["wobble_median_abs_diff"])
          and (c["wobble_p90_rel_diff"] <= LIMITS["wobble_p90_rel_diff"]
               or abs(c["piece_cv_p90_generated"] - c["piece_cv_p90_real"]) <= LIMITS["wobble_p90_abs_diff"]))
    c["match"] = "yes" if ok else "NO"
    return c


def generated_stats(model, fs, like, nfft, seed):
    """Generate pieces of the same lengths as the real ones `like`, one call each."""
    return measure_noise(generate_like(model, like, np.random.default_rng(seed)), fs, nfft=nfft)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fit the Level 1 background-noise model.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="noise_model", help="folder for the model files and report")
    ap.add_argument("--nfft", type=int, default=256, help="spectrum bins (default 256)")
    ap.add_argument("--max-ms", type=float, default=400.0, help="quiet time used per recording")
    ap.add_argument("--remove-lines", action="store_true",
                    help="also smooth away narrow lines (other signals in the air); DC is always removed")
    ap.add_argument("--keep-events", action="store_true",
                    help="do NOT cut out short transmissions of other radios before fitting")
    ap.add_argument("--keep-band-signals", action="store_true",
                    help="do NOT cut out moments when a band is switched on (for example a drone's video "
                         "link that the burst detector misses); version-1/2 behaviour")
    ap.add_argument("--raw-ms", type=float, default=1000.0,
                    help="quiet time read per recording before band signals are cut out; the fit then "
                         "uses up to --max-ms of what is left")
    ap.add_argument("--band-db", type=float, default=3.0,
                    help="a band this many dB above the floor (relative to the rest of the band) counts")
    ap.add_argument("--warn-band-cut", type=float, default=85.0,
                    help="warn when band signals take more than this share (%%) of a recording's quiet time")
    ap.add_argument("--min-clean-ms", type=float, default=10.0,
                    help="skip a recording with less clean quiet time than this after the cuts")
    ap.add_argument("--event-db", type=float, default=1.0,
                    help="a 0.06 ms window this many dB above its stretch's median counts as an event")
    ap.add_argument("--no-dc", action="store_true",
                    help="do NOT fit the 0 Hz offset and hump (version-1 behaviour)")
    ap.add_argument("--uneven-boxes", action="store_true",
                    help="EXPERIMENTAL: also fit uneven converter boxes near zero. Off by default: it "
                         "moves the noise floor where a message is (a learnable clue), and the real "
                         "converter's rare codes span its whole range, which belongs to the 12-bit "
                         "rounding step (review of PR 28)")
    ap.add_argument("--no-steps", action="store_true",
                    help="do NOT fit the converter (ADC) steps (version-1 behaviour)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    catalog = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    pool_parts, held, rows, fs_all = {}, {}, [], set()

    print(f"Fitting the noise model on {len(catalog)} recording(s)...")
    for name, (_, r) in zip(recording_model_names(catalog), catalog.iterrows()):
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"]); fs_all.add(fs)
        pieces = pieces_of(iq, mask, fs, a.max_ms if a.keep_band_signals else max(a.raw_ms, a.max_ms))
        del iq, mask
        origin = list(range(len(pieces)))           # which quiet stretch each piece comes from
        if a.keep_band_signals:
            bs = {"removed_fraction": 0.0, "n_band_events": 0, "band_mhz": ""}
        else:                                       # first: the band signals set the level the event rule uses
            pieces, bs = remove_band_signals(pieces, fs, above_db=a.band_db)
            origin = bs["origin"]
            pieces = capped(pieces, fs, a.max_ms)
            origin = origin[:len(pieces)]
        if a.keep_events:
            ev = {"removed_fraction": 0.0, "n_events": 0, "n_clean_pieces": len(pieces)}
        else:
            pieces, ev = remove_events(pieces, fs, threshold_db=a.event_db)
            origin = chain_origin(origin, ev["origin"])
        notes = []
        if 100 * bs["removed_fraction"] > a.warn_band_cut:
            notes.append(f"band on {100 * bs['removed_fraction']:.0f}% of the quiet time: little clean noise, "
                         "and a band on (nearly) all the time could not be found inside this recording")
            print(f"  WARNING {name}: {notes[-1]}")
        clean_ms = sum(map(len, pieces)) / fs * 1e3
        fit_half, held_half = split_half(pieces, origin)  # whole stretches alternate: no slice in both halves
        if clean_ms < a.min_clean_ms or not fit_half or not held_half:
            print(f"  {name}: only {clean_ms:.1f} ms of clean quiet time left after the cuts, skipped")
            rows.append({"model": "own", "recording": name, "match": "skipped",
                         "band_signal_cut_pct": round(100 * bs["removed_fraction"], 1),
                         "band_signal_mhz": bs["band_mhz"], "quiet_ms_fit": round(clean_ms, 1),
                         "check": f"skipped: {clean_ms:.1f} ms of clean quiet time"})
            continue
        model = fit_noise(fit_half, fs, nfft=a.nfft, remove_lines=a.remove_lines, seed=a.seed,
                          dc=not a.no_dc, steps=not a.no_steps, boxes=a.uneven_boxes)
        model.info["recording"] = name
        model.info["band_cut"] = not a.keep_band_signals      # the checks clean the real noise the same way
        model.info["band_db"] = a.band_db
        model.info["event_cut"] = not a.keep_events
        model.info["event_db"] = a.event_db
        if notes:
            model.info["band_check"] = "; ".join(notes)
        model.save(os.path.join(a.out, model_file_name(name)))
        real = measure_noise(held_half, fs, nfft=a.nfft)
        gen = generated_stats(model, fs, held_half, a.nfft, a.seed + 1)
        c = check(real, gen)
        rows.append({"model": "own", "recording": name,
                     "band_signal_cut_pct": round(100 * bs["removed_fraction"], 1),
                     "band_signal_mhz": bs["band_mhz"],
                     "events_found": ev["n_events"],
                     "quiet_time_cut_pct": round(100 * ev["removed_fraction"], 1),
                     "quiet_ms_fit": round(sum(map(len, fit_half)) / fs * 1e3, 1),
                     "quiet_ms_heldout": round(real["n_samples"] / fs * 1e3, 1),
                     "q_gain": round(model.q_gain, 4), "iq_phase_deg": round(np.degrees(model.iq_phase), 2),
                     "wobble_sigma": round(model.wobble_sigma, 4),
                     "dc_offset_db": round(model.info["dc_offset_db"], 1),
                     "dc_peak_db": (None if model.info["dc_peak_db"] is None
                                    else round(model.info["dc_peak_db"], 1)),
                     "q_step": round(model.q_step, 3),
                     "uneven_boxes": "yes" if model.q_boxes else "no",
                     "q_pre_gain": round(model.q_pre_gain, 3),
                     "wobble_sigma_range": _range(model), **{k: round(v, 4) if isinstance(v, float) else v
                                                                      for k, v in c.items()},
                     "check": "; ".join(notes) if notes else "ok"})
        # pool shapes, not levels: each recording's noise level differs (up to 5 dB in our
        # data) and the SNR sets the level anyway, so scale each to power 1 before pooling,
        # otherwise the level differences would be counted as power wobble
        p_rec = float(np.mean(np.abs(np.concatenate(fit_half)) ** 2))
        pool_parts[name] = [x / np.float32(np.sqrt(p_rec)) for x in fit_half]
        held[name] = (real, held_half)
        print(f"  {name}: band signal on {100 * bs['removed_fraction']:.0f}% of the quiet time"
              f"{' (' + bs['band_mhz'] + ' MHz)' if bs['band_mhz'] else ''}; {ev['n_events']} short transmissions cut out "
              f"({100 * ev['removed_fraction']:.1f}% of the quiet time); Q/I {model.q_gain:.3f}, phase {np.degrees(model.iq_phase):+.2f} deg, "
              f"wobble sigma {_range(model)}; held-out match: {c['match']}")

    if len(fs_all) != 1:
        raise SystemExit(f"recordings have different sample rates {sorted(fs_all)}; cannot pool")
    # a band on (nearly) all the time cannot be found inside its recording; it stays in the
    # fitted spectrum, where it stands above the other recordings' (same receiver)
    if not a.keep_band_signals:
        own = {r["recording"]: FittedNoise.load(os.path.join(a.out, model_file_name(r["recording"])))
               for r in rows if r["model"] == "own" and r.get("match") != "skipped"}
        blocks = spectrum_blocks({k: m.psd for k, m in own.items()}, next(iter(fs_all)), above_db=a.band_db)
        for k, band in blocks.items():
            msg = (f"its spectrum stands more than {a.band_db:g} dB above the other recordings' at {band} MHz: "
                   "a band may be on all the time there (not cut)")
            print(f"  WARNING {k}: {msg}")
            m = own[k]
            m.info["band_check"] = "; ".join(x for x in (m.info.get("band_check"), msg) if x)
            m.save(os.path.join(a.out, model_file_name(k)))
            for r in rows:
                if r["model"] == "own" and r["recording"] == k:
                    r["check"] = msg if r.get("check") in (None, "ok") else r["check"] + "; " + msg
                    r["match"] = "flagged"            # its held-out check compared band with band
        flagged = set(blocks)
    else:
        flagged = set()
    # the pooled model leaves flagged recordings out: their spectrum holds a band
    fit_all = [x for k, v in pool_parts.items() if k not in flagged for x in v]
    held = {k: v for k, v in held.items() if k not in flagged}
    if not fit_all:
        raise SystemExit("no recording had usable quiet stretches")
    fs = fs_all.pop()
    pooled = fit_noise(fit_all, fs, nfft=a.nfft, remove_lines=a.remove_lines, seed=a.seed,
                       dc=not a.no_dc, steps=False)      # scaled pieces from different grids: no steps
    pooled.info["recording"] = "pooled: " + ", ".join(held)
    if flagged:
        pooled.info["left_out"] = ", ".join(sorted(flagged)) + " (band may be on all the time)"
    pooled.save(os.path.join(a.out, "pooled.json"))
    for name, (real, like) in held.items():
        gen = generated_stats(pooled, fs, like, a.nfft, a.seed + 2)
        c = check(real, gen)
        rows.append({"model": "pooled", "recording": name,
                     "q_gain": round(pooled.q_gain, 4), "iq_phase_deg": round(np.degrees(pooled.iq_phase), 2),
                     "wobble_sigma": round(pooled.wobble_sigma, 4), "wobble_sigma_range": _range(pooled),
                     **{k: round(v, 4) if isinstance(v, float) else v for k, v in c.items()}})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.out, "fit_report.csv"), index=False)

    cols = ["model", "recording", "match", "psd_mean_abs_diff_db", "q_over_i_std_diff", "iq_corr_diff",
            "piece_cv_median_real", "piece_cv_median_generated", "piece_cv_p90_real",
            "piece_cv_p90_generated", "kurtosis_real", "kurtosis_generated"]
    lines = ["# Level 1 noise model: fit report", "",
             f"Recordings: {len(held)}; sample rate {fs:,.0f} Hz; spectrum bins {a.nfft}; "
             f"in-air lines {'removed' if a.remove_lines else 'kept'}; 0 Hz offset and hump "
             f"{'NOT fitted' if a.no_dc else 'fitted (offset and jitter in dB of the noise power, hump peak at 14.6 kHz bins)'}; "
             f"converter steps {'NOT fitted' if a.no_steps else 'fitted (step as a share of the noise rms; 0 = no regular grid)'}; "
             f"uneven converter boxes near zero {'fitted (EXPERIMENTAL: how often the real noise uses each value near zero; further out the boxes are even; it moves the floor where a message is)' if (a.uneven_boxes and not a.no_steps) else 'NOT fitted (even boxes, the default: the converter codes belong to the 12-bit rounding step)'}; short "
             f"transmissions of other radios {'KEPT' if a.keep_events else 'cut out before fitting (a 0.06 ms window more than ' + str(a.event_db) + ' dB above its stretch median, plus one window each side)'}; "
             f"band signals (part of the spectrum switched on, such as a video link the burst detector misses) "
             f"{'KEPT' if a.keep_band_signals else 'cut out first (a band at least 2 MHz wide more than ' + str(a.band_db) + ' dB above the floor, relative to the rest of the band)'}.", "",
             "| recording | band signal cut (%) | its band (MHz) | short transmissions found | quiet time cut out (%) | "
             "quiet ms left to fit | 0 Hz offset (dB) | 0 Hz hump peak (dB) | converter step (x rms) | "
             "uneven boxes | kurtosis real / model (held-out) | check |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|",
             *[f"| {r['recording']} | {r.get('band_signal_cut_pct', '-')} | {r.get('band_signal_mhz') or '-'} | "
               f"{r.get('events_found', '-')} | {r.get('quiet_time_cut_pct', '-')} | {r.get('quiet_ms_fit', '-')} | "
               f"{r.get('dc_offset_db', '-')} | {r.get('dc_peak_db', '-')} | {r.get('q_step', '-')} | "
               f"{r.get('uneven_boxes', '-')} | "
               + (f"{r['kurtosis_real']:+.2f} / {r['kurtosis_generated']:+.2f}" if r.get('match') != 'skipped' else '-')
               + f" | {r.get('check', 'ok')} |"
               for r in rows if r["model"] == "own"], "",
             "Check: a band on more than " + f"{a.warn_band_cut:g}" + "% of the quiet time leaves little clean noise; a "
             "band on (nearly) ALL the time cannot be found inside its recording (the floor needs some clean time) "
             "and is caught by comparing the fitted spectra of the recordings, which share one receiver. Models "
             f"fitted on less than 50 ms of clean noise rest on few quiet stretches: their checks are weak evidence. "
             f"Fit and held-out halves share out whole quiet stretches (each to the half with less noise so far), so no stretch is in both.", "",
             "Each model is fitted on half of a recording's quiet stretches and checked on the other half. "
             f"Match = spectrum within {LIMITS['psd_mean_abs_diff_db']} dB on average, Q/I ratio and I/Q "
             f"correlation within {LIMITS['q_over_i_std_diff']}, and the wobble spread close: median of the "
             f"per-stretch wobble within {int(LIMITS['wobble_median_rel_diff'] * 100)}% and its 90th percentile "
             f"within {int(LIMITS['wobble_p90_rel_diff'] * 100)}% (or within {LIMITS['wobble_median_abs_diff']} and "
             f"{LIMITS['wobble_p90_abs_diff']} in absolute terms, for calm noise). The wobble strength is drawn anew for every "
             "generated piece from the values measured on the fit half. These limits are our judgement; with "
             "about 15 stretches per half, the spread itself is uncertain. Kurtosis is shown but not scored: "
             "the model cannot make lighter-than-Gaussian tails. With the experimental uneven boxes the fit "
             "copies how often each code is used, so a kurtosis match is then a consistency check, not "
             "independent evidence.", "",
             "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    with open(os.path.join(a.out, "fit_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    n_ok = int((df["match"] == "yes").sum())
    print(f"\nPooled model: Q/I {pooled.q_gain:.3f}, phase {np.degrees(pooled.iq_phase):+.2f} deg, "
          f"wobble sigma {_range(pooled)}")
    n_files = int(((df["model"] == "own") & (df["match"] != "skipped")).sum()) if "model" in df else len(held)
    if flagged:
        print(f"Left out of the pooled model (band may be on all the time): {', '.join(sorted(flagged))}")
    print(f"Held-out checks passed: {n_ok} of {len(df)}. Wrote {n_files + 1} model file(s), "
          f"fit_report.md and fit_report.csv into the '{os.path.basename(os.path.normpath(a.out))}' folder.")


if __name__ == "__main__":
    main()

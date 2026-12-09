"""
diagnose_noise.py

Measures the two things the fitted noise model leaves out, in each recording's
real quiet noise, so they can be added to the model the right way:

  1. The 0 Hz spike: is it a constant offset (one exact frequency), or a wider
     hump around 0 Hz, or a dip? How strong is it compared with the noise?
  2. The converter (ADC) steps: how big is one step compared with the noise,
     and do the I and Q values sit on a regular grid?

Uses the same unseen quiet time as validate_noise.py (after the first --skip-ms
of quiet time, which the fit used), with other radios' packets cut out.

Run from the src folder:
    python ../scripts/diagnose_noise.py
Results: noise_validation/diagnosis.md and diagnosis.csv
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.io import load_conditioned, read_catalog                       # noqa: E402
from swarmrf.noise_model import quiet_segments, recording_model_names, remove_events  # noqa: E402


def unseen_quiet(iq, mask, fs, skip_ms):
    out, total, cap = [], 0, int(skip_ms * 1e-3 * fs)
    for s, e in quiet_segments(mask, fs):
        if total < cap:
            total += e - s
            continue
        out.append(np.array(iq[s:e], dtype=np.complex64))
    return out


def psd_avg(pieces, nper, remove_mean=False):
    """Welch PSD averaged over pieces (fftshift order), each piece weighted by its length."""
    import scipy.signal as sig
    acc, w = None, 0
    for p in pieces:
        if len(p) < nper:
            continue
        x = p - p.mean() if remove_mean else p
        f, P = sig.welch(x, fs=1.0, nperseg=nper, return_onesided=False, detrend=False)
        P = np.fft.fftshift(P) * len(p)
        acc = P if acc is None else acc + P
        w += len(p)
    return acc / w


def centre_profile(P, k=8):
    """dB of bins -k..+k around the centre, relative to the median of bins 3k..10k away."""
    c = len(P) // 2
    ref = np.median(np.r_[P[c - 10 * k:c - 3 * k], P[c + 3 * k:c + 10 * k]])
    return 10 * np.log10(P[c - k:c + k + 1] / ref)


def grid(values):
    """Step and offset of the value grid: (step, offset, share of values on the grid, n distinct)."""
    u = np.unique(values.astype(np.float64))
    if len(u) < 3:
        return np.nan, np.nan, np.nan, len(u)
    d = np.diff(u)
    step = float(np.median(d))
    off = float(np.mod(np.angle(np.mean(np.exp(2j * np.pi * u / step))) / (2 * np.pi) * step, step))  # circular mean
    resid = np.abs((u - off) / step - np.round((u - off) / step))
    return step, off, float(np.mean(resid < 0.05)), len(u)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure the 0 Hz spike and converter steps of the real noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0)
    ap.add_argument("--max-ms", type=float, default=300.0, help="quiet time measured per recording")
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rows, profiles = [], {}
    for name, (_, r) in zip(recording_model_names(cat), cat.iterrows()):
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        raw = unseen_quiet(iq, mask, fs, a.skip_ms)
        del iq, mask
        pieces, _ = remove_events(raw, fs)
        keep, tot = [], 0
        for p in pieces:
            keep.append(p)
            tot += len(p)
            if tot >= a.max_ms * 1e-3 * fs:
                break
        pieces = keep
        if not pieces:
            print(f"  {name}: no unseen quiet time, skipped")
            continue
        allx = np.concatenate(pieces)
        pw = float(np.mean(np.abs(allx) ** 2))
        rms = np.sqrt(pw)

        # ---- 0 Hz: offset per piece and spectrum around 0 Hz
        means = np.array([p.mean() for p in pieces])
        lens = np.array([len(p) for p in pieces], dtype=float)
        mean_all = np.sum(means * lens) / lens.sum()
        off_db = 10 * np.log10(np.abs(mean_all) ** 2 / pw + 1e-30)
        piece_off_db = 10 * np.log10(np.sum(np.abs(means) ** 2 * lens) / lens.sum() / pw + 1e-30)
        expected_db = 10 * np.log10(1.0 / np.mean(lens))           # what pure noise would give
        coh = np.abs(np.sum(means * lens)) / (np.sum(np.abs(means) * lens) + 1e-30)
        P256 = psd_avg(pieces, 256)
        P256m = psd_avg(pieces, 256, remove_mean=True)
        P4k = psd_avg(pieces, 4096)
        P4km = psd_avg(pieces, 4096, remove_mean=True)
        c = 128
        dc256 = 10 * np.log10(P256[c] / np.median(np.r_[P256[c - 12:c - 3], P256[c + 4:c + 13]]))
        dc256m = 10 * np.log10(P256m[c] / np.median(np.r_[P256m[c - 12:c - 3], P256m[c + 4:c + 13]]))
        prof = centre_profile(P4k)
        profm = centre_profile(P4km)
        profiles[name] = (prof, profm)
        width_bins = int(np.sum(prof > 3.0))                        # bins (14.6 kHz each) more than 3 dB up

        # ---- converter steps
        si, oi, oni, ni = grid(allx.real)
        sq, oq, onq, nq = grid(allx.imag)
        rows.append({
            "recording": name, "drone": r["drone_model"], "quiet_ms": round(tot / fs * 1e3, 1),
            "noise_power_db": round(10 * np.log10(pw), 1),
            "offset_db_vs_noise": round(off_db, 1), "offset_per_piece_db": round(piece_off_db, 1),
            "offset_if_pure_noise_db": round(expected_db, 1), "offset_same_direction": round(coh, 2),
            "offset_re_per_rms": round(mean_all.real / rms, 4), "offset_im_per_rms": round(mean_all.imag / rms, 4),
            "dc_bin_256_db": round(dc256, 1), "dc_bin_256_db_offset_removed": round(dc256m, 1),
            "dc_peak_4096_db": round(prof[8], 1), "dc_peak_4096_db_offset_removed": round(profm[8], 1),
            "bins_over_3db_4096": width_bins,
            "i_levels": ni, "q_levels": nq,
            "i_step_per_rms": round(si / rms, 4) if si == si else np.nan,
            "q_step_per_rms": round(sq / rms, 4) if sq == sq else np.nan,
            "i_on_grid": round(oni, 3) if oni == oni else np.nan, "q_on_grid": round(onq, 3) if onq == onq else np.nan,
            "i_grid_offset_per_step": round(oi / si, 3) if si == si else np.nan,
            "q_grid_offset_per_step": round(oq / sq, 3) if sq == sq else np.nan,
        })
        print(f"  {name}: 0 Hz bin {dc256:+.1f} dB (offset removed: {dc256m:+.1f} dB); "
              f"offset {off_db:.1f} dB vs noise; I/Q levels {ni}/{nq}, step {si / rms:.3f}/{sq / rms:.3f} x rms")

    if not rows:
        raise SystemExit("Nothing measured.")
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(a.out, "diagnosis.csv"), index=False)

    L = ["# Diagnosis: 0 Hz spike and converter steps in the real quiet noise", "",
         f"{len(d)} recordings; unseen quiet time with other radios' packets cut out (up to {a.max_ms:g} ms each).", "",
         "## 0 Hz", "",
         "| Recording | 0 Hz bin vs neighbours (256 bins) | same, offset removed | peak at 4096 bins | same, offset removed | "
         "bins >3 dB | constant offset vs noise | per piece | pure noise would give | same direction (0-1) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.recording} | {r.dc_bin_256_db:+.1f} dB | {r.dc_bin_256_db_offset_removed:+.1f} dB | "
                 f"{r.dc_peak_4096_db:+.1f} dB | {r.dc_peak_4096_db_offset_removed:+.1f} dB | {r.bins_over_3db_4096} | "
                 f"{r.offset_db_vs_noise:+.1f} dB | {r.offset_per_piece_db:+.1f} dB | {r.offset_if_pure_noise_db:+.1f} dB | "
                 f"{r.offset_same_direction:.2f} |")
    L += ["", "How to read it: if removing each piece's average makes the 0 Hz bin flat, the spike is a "
          "constant offset; if it stays, it is a wider hump; a negative value is a dip. 'bins >3 dB' counts "
          "14.6 kHz bins around 0 Hz that stand out.", "",
          "## Converter steps", "",
          "| Recording | distinct I / Q values | step / noise rms (I / Q) | values on the grid (I / Q) | grid offset (I / Q, in steps) |",
          "|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.recording} | {r.i_levels} / {r.q_levels} | {r.i_step_per_rms} / {r.q_step_per_rms} | "
                 f"{r.i_on_grid} / {r.q_on_grid} | {r.i_grid_offset_per_step} / {r.q_grid_offset_per_step} |")
    L += ["", "Centre profiles at 4096 bins (dB, bins -8..+8; second line with each piece's average removed):", ""]
    for k, (p, pm) in profiles.items():
        L.append(f"- {k}: " + " ".join(f"{v:+.0f}" for v in p))
        L.append(f"  {'':{len(k)}}  " + " ".join(f"{v:+.0f}" for v in pm))
    with open(os.path.join(a.out, "diagnosis.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See '{os.path.join(a.out, 'diagnosis.md')}'.")


if __name__ == "__main__":
    main()

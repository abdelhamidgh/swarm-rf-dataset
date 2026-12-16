"""
diagnose_amplitude.py

NOTE (review of PR 28, 16 Dec): the "rare value near zero" seen here is one of the real
receivers' FIXED missing codes, which span their whole range (counted in the raw files), not
a property of the boxes near zero. The uneven boxes are therefore experimental and off by
default in noise_model.fit_noise, and the converter's codes belong to the 12-bit rounding step
(realism.receiver.quantize). This script is kept as a record of the diagnosis.

Why can a classifier tell real quiet noise from fitted noise by its amplitude shape?
Real noise has flatter tails than the model's: the excess kurtosis of its I samples is
below 0 on most recordings (down to about -0.9), the model's is about 0. This script
tests the possible causes one by one, on clean unseen quiet time (band signals and
other radios' packets cut out, as in the fit), for real noise and for the model's noise
of the same lengths and power:

  1. as measured        - kurtosis of I over all stretches (what the fit report shows)
  2. per stretch        - median kurtosis inside each stretch: level differences between
                          stretches no longer count
  3. without wobble     - each 0.06 ms window scaled to the same power first
  4. steady tones       - narrow spectral lines are found (4096-bin spectrum) and checked
                          for steadiness: a steady tone has an almost constant magnitude
                          from frame to frame (spread well below 0.52, the value for
                          random noise). Then the lines are notched out and the kurtosis
                          measured again. A pure tone has kurtosis -1.5, so steady lines
                          pull the kurtosis below 0.
  5. where in the band  - kurtosis of 16 sub-bands of 3.75 MHz each: a tone or another
                          non-random signal shows up as a sub-band far from 0
  6. clipping           - share of samples at the largest I value (a clipping converter
                          piles samples up there)

Run from the src folder:
    python ../scripts/diagnose_amplitude.py --models noise_model_v3 --out noise_validation_v3 --skip-ms 600
Results: amplitude_diagnosis.md, amplitude_diagnosis.csv, amplitude_lines.csv,
amplitude_subbands.png in the --out folder.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.io import load_conditioned, read_catalog                          # noqa: E402
from swarmrf.noise_model import (FittedNoise, model_file_name, quiet_segments,  # noqa: E402
                                 recording_model_names, clean_like_fit)

NFFT = 4096          # line search resolution (14.6 kHz at 60 MS/s)
N_SUB = 16           # sub-bands for step 5
LINE_DB = 10.0       # a line stands this far above the local floor
NOISE_CV = 0.52      # frame-to-frame magnitude spread of random noise (Rayleigh)


def unseen_quiet(iq, mask, fs, skip_ms):
    out, total, cap = [], 0, int(skip_ms * 1e-3 * fs)
    for s, e in quiet_segments(mask, fs):
        if total < cap:
            total += e - s
            continue
        out.append(np.array(iq[s:e], dtype=np.complex64))
    return out


def capped(pieces, n_max):
    out, total = [], 0
    for p in pieces:
        if total >= n_max:
            break
        out.append(p[:n_max - total])
        total += len(out[-1])
    return out


def kurt(x):
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    v = np.mean(x * x)
    return float(np.mean(x ** 4) / v ** 2 - 3.0) if v > 0 else np.nan


def centred(pieces):
    return [np.asarray(p, dtype=np.complex128) - np.mean(p) for p in pieces]


def k_pooled(pieces):
    return kurt(np.concatenate([p.real for p in centred(pieces)]))


def k_per_stretch(pieces, min_len=4096):
    v = [kurt(p.real) for p in centred(pieces) if len(p) >= min_len]
    return float(np.median(v)) if v else np.nan


def k_no_wobble(pieces, win):
    out = []
    for p in centred(pieces):
        n = len(p) // win
        if n == 0:
            continue
        x = p[:n * win].reshape(n, win)
        x = x / np.sqrt(np.mean(np.abs(x) ** 2, axis=1, keepdims=True) + 1e-30)
        out.append(x.ravel())
    return kurt(np.concatenate(out).real) if out else np.nan


def frames(pieces, nfft=NFFT):
    """Windowed FFT frames of all pieces, (n_frames, nfft), fftshift order."""
    w = np.hanning(nfft)
    out = []
    for p in centred(pieces):
        n = len(p) // nfft
        if n:
            out.append(np.fft.fftshift(np.fft.fft(p[:n * nfft].reshape(n, nfft) * w, axis=1), axes=1))
    return np.concatenate(out) if out else None


def find_lines(F, fs):
    """Narrow lines in the average spectrum: freq, height above the local floor, share of
    the total power, and frame-to-frame magnitude spread (steadiness)."""
    from scipy.ndimage import median_filter
    P = np.mean(np.abs(F) ** 2, axis=0)
    floor = median_filter(P, size=65, mode="nearest") + 1e-30
    h = 10 * np.log10(P / floor)
    f = np.fft.fftshift(np.fft.fftfreq(F.shape[1], 1 / fs))
    cand = np.flatnonzero((h > LINE_DB) & (np.abs(f) > 30e3))       # 0 Hz has its own model part
    lines, used = [], np.zeros(len(P), bool)
    for k in cand[np.argsort(-h[cand])]:
        if used[max(0, k - 2):k + 3].any():
            continue
        used[max(0, k - 2):k + 3] = True
        mag = np.abs(F[:, k])
        lines.append({"freq_mhz": f[k] / 1e6, "bin": int(k), "height_db": float(h[k]),
                      "power_share": float(P[max(0, k - 1):k + 2].sum() / P.sum()),
                      "steadiness_cv": float(mag.std() / (mag.mean() + 1e-30))})
    return lines


def notch(pieces, lines, fs, half_width_hz=None):
    """The pieces with narrow bands around each line set to zero (per piece, in its own FFT)."""
    if not lines:
        return centred(pieces)
    half = half_width_hz if half_width_hz is not None else 1.5 * fs / NFFT
    out = []
    for p in centred(pieces):
        X = np.fft.fft(p)
        f = np.fft.fftfreq(len(p), 1 / fs)
        for ln in lines:
            X[np.abs(f - ln["freq_mhz"] * 1e6) <= half] = 0
        out.append(np.fft.ifft(X))
    return out


def subband_kurtosis(pieces, fs):
    """Kurtosis of the real part of each of N_SUB equal sub-bands (0 Hz bin left out)."""
    edges = np.linspace(-fs / 2, fs / 2, N_SUB + 1)
    acc = [[] for _ in range(N_SUB)]
    for p in centred(pieces):
        if len(p) < 4096:
            continue
        X = np.fft.fft(p)
        f = np.fft.fftfreq(len(p), 1 / fs)
        for b in range(N_SUB):
            sel = (f >= edges[b]) & (f < edges[b + 1]) & (np.abs(f) > 30e3)
            acc[b].append(np.fft.ifft(np.where(sel, X, 0)).real)
    centres = (edges[:-1] + edges[1:]) / 2 / 1e6
    return centres, [kurt(np.concatenate(a)) if a else np.nan for a in acc]


def clipping_share(pieces):
    i = np.concatenate([np.asarray(p).real for p in pieces])
    m = np.max(np.abs(i))
    return float(np.mean(np.abs(i) >= m * (1 - 1e-6))) if m > 0 else np.nan


def main(argv=None):
    ap = argparse.ArgumentParser(description="Diagnose the amplitude shape of real vs fitted noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0, help="quiet time the fit read; skipped here")
    ap.add_argument("--max-ms", type=float, default=150.0, help="clean unseen quiet time used per recording")
    ap.add_argument("--only", nargs="*", default=None, help="recording names to check (default: all)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    rows, line_rows, subs = [], [], {}
    for name, (_, r) in zip(recording_model_names(cat), cat.iterrows()):
        if a.only and name not in a.only:
            continue
        mpath = os.path.join(a.models, model_file_name(name))
        if not os.path.exists(mpath):
            print(f"  {name}: no model, skipped")
            continue
        model = FittedNoise.load(mpath)
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        raw = unseen_quiet(iq, mask, fs, a.skip_ms)
        del iq, mask
        clean, _, _, _ = clean_like_fit(raw, fs, model)          # cleaned as this model was fitted
        del raw
        clean = capped([p for p in clean if len(p) >= NFFT], int(a.max_ms * 1e-3 * fs))
        if sum(map(len, clean)) < 20 * NFFT:
            print(f"  {name}: too little clean unseen quiet time, skipped")
            continue
        gen = [model.generate_finished(len(p), float(np.mean(np.abs(p) ** 2)), rng, fs=fs) for p in clean]
        win = max(1, int(round(model.wobble_ms * 1e-3 * fs)))
        Fr, Fg = frames(clean), frames(gen)
        lines = find_lines(Fr, fs)
        steady = [ln for ln in lines if ln["steadiness_cv"] < 0.35]
        gen_lines = find_lines(Fg, fs)
        for ln in lines:
            line_rows.append({"recording": name, **{k: v for k, v in ln.items() if k != "bin"},
                              "steady_tone": ln["steadiness_cv"] < 0.35})
        real_notched, gen_notched = notch(clean, lines, fs), notch(gen, lines, fs)
        c, k_sub_r = subband_kurtosis(clean, fs)
        _, k_sub_g = subband_kurtosis(gen, fs)
        subs[name] = (c, k_sub_r, k_sub_g)
        worst = int(np.nanargmin(k_sub_r))
        row = {"recording": name, "drone": r["drone_model"],
               "clean_ms": round(sum(map(len, clean)) / fs * 1e3, 1), "stretches": len(clean),
               "k_real": k_pooled(clean), "k_model": k_pooled(gen),
               "k_real_per_stretch": k_per_stretch(clean), "k_model_per_stretch": k_per_stretch(gen),
               "k_real_no_wobble": k_no_wobble(clean, win), "k_model_no_wobble": k_no_wobble(gen, win),
               "lines": len(lines), "steady_lines": len(steady),
               "lines_power_share": float(sum(ln["power_share"] for ln in lines)),
               "steady_power_share": float(sum(ln["power_share"] for ln in steady)),
               "model_lines": len(gen_lines),
               "model_line_cv_median": (float(np.median([g["steadiness_cv"] for g in gen_lines]))
                                        if gen_lines else np.nan),
               "k_real_lines_notched": k_pooled(real_notched), "k_model_lines_notched": k_pooled(gen_notched),
               "subband_min_k_real": float(k_sub_r[worst]), "subband_min_at_mhz": float(c[worst]),
               "subband_k_model_there": float(k_sub_g[worst]),
               "subband_k_real_median": float(np.nanmedian(k_sub_r)),
               "subband_k_model_median": float(np.nanmedian(k_sub_g)),
               "clip_share_real": clipping_share(clean), "clip_share_model": clipping_share(gen)}
        rows.append(row)
        print(f"  {name}: kurtosis real {row['k_real']:+.3f} / model {row['k_model']:+.3f}; "
              f"{len(lines)} line(s), {len(steady)} steady; lines notched: real {row['k_real_lines_notched']:+.3f}; "
              f"lowest sub-band {row['subband_min_k_real']:+.2f} at {row['subband_min_at_mhz']:+.1f} MHz")

    if not rows:
        raise SystemExit("no recording could be checked")
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.out, "amplitude_diagnosis.csv"), index=False)
    pd.DataFrame(line_rows).to_csv(os.path.join(a.out, "amplitude_lines.csv"), index=False)

    _plot(subs, os.path.join(a.out, "amplitude_subbands.png"))
    _report(df, pd.DataFrame(line_rows), a, os.path.join(a.out, "amplitude_diagnosis.md"))
    print(f"\nDone. See '{os.path.basename(os.path.normpath(a.out))}/amplitude_diagnosis.md'.")


def _plot(subs, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = len(subs)
    cols = 4
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 2.6 * rows), squeeze=False, sharey=True)
    for ax, (name, (c, kr, kg)) in zip(axes.ravel(), subs.items()):
        ax.axhline(0, color="0.7", lw=0.8)
        ax.plot(c, kr, "o-", ms=3, label="real")
        ax.plot(c, kg, "s--", ms=3, label="model")
        ax.set_title(name, fontsize=9)
        ax.set_xlabel("sub-band centre (MHz)", fontsize=8)
    for ax in axes.ravel()[n:]:
        ax.axis("off")
    axes[0, 0].set_ylabel("excess kurtosis of I")
    axes[0, 0].legend(fontsize=7)
    fig.suptitle("Amplitude shape by sub-band (0 = random noise; a steady tone pulls towards -1.5)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def _report(df, lines, a, path):
    f = lambda v: "-" if pd.isna(v) else f"{v:+.2f}"
    L = ["# Amplitude shape: real vs fitted noise", "",
         f"Clean unseen quiet time (after the first {a.skip_ms:g} ms of quiet time; band signals and other "
         f"radios' packets cut out as in the fit), up to {a.max_ms:g} ms per recording. Excess kurtosis of the I "
         "samples: 0 for random (Gaussian) noise, below 0 for flatter tails, -1.5 for a pure tone.", "",
         "| recording | real | model | real, per stretch | real, no wobble | lines (steady) | power in lines | "
         "real, lines notched | lowest sub-band (MHz) | clipping share real / model |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in df.itertuples():
        L.append(f"| {r.recording} | {f(r.k_real)} | {f(r.k_model)} | {f(r.k_real_per_stretch)} | "
                 f"{f(r.k_real_no_wobble)} | {r.lines} ({r.steady_lines}) | {100 * r.lines_power_share:.1f}% | "
                 f"{f(r.k_real_lines_notched)} | {f(r.subband_min_k_real)} at {r.subband_min_at_mhz:+.1f} "
                 f"(model {f(r.subband_k_model_there)}) | {r.clip_share_real:.1e} / {r.clip_share_model:.1e} |")
    gap = (df.k_real - df.k_model).abs()
    left = (df.k_real_lines_notched - df.k_model_lines_notched).abs()
    L += ["", "## What explains the difference", ""]
    share = float((1 - left.sum() / gap.sum()) * 100) if gap.sum() > 0 else np.nan
    L.append(f"- Kurtosis gap real - model, summed over recordings: {gap.sum():.2f}; after notching the lines "
             f"in both: {left.sum():.2f} ({share:.0f}% of the gap explained by the lines).")
    L.append(f"- Median sub-band kurtosis: real {df.subband_k_real_median.median():+.2f}, model "
             f"{df.subband_k_model_median.median():+.2f}. If the real value is near 0 while the whole band is "
             "below 0, the flat tails come from a few sub-bands (lines), not from the noise itself.")
    L.append(f"- Per stretch vs as measured: median change {(df.k_real_per_stretch - df.k_real).median():+.2f} "
             "(level differences between stretches); without wobble: "
             f"{(df.k_real_no_wobble - df.k_real).median():+.2f}.")
    L.append(f"- Model lines: median frame-to-frame spread {df.model_line_cv_median.median():.2f} (random noise "
             f"{NOISE_CV}); real steady lines are below 0.35. The model draws its lines as random noise.")
    if len(lines):
        top = lines.sort_values("power_share", ascending=False).groupby("recording").head(3)
        L += ["", "## Strongest lines per recording", "",
              "| recording | MHz | height (dB) | power share | steadiness (0.52 = random) | steady tone |",
              "|---|---|---|---|---|---|"]
        for r in top.sort_values(["recording", "power_share"], ascending=[True, False]).itertuples():
            L.append(f"| {r.recording} | {r.freq_mhz:+.3f} | {r.height_db:.1f} | {100 * r.power_share:.2f}% | "
                     f"{r.steadiness_cv:.2f} | {'yes' if r.steady_tone else 'no'} |")
    L += ["", "Notes:",
          "- 'Lines' are bins of a 4096-bin spectrum (14.6 kHz) at least 10 dB above the local floor; 0 Hz "
          "(+-30 kHz) is left out because the model has its own 0 Hz part.",
          "- Notching sets +-22 kHz around each line to zero in every stretch, for real and model noise alike.",
          "- The clipping share is the share of I samples at the largest I value; far above 1e-6 suggests clipping.",
          "- The picture amplitude_subbands.png shows the kurtosis of each 3.75 MHz sub-band."]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

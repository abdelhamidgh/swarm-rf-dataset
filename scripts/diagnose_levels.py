"""
diagnose_levels.py

NOTE (review of PR 28, 16 Dec): the "rare value near zero" seen here is one of the real
receivers' FIXED missing codes, which span their whole range (counted in the raw files), not
a property of the boxes near zero. The uneven boxes are therefore experimental and off by
default in noise_model.fit_noise, and the converter's codes belong to the 12-bit rounding step
(realism.receiver.quantize). This script is kept as a record of the diagnosis.

The amplitude shape of real quiet noise differs from random (Gaussian) noise in the
whole band but not in any 3.75 MHz sub-band (diagnose_amplitude.py), and the difference
is largest in the recordings with coarse converter steps. So it is a property of the
individual sample values. This script looks at them directly, on clean unseen quiet time:

  - the value grid: the step between neighbouring I (and Q) values, found from the data
  - how often each grid value occurs, compared with what rounded Gaussian noise of the
    same spread gives: a flattened top, uneven value widths (odd vs even values), missing
    values or heavy tails show up here
  - the kurtosis after averaging 2, 4 and 8 neighbouring samples: if it moves to 0 at
    once, the cause sits on single samples (a converter effect), not in the noise

Run from the src folder:
    python ../scripts/diagnose_levels.py --models noise_model_v3 --out noise_validation_v3 --skip-ms 600
Results: levels_diagnosis.md, levels_diagnosis.csv, levels_histograms.png in the --out folder.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.io import load_conditioned, read_catalog                          # noqa: E402
from swarmrf.noise_model import (FittedNoise, model_file_name,                  # noqa: E402
                                 recording_model_names, clean_like_fit)
from diagnose_amplitude import unseen_quiet, capped, kurt                       # noqa: E402


def grid(v):
    """Step and offset of the value grid of v (0 step: no regular grid found)."""
    u = np.unique(np.round(v.astype(np.float64), 9))
    d = np.diff(u)
    d = d[d > 0]
    if len(d) < 3:
        return 0.0, 0.0
    step = float(np.median(d))
    k = (u - u[0]) / step
    if np.mean(np.abs(k - np.round(k)) < 0.02) < 0.95:         # values not on one regular grid
        return 0.0, 0.0
    return step, float(u[0] - np.round(u[0] / step) * step)


def code_table(v, step, offset, sigma, half=4.0):
    """Observed vs expected share of each grid value within +-half sigma."""
    from scipy.stats import norm
    codes = np.round((v - offset) / step).astype(np.int64)
    lo, hi = int(np.floor(-half * sigma / step)), int(np.ceil(half * sigma / step))
    ks = np.arange(lo, hi + 1)
    obs = np.array([np.mean(codes == k) for k in ks])
    centre = ks * step + offset
    exp = norm.cdf((centre + step / 2) / sigma) - norm.cdf((centre - step / 2) / sigma)
    return ks, centre / sigma, obs, exp


def smoothed_kurtosis(pieces, m):
    out = []
    for p in pieces:
        p = np.asarray(p, dtype=np.complex128) - np.mean(p)
        n = len(p) // m
        if n:
            out.append(p[:n * m].reshape(n, m).mean(axis=1).real)
    return kurt(np.concatenate(out)) if out else np.nan


def main(argv=None):
    ap = argparse.ArgumentParser(description="Look at the converter values of real vs fitted noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0, help="quiet time the fit read; skipped here")
    ap.add_argument("--max-ms", type=float, default=150.0, help="clean unseen quiet time used per recording")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    rows, hists = [], {}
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
        clean = capped([p for p in clean if len(p) >= 4096], int(a.max_ms * 1e-3 * fs))
        if sum(map(len, clean)) < 100_000:
            print(f"  {name}: too little clean unseen quiet time, skipped")
            continue
        gen = [model.generate_finished(len(p), float(np.mean(np.abs(p) ** 2)), rng, fs=fs) for p in clean]
        row = {"recording": name, "drone": r["drone_model"]}
        for label, pieces in (("real", clean), ("model", gen)):
            i = np.concatenate([np.asarray(p).real for p in pieces]).astype(np.float64)
            q = np.concatenate([np.asarray(p).imag for p in pieces]).astype(np.float64)
            sigma = float(np.std(i))
            step, off = grid(i)
            row[f"{label}_kurtosis_i"] = kurt(i)
            row[f"{label}_kurtosis_q"] = kurt(q)
            row[f"{label}_step_over_sigma"] = step / sigma if step else 0.0
            for m in (2, 4, 8):
                row[f"{label}_kurtosis_avg{m}"] = smoothed_kurtosis(pieces, m)
            if step:
                ks, z, obs, exp = code_table(i, step, off, sigma)
                row[f"{label}_values_used_within_3sigma"] = int(np.sum((obs > 0) & (np.abs(z) <= 3)))
                row[f"{label}_missing_within_2sigma"] = int(np.sum((obs == 0) & (np.abs(z) <= 2)))
                even, odd = obs[ks % 2 == 0].sum(), obs[ks % 2 == 1].sum()
                e_even, e_odd = exp[ks % 2 == 0].sum(), exp[ks % 2 == 1].sum()
                row[f"{label}_even_odd_ratio_vs_expected"] = float((even / odd) / (e_even / e_odd)) if odd and e_odd else np.nan
                near0 = np.abs(z) <= 0.5
                row[f"{label}_centre_obs_over_exp"] = float(obs[near0].sum() / exp[near0].sum())
                for lo_, hi_, tag in ((1.0, 2.0, "shoulder_1_2sigma"), (2.5, 4.0, "tail_2p5_4sigma")):
                    sel = (np.abs(z) >= lo_) & (np.abs(z) <= hi_)
                    row[f"{label}_{tag}_obs_over_exp"] = float(obs[sel].sum() / exp[sel].sum()) if exp[sel].sum() else np.nan
                hists[(name, label)] = (z, obs, exp)
        rows.append(row)
        print(f"  {name}: kurtosis real {row['real_kurtosis_i']:+.2f} -> after averaging 2/4/8 samples "
              f"{row['real_kurtosis_avg2']:+.2f} / {row['real_kurtosis_avg4']:+.2f} / {row['real_kurtosis_avg8']:+.2f}; "
              f"step {row['real_step_over_sigma']:.2f} sigma")

    if not rows:
        raise SystemExit("no recording could be checked")
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.out, "levels_diagnosis.csv"), index=False)
    _plot(hists, [r["recording"] for r in rows], os.path.join(a.out, "levels_histograms.png"))
    _report(df, a, os.path.join(a.out, "levels_diagnosis.md"))
    print(f"\nDone. See '{os.path.basename(os.path.normpath(a.out))}/levels_diagnosis.md'.")


def _plot(hists, names, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = 4
    rows = int(np.ceil(len(names) / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 2.8 * rows), squeeze=False)
    for ax, name in zip(axes.ravel(), names):
        if (name, "real") not in hists:
            ax.set_title(f"{name}: no regular grid", fontsize=9)
            ax.axis("off")
            continue
        z, obs, exp = hists[(name, "real")]
        ax.semilogy(z, np.where(obs > 0, obs, np.nan), "o", ms=3, label="real")
        ax.semilogy(z, exp, "-", lw=1, label="rounded Gaussian")
        if (name, "model") in hists:
            zm, om, _ = hists[(name, "model")]
            ax.semilogy(zm, np.where(om > 0, om, np.nan), "x", ms=3, label="model")
        ax.set_title(name, fontsize=9)
        ax.set_xlabel("I value / sigma", fontsize=8)
    for ax in axes.ravel()[len(names):]:
        ax.axis("off")
    axes[0, 0].set_ylabel("share of samples")
    if axes[0, 0].get_legend_handles_labels()[0]:
        axes[0, 0].legend(fontsize=7)
    fig.suptitle("How often each converter value occurs (real noise, model noise, and rounded Gaussian noise)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def _report(df, a, path):
    f = lambda v, d=2: "-" if pd.isna(v) else f"{v:+.{d}f}"
    g = lambda v: "-" if pd.isna(v) else f"{v:.2f}"
    L = ["# Converter values: real vs fitted noise", "",
         f"Clean unseen quiet time (after the first {a.skip_ms:g} ms of quiet time; band signals and other "
         f"radios' packets cut out), up to {a.max_ms:g} ms per recording. 'obs/exp' compares how often the real "
         "values occur with rounded Gaussian noise of the same spread (1.00 = as expected).", "",
         "| recording | step (sigma) | kurtosis I / Q | after averaging 2 / 4 / 8 samples | centre obs/exp | "
         "1-2 sigma obs/exp | 2.5-4 sigma obs/exp | even/odd values vs expected | missing values within 2 sigma |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in df.itertuples():
        L.append(f"| {r.recording} | {g(r.real_step_over_sigma)} | {f(r.real_kurtosis_i)} / {f(r.real_kurtosis_q)} | "
                 f"{f(r.real_kurtosis_avg2)} / {f(r.real_kurtosis_avg4)} / {f(r.real_kurtosis_avg8)} | "
                 f"{g(getattr(r, 'real_centre_obs_over_exp', np.nan))} | "
                 f"{g(getattr(r, 'real_shoulder_1_2sigma_obs_over_exp', np.nan))} | "
                 f"{g(getattr(r, 'real_tail_2p5_4sigma_obs_over_exp', np.nan))} | "
                 f"{g(getattr(r, 'real_even_odd_ratio_vs_expected', np.nan))} | "
                 f"{'-' if pd.isna(getattr(r, 'real_missing_within_2sigma', np.nan)) else int(r.real_missing_within_2sigma)} |")
    L += ["", "Model noise, for comparison: kurtosis "
          + ", ".join(f"{r.recording} {f(r.model_kurtosis_i)}" for r in df.itertuples()) + ".", "",
          "How to read it:",
          "- Kurtosis that falls steadily towards 0 as more neighbouring samples are averaged: the cause sits on "
          "single samples (the converter or something applied per sample), not in the noise itself. Coloured "
          "noise makes neighbours alike, so it does not fall to 0 at once.",
          "- Centre below 1 and shoulders above 1 (with thin tails): a flattened top, as from values squeezed "
          "towards the middle or a limiter.",
          "- Even/odd far from 1: neighbouring converter values have unequal widths (uneven steps).",
          "- Missing values: the converter (or a later scaling) never produces some values.",
          "- See levels_histograms.png for the full shape."]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

"""
diagnose_wobble.py

Why does a recording's fitted noise fail the wobble check (for example INS_0010_02)?
The model's wobble draws an independent power level for every 0.06 ms window, so it
has no memory. This script measures, for real quiet noise and for the model's noise
of the same lengths and power:

  1. fast wobble      - spread of the window power inside a quiet stretch (what the
                        held-out check compares)
  2. memory           - correlation of the window power with itself 1, 2, 5, 10 and 20
                        windows later (slow drifts show up as high values at long lags)
  3. jumps            - share of windows more than 2 dB above / below the stretch median,
                        and the kurtosis of the log power (rare big jumps)
  4. level changes    - spread of the mean level between quiet stretches, and how often
                        a stretch's second half differs from its first half by > 1 dB
  5. leftover packets - the same measures after a stricter packet cut (0.5 dB instead of
                        1 dB): if the real wobble shrinks a lot, weak packets were left in

Uses the unseen quiet time (after the first --skip-ms, which the fit used).

Run from the src folder:
    python ../scripts/diagnose_wobble.py                       # all recordings
    python ../scripts/diagnose_wobble.py --only INS_0010_02 INS_0010_03 MA1_0010_00
Results: noise_validation/wobble_diagnosis.md, wobble_diagnosis.csv, wobble_*.png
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
                                 recording_model_names, remove_events, remove_band_signals, clean_like_fit)

LAGS = [1, 2, 5, 10, 20]


def unseen_quiet(iq, mask, fs, skip_ms):
    out, total, cap = [], 0, int(skip_ms * 1e-3 * fs)
    for s, e in quiet_segments(mask, fs):
        if total < cap:
            total += e - s
            continue
        out.append(np.array(iq[s:e], dtype=np.complex64))
    return out


def window_power(seg, win):
    n = len(seg) // win
    return np.mean(np.abs(seg[:n * win].astype(np.complex128)).reshape(n, win) ** 2, axis=1)


def measures(pieces, win, min_windows=20):
    """Wobble measures over pieces with at least `min_windows` windows."""
    from scipy.stats import kurtosis
    cvs, levels, halves, logs, above, below = [], [], [], [], 0, 0
    ac = {k: [] for k in LAGS}
    count = 0
    for seg in pieces:
        wp = window_power(seg, win)
        if len(wp) < min_windows:
            continue
        levels.append(10 * np.log10(wp.mean()))
        cvs.append(wp.std() / wp.mean())
        h = len(wp) // 2
        halves.append(abs(10 * np.log10(np.median(wp[h:]) / np.median(wp[:h]))))
        lp = 10 * np.log10(wp / np.median(wp))
        logs.append(lp - lp.mean())
        above += int(np.sum(lp > 2))
        below += int(np.sum(lp < -2))
        count += len(lp)
        z = lp - lp.mean()
        var = np.mean(z * z)
        for k in LAGS:
            if len(z) > k + 10 and var > 0:
                ac[k].append(np.mean(z[:-k] * z[k:]) / var)
    if not cvs:
        return None
    lp_all = np.concatenate(logs)
    out = {"stretches": len(cvs),
           "cv_median": float(np.median(cvs)), "cv_p90": float(np.percentile(cvs, 90)),
           "share_above_2db": above / count, "share_below_2db": below / count,
           "logpower_kurtosis": float(kurtosis(lp_all)),
           "level_spread_db": float(np.std(levels)),
           "share_halves_differ_1db": float(np.mean(np.array(halves) > 1.0))}
    for k in LAGS:
        out[f"memory_lag{k}"] = float(np.mean(ac[k])) if ac[k] else np.nan
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Diagnose the wobble of real vs fitted noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0)
    ap.add_argument("--only", nargs="*", default=None, help="recording names to check (default: all)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    rows, curves = [], {}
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
        win = max(1, int(round(model.wobble_ms * 1e-3 * fs)))
        raw = unseen_quiet(iq, mask, fs, a.skip_ms)
        del iq, mask
        clean, _, _, ev = clean_like_fit(raw, fs, model)         # cleaned as this model was fitted
        info = model.info or {}
        no_band = (remove_band_signals(raw, fs, above_db=float(info.get("band_db", 3.0)))[0]
                   if info.get("band_cut", True) else raw)
        strict, ev2 = remove_events(no_band, fs, threshold_db=0.5)   # a stricter packet cut
        chopped = measures(clean, win) is None          # the 1 dB rule left no long piece
        base = raw if chopped else clean
        gen = [model.generate_finished(len(p), float(np.mean(np.abs(p) ** 2)), rng, fs=fs) for p in base]
        res = {"real": measures(clean, win), "model": measures(gen, win),
               "real_strict_cut": measures(strict, win), "real_no_cut": measures(raw, win)}
        if res["real_no_cut"] is None or res["model"] is None:
            print(f"  {name}: too little unseen quiet time, skipped")
            continue
        if chopped:
            print(f"  {name}: the 1 dB packet rule cut {100 * ev['removed_fraction']:.0f}% of the quiet time and left "
                  f"no long piece: compared without the cut")
            res["real"] = res["real_no_cut"]
            clean = raw
        for kind, m in res.items():
            if m is None:
                continue
            rows.append({"recording": name, "drone": r["drone_model"], "noise": kind,
                         "cut_share_pct": (0.0 if kind == "real_no_cut" else
                                           round(100 * (ev2 if kind == "real_strict_cut" else ev)["removed_fraction"], 1)),
                         **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}})
        curves[name] = (res["real"], res["model"], res["real_strict_cut"], res["real_no_cut"])
        # one picture per recording: a real stretch and a model stretch of the same length
        long_real = max(clean, key=len)
        long_gen = model.generate_finished(len(long_real), float(np.mean(np.abs(long_real) ** 2)), rng, fs=fs)
        curves[name] += (window_power(long_real, win), window_power(long_gen, win), win / fs * 1e3)
        print(f"  {name}: fast wobble real {res['real']['cv_median']:.3f} / model {res['model']['cv_median']:.3f}; "
              f"memory at 10 windows real {res['real']['memory_lag10']:.2f} / model {res['model']['memory_lag10']:.2f}; "
              f"stricter cut {res['real_strict_cut']['cv_median'] if res['real_strict_cut'] else float('nan'):.3f}")

    if not rows:
        raise SystemExit("Nothing measured.")
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(a.out, "wobble_diagnosis.csv"), index=False)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    for name, (real, mod, strict, nocut, wr, wg, wms) in curves.items():
        fig, ax = plt.subplots(1, 2, figsize=(9, 3), gridspec_kw={"width_ratios": [2, 1]})
        t = np.arange(len(wr)) * wms
        ax[0].plot(t, 10 * np.log10(wr / np.median(wr)), lw=0.7, color="k", label="real")
        ax[0].plot(t, 10 * np.log10(wg / np.median(wg)) - 6, lw=0.7, color="#55A868", label="model (shifted down 6 dB)")
        ax[0].set_xlabel("time in the longest unseen quiet stretch (ms)")
        ax[0].set_ylabel("window power vs median (dB)")
        ax[0].legend(fontsize=7, frameon=False)
        ax[1].plot(LAGS, [real[f"memory_lag{k}"] for k in LAGS], "o-k", ms=3, label="real")
        ax[1].plot(LAGS, [mod[f"memory_lag{k}"] for k in LAGS], "o-", color="#55A868", ms=3, label="model")
        if strict:
            ax[1].plot(LAGS, [strict[f"memory_lag{k}"] for k in LAGS], "o--", color="#999999", ms=3,
                       label="real, stricter packet cut")
        if nocut:
            ax[1].plot(LAGS, [nocut[f"memory_lag{k}"] for k in LAGS], "o:", color="#C44E52", ms=3,
                       label="real, no packet cut")
        ax[1].set_xscale("log")
        ax[1].set_xticks(LAGS)
        ax[1].set_xticklabels(LAGS)
        ax[1].set_xlabel("windows later (0.06 ms each)")
        ax[1].set_ylabel("memory (correlation)")
        ax[1].legend(fontsize=6.5, frameon=False)
        fig.suptitle(f"{name}: wobble of real vs model noise", fontsize=9, x=0.01, ha="left")
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, f"wobble_{name}.png"), dpi=150)
        plt.close(fig)

    L = ["# Wobble diagnosis: real vs fitted noise", "",
         f"Unseen quiet time (after the first {a.skip_ms:g} ms of each recording), band signals and other "
         "radios' packets cut out as in the fit (with the settings stored in the model file). 'Model' is the fitted model's noise with the same stretch lengths and "
         "power. 'Stricter cut' uses a 0.5 dB packet rule on the real noise; 'no cut' keeps everything "
         "(packets and slow drifts included).", "",
         "| Recording | Noise | Fast wobble (median / 90%) | Memory at 1, 5, 20 windows | >2 dB up / down | "
         "Kurtosis of log power | Level spread between stretches | Halves differ >1 dB | Time cut |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.recording} | {r.noise} | {r.cv_median:.3f} / {r.cv_p90:.3f} | {r.memory_lag1:.2f}, "
                 f"{r.memory_lag5:.2f}, {r.memory_lag20:.2f} | {100 * r.share_above_2db:.1f}% / "
                 f"{100 * r.share_below_2db:.1f}% | {r.logpower_kurtosis:+.2f} | {r.level_spread_db:.2f} dB | "
                 f"{100 * r.share_halves_differ_1db:.0f}% | {r.cut_share_pct:g}% |")
    L += ["", "## How to read it", "",
          "- **Memory:** the model has none (about 0 after 1 window). If the real noise stays high around 0.2 "
          "or more at 5 to 20 windows, its level drifts slowly: the fix is a wobble with memory.",
          "- **Stricter cut:** if the real fast wobble drops close to the model's with the 0.5 dB rule, weak "
          "packets were left in: the fix is a stricter packet cut (those packets belong to the interference layer).",
          "- **Up / down and kurtosis:** many more windows above +2 dB than below, or a high kurtosis, means "
          "rare upward jumps (packets or spikes); a symmetric excess means a wider wobble.",
          "- **No cut:** the 1 dB packet rule also chops a slowly drifting level into short pieces. If the "
          "memory is much higher with no cut than with the cut, and the 'time cut' share is large, the cut is "
          "removing drift, not only packets.",
          "- **Level spread and halves:** large values mean the level changes between or within stretches "
          "(gain changes or drift); the model draws one level per example.",
          "", "Pictures: wobble_<recording>.png (a real stretch and a model stretch; memory curves)."]
    with open(os.path.join(a.out, "wobble_diagnosis.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See '{os.path.join(a.out, 'wobble_diagnosis.md')}' and the wobble_*.png pictures.")


if __name__ == "__main__":
    main()

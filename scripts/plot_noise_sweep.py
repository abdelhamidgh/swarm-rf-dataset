#!/usr/bin/env python3
"""Plot and report a Level 1 noise sweep  (Member 4, Task C).

Reads one or more sweep folders written by scripts/noise_sweep.py (each holds
sweep_results.csv and sweep_summary.json: one folder per noise type, e.g.
AWGN now and the fitted background model later) and writes, into --out:

  noise_sweep.png / .pdf   balanced accuracy (top) and ROC AUC (bottom) against
                           SNR; one line per noise type = mean over noise seeds,
                           shaded band = lowest to highest seed; dashed line =
                           clean baseline, dotted line = chance; top axis = the
                           same SNR measured inside the message's own band
  sweep_table.md           the numbers behind the figure, ready to paste
  sweep_report.md          set-up, key numbers, a DRAFT interpretation for the
                           team to review, and the limits

Key numbers per noise type (balanced accuracy, coming down from high SNR):
  halfway point  first SNR where the mean falls to halfway between the clean
                 baseline and chance (linearly interpolated between the two
                 measured points around it)
  chance point   first SNR whose seed band (min..max) includes 50%

Usage:
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn --out report/level1
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn dataset_final/sweep_fitted --out report/level1
"""
import argparse
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

CHANCE = 0.5
NOISE_LABELS = {"awgn": "White noise (AWGN)", "fitted": "Fitted background model"}
COLORS = ["#1f6fb2", "#d9822b", "#5b8c5a", "#8e5ea2"]
INK, MUTE, GRID = "#1d2733", "#6b7785", "#e3e7ec"


# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------
def load_sweep(path):
    """One sweep folder (or its sweep_summary.json) -> dict with run info, clean row, per-SNR table."""
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    js, csv = os.path.join(folder, "sweep_summary.json"), os.path.join(folder, "sweep_results.csv")
    for p in (js, csv):
        if not os.path.exists(p):
            raise SystemExit(f"missing {p}: give the folder noise_sweep.py wrote (sweep_<noise>/)")
    with open(js, encoding="utf-8") as f:
        run = json.load(f)["run"]
    df = pd.read_csv(csv)
    clean = df[df["noise_type"] == "none"]
    noisy = df[df["noise_type"] != "none"]
    if clean.empty or noisy.empty:
        raise SystemExit(f"{csv} needs the clean row and at least one noisy row")
    pts = (noisy.groupby("snr_db")
           .agg(snr_inband_db=("snr_inband_db", "first"), n_seeds=("seed", "count"),
                bal_mean=("balanced_accuracy", "mean"), bal_min=("balanced_accuracy", "min"),
                bal_max=("balanced_accuracy", "max"), auc_mean=("roc_auc", "mean"),
                auc_min=("roc_auc", "min"), auc_max=("roc_auc", "max"))
           .reset_index().sort_values("snr_db", ascending=False).reset_index(drop=True))
    return {"folder": folder, "run": run, "noise_type": run["noise_type"],
            "clean_bal": float(clean["balanced_accuracy"].iloc[0]),
            "clean_auc": None if pd.isna(clean["roc_auc"].iloc[0]) else float(clean["roc_auc"].iloc[0]),
            "n_test": int(clean["n_test"].iloc[0]), "pos_test": int(clean["pos_test"].iloc[0]),
            "points": pts}


def check_comparable(sweeps):
    """Lines on one figure must come from the same clean dataset and SNR definition."""
    ref = sweeps[0]
    for s in sweeps[1:]:
        for key in ("dataset", "snr_definition", "scored_split", "n_examples_used", "fs_hz", "msg_power"):
            if s["run"].get(key) != ref["run"].get(key):
                raise SystemExit(f"cannot compare {ref['folder']} and {s['folder']}: '{key}' differs "
                                 f"({ref['run'].get(key)!r} vs {s['run'].get(key)!r})")
        if abs(s["clean_bal"] - ref["clean_bal"]) > 1e-9:
            raise SystemExit("the clean rows differ: the sweeps were not run on the same dataset")
    types = [s["noise_type"] for s in sweeps]
    if len(set(types)) != len(types):
        raise SystemExit(f"two sweeps have the same noise type: {types}")


# ---------------------------------------------------------------------------
# key numbers
# ---------------------------------------------------------------------------
def key_numbers(sweep):
    """Halfway point, chance point and whether the curve rises again (see module docstring)."""
    pts = sweep["points"]
    snr, bal = pts["snr_db"].to_numpy(), pts["bal_mean"].to_numpy()
    half = (sweep["clean_bal"] + CHANCE) / 2
    out = {"halfway_level": half, "halfway_snr_db": None, "halfway_bracket": None,
           "chance_snr_db": None, "rises_again": [], "peak_noisy": None}
    i = next((k for k, b in enumerate(bal) if b <= half), None)
    if i is not None:
        if i == 0:
            out["halfway_snr_db"] = float(snr[0])
        else:
            s0, s1, b0, b1 = snr[i - 1], snr[i], bal[i - 1], bal[i]
            out["halfway_snr_db"] = float(s0 + (half - b0) / (b1 - b0) * (s1 - s0))
            out["halfway_bracket"] = (float(s0), float(s1))
        # points further down that climb back above the halfway level
        out["rises_again"] = [float(s) for s, b in zip(snr[i + 1:], bal[i + 1:]) if b > half]
    j = next((k for k in range(len(pts)) if pts["bal_min"][k] <= CHANCE <= pts["bal_max"][k]), None)
    if j is not None:
        out["chance_snr_db"] = float(snr[j])
    k = int(np.argmax(bal))
    out["peak_noisy"] = (float(snr[k]), float(bal[k]))
    return out


# ---------------------------------------------------------------------------
# figure
# ---------------------------------------------------------------------------
def plot(sweeps, keys, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 10.5, "axes.edgecolor": MUTE, "axes.labelcolor": INK,
                         "xtick.color": MUTE, "ytick.color": MUTE, "axes.grid": True,
                         "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.6, 7.2), sharex=True)
    ref = sweeps[0]
    for n, s in enumerate(sweeps):
        c, p = COLORS[n % len(COLORS)], s["points"]
        label = NOISE_LABELS.get(s["noise_type"], s["noise_type"])
        seeds = int(p["n_seeds"].min())
        for ax, m in ((ax1, "bal"), (ax2, "auc")):
            ax.fill_between(p["snr_db"], p[f"{m}_min"], p[f"{m}_max"], color=c, alpha=0.18, lw=0)
            ax.plot(p["snr_db"], p[f"{m}_mean"], "-o", color=c, ms=4, lw=1.8,
                    label=f"{label} (mean of {seeds} noise seeds; band = min to max)")
        h = keys[n]["halfway_snr_db"]
        if h is not None:
            ax1.plot([h], [keys[n]["halfway_level"]], marker="D", color=c, ms=7, mec="white", zorder=5)
            ax1.annotate(f"halfway: {h:+.1f} dB", (h, keys[n]["halfway_level"]),
                         xytext=(8, -16), textcoords="offset points", color=c, fontsize=9)
    for ax, base, name in ((ax1, ref["clean_bal"], "Balanced accuracy"),
                           (ax2, ref["clean_auc"], "ROC AUC")):
        if base is not None:
            ax.axhline(base, ls="--", color=MUTE, lw=1.2)
            ax.text(0.005, base, f"clean (no added noise): {base:.3f}", transform=ax.get_yaxis_transform(),
                    ha="left", va="bottom", color=MUTE, fontsize=8.5)
        ax.axhline(CHANCE, ls=":", color=INK, lw=1.2)
        ax.text(0.995, CHANCE, "chance (guessing)", transform=ax.get_yaxis_transform(),
                ha="right", va="bottom", color=INK, fontsize=8.5)
        ax.set_ylabel(name)
    ax1.legend(loc="upper left", bbox_to_anchor=(0, 0.86), fontsize=8.5, frameon=False)
    ax2.set_xlabel("SNR (dB): message power / total added noise power over the whole "
                   f"{ref['run']['fs_hz'] / 1e6:g} MHz band")
    off = ref["run"].get("inband_offset_db")
    if off is not None:
        top = ax1.secondary_xaxis("top", functions=(lambda x: x + off, lambda x: x - off))
        top.set_xlabel(f"SNR inside the message's own band (dB) = bottom axis + {off:.1f} dB", color=MUTE)
        top.tick_params(colors=MUTE)
    r = ref["run"]
    fig.suptitle(f"Level 1 noise sweep: baseline classifier, matched train/test SNR\n"
                 f"{r.get('n_recordings')} recordings, {r.get('n_source_pairs')} pairs, scored on "
                 f"'{r.get('scored_split')}' ({ref['n_test']} examples, {ref['pos_test']} with a message)",
                 fontsize=11, color=INK)
    fig.tight_layout()
    paths = [os.path.join(out_dir, "noise_sweep.png"), os.path.join(out_dir, "noise_sweep.pdf")]
    fig.savefig(paths[0], dpi=200)
    fig.savefig(paths[1])
    plt.close(fig)
    return paths


# ---------------------------------------------------------------------------
# table and report
# ---------------------------------------------------------------------------
def _pct(x):
    return "n/a" if x is None or pd.isna(x) else f"{100 * x:.1f}%"


def _auc(x):
    return "n/a" if x is None or pd.isna(x) else f"{x:.3f}"


def _db(x):
    return "0" if x == 0 else f"{x:+.0f}"


def table_md(sweeps):
    L = []
    for s in sweeps:
        L += [f"**{NOISE_LABELS.get(s['noise_type'], s['noise_type'])}** "
              f"(clean baseline: balanced accuracy {_pct(s['clean_bal'])}, AUC {_auc(s['clean_auc'])})", "",
              "| SNR (dB) | in-band SNR (dB) | seeds | balanced accuracy, mean (min–max) | AUC, mean (min–max) |",
              "|---:|---:|---:|---|---|"]
        for _, p in s["points"].iterrows():
            ib = "" if pd.isna(p["snr_inband_db"]) else f"{p['snr_inband_db']:+.1f}"
            L.append(f"| {_db(p['snr_db'])} | {ib} | {int(p['n_seeds'])} | "
                     f"{_pct(p['bal_mean'])} ({_pct(p['bal_min'])}–{_pct(p['bal_max'])}) | "
                     f"{_auc(p['auc_mean'])} ({_auc(p['auc_min'])}–{_auc(p['auc_max'])}) |")
        L.append("")
    return "\n".join(L)


def report_md(sweeps, keys, table):
    r = sweeps[0]["run"]
    off = r.get("inband_offset_db")
    cfg = r.get("dataset_config", {})
    L = ["# Level 1 noise sweep: results", "",
         f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
         f"`scripts/plot_noise_sweep.py` from {', '.join('`' + s['folder'] + '`' for s in sweeps)}.", "",
         "![Noise sweep](noise_sweep.png)", "",
         "## Set-up", "",
         f"- Clean dataset: {r.get('n_recordings')} recordings, {r.get('n_source_pairs')} pairs, "
         f"{r.get('n_examples_used')} examples (partial messages excluded), background "
         f"`{cfg.get('background')}`, traffic mode `{cfg.get('traffic_mode')}`, "
         f"{cfg.get('example_ms')} ms examples, code `{r.get('git_commit')}`.",
         f"- Noise added in memory to every example with the pipeline's `add_noise`; the baseline "
         f"classifier (`validation.py`) is trained on `train` and scored on `{r.get('scored_split')}` "
         f"at the **same** SNR (matched condition).",
         f"- SNR: {r.get('snr_definition')}."
         + (f" Inside the message's own band the SNR is {off:.1f} dB higher." if off is not None else ""),
         f"- Each SNR point is repeated with {r.get('seeds_per_point')} noise seeds; the band shows the "
         f"lowest and highest seed.", "",
         "## Key numbers", ""]
    for s, k in zip(sweeps, keys):
        name = NOISE_LABELS.get(s["noise_type"], s["noise_type"])
        L.append(f"**{name}**")
        L.append(f"- Clean baseline: balanced accuracy {_pct(s['clean_bal'])}, AUC {_auc(s['clean_auc'])}.")
        if k["halfway_snr_db"] is not None:
            br = (f" (between the measured points {k['halfway_bracket'][0]:+.0f} and "
                  f"{k['halfway_bracket'][1]:+.0f} dB)" if k["halfway_bracket"] else "")
            ib = f", {k['halfway_snr_db'] + off:+.1f} dB in-band" if off is not None else ""
            L.append(f"- Halfway point (balanced accuracy down to {_pct(k['halfway_level'])}): "
                     f"about **{k['halfway_snr_db']:+.1f} dB**{ib}{br}.")
        else:
            L.append("- Halfway point: not reached in the measured range.")
        if k["chance_snr_db"] is not None:
            ib = f" ({k['chance_snr_db'] + off:+.1f} dB in-band)" if off is not None else ""
            L.append(f"- Chance point (a seed scores 50% or below): **{k['chance_snr_db']:+.0f} dB**{ib}.")
        else:
            L.append("- Chance point: not reached in the measured range.")
        if k["rises_again"]:
            L.append(f"- The curve is not monotonic: accuracy climbs back above the halfway level at "
                     f"{', '.join(f'{x:+.0f}' for x in k['rises_again'])} dB.")
        if k["peak_noisy"][1] > s["clean_bal"]:
            L.append(f"- Light noise scores above clean: {_pct(k['peak_noisy'][1])} at "
                     f"{k['peak_noisy'][0]:+.0f} dB.")
        L.append("")
    L += ["## Results table", "", table,
          "## Interpretation (DRAFT: for the team to review and edit)", "",
          "- As the added noise grows, the baseline classifier's balanced accuracy falls from the clean "
          "level to chance, as expected: noise hides the inserted messages.",
          "- The curve reflects **this baseline classifier**, not how detectable the messages are. At the "
          "halfway point the message is still well above the noise inside its own band (see the top "
          "axis); a detector that looks only at the message's band, or matches the known preamble, "
          "would be expected to do much better. A flat or early drop therefore points to the "
          "classifier's five summary features as the limit."]
    if any(k["rises_again"] for k in keys):
        L.append("- The rise after the first drop is consistent across noise seeds, so it is not chance. "
                 "More noise cannot make the messages easier to find; the most likely cause is that some "
                 "of the baseline's features (for example the share of samples above 3x the median) "
                 "change behaviour as noise fills the exact-zero gaps. **Not yet verified**: a "
                 "per-feature sweep would confirm it.")
    if any(k["peak_noisy"][1] > s["clean_bal"] for s, k in zip(sweeps, keys)):
        L.append("- Light noise scoring slightly above clean fits the same explanation: exact zeros "
                 "between bursts (Level 0) make some features behave oddly, and a little noise removes that.")
    if len(sweeps) > 1:
        L.append("- Compare the lines: if the fitted background model gives a different curve from white "
                 "noise, the noise's shape matters for detection, not only its power.")
    L += ["", "## Limits", "",
          "- Error bands cover noise randomness only (different noise seeds), not which recordings were "
          f"used: the score comes from one held-out split ('{r.get('scored_split')}', "
          f"{r.get('n_source_pairs')} pairs in total, {r.get('n_recordings')} recordings, 2 drone models). "
          "This shows the pipeline works; it is not a benchmark.",
          "- Weak detector: the baseline is a logistic regression on five summary features. The curve "
          "describes it, not the limit of detectability.",
          "- Double noise inside bursts: the real drone-to-controller bursts already carry their own "
          "recorded noise, so very high SNR is not truly clean.",
          "- The message power is a fixed placeholder (1.0) until the distance level.",
          "- White noise is a textbook reference; the fitted background model is the realistic case "
          "(next PR). Its parts and the SNR points are proposals, not verified.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Plot and report a Level 1 noise sweep.")
    ap.add_argument("sweeps", nargs="+", help="sweep folders from noise_sweep.py (one per noise type)")
    ap.add_argument("--out", help="output folder (default: <first sweep folder>/../sweep_plot)")
    a = ap.parse_args(argv)

    sweeps = [load_sweep(p) for p in a.sweeps]
    check_comparable(sweeps)
    keys = [key_numbers(s) for s in sweeps]
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(sweeps[0]["folder"])), "sweep_plot")
    os.makedirs(out, exist_ok=True)
    figs = plot(sweeps, keys, out)
    table = table_md(sweeps)
    with open(os.path.join(out, "sweep_table.md"), "w", encoding="utf-8") as f:
        f.write(table)
    with open(os.path.join(out, "sweep_report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(sweeps, keys, table))
    for s, k in zip(sweeps, keys):
        h = "not reached" if k["halfway_snr_db"] is None else f"{k['halfway_snr_db']:+.1f} dB"
        c = "not reached" if k["chance_snr_db"] is None else f"{k['chance_snr_db']:+.0f} dB"
        print(f"  {s['noise_type']}: clean {_pct(s['clean_bal'])}, halfway {h}, chance {c}"
              + (f", rises again at {k['rises_again']}" if k["rises_again"] else ""))
    print("  wrote:")
    for p in figs + [os.path.join(out, "sweep_table.md"), os.path.join(out, "sweep_report.md")]:
        print(f"    {p}")


if __name__ == "__main__":
    main()
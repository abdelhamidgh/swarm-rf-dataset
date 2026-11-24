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
  rises again    after the curve has fallen below the halfway level, a lower SNR
                 whose mean is above the highest seed of the lowest point so far
                 (the dip): a real climb back, not a seed-to-seed wiggle

Shortcut control (--control): a sweep of the SAME dataset rebuilt with
`msg_power: 1e-6` (messages nobody can see), run with `noise_sweep.py
--ref-power 1.0` so its noise matches. It is drawn in grey. Whatever the
classifier scores there does not come from the messages; only the gap between
the two lines is the message effect.

The control is judged on its NOISY points only. With `background: zero`
(Level 0) the gaps are exactly zero, so even a 1e-6 message stands out
against them: the control's no-noise row still sees the messages and is not
a valid control (it is reported, marked as such). Verdict, from the control's
average over the valid points:
  near chance               <= 52%
  small residual shortcut   52% .. 55% (55% = validation.py's "near chance" line)
  shortcut                  > 55%

Usage:
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn --out report/level1
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn --control dataset_control/sweep_awgn --out report/level1
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn dataset_final/sweep_fitted \
        --control dataset_control/sweep_awgn dataset_control/sweep_fitted --out report/level1

Each control is matched to the main sweep with the same noise type.
    python scripts/plot_noise_sweep.py dataset_final/sweep_awgn dataset_final/sweep_fitted --out report/level1
"""
import argparse
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

CHANCE = 0.5
NEAR_CHANCE = 0.55            # same "near chance" line as validation._verdict
SMALL_RESIDUAL = 0.52         # below this the control counts as plain chance
CONTROL_COLOR = "#7d8792"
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


def _name(path):
    """Folder name only, so no path from anyone's computer ends up in the report."""
    return os.path.basename(os.path.normpath(os.path.abspath(path)))


def check_comparable(sweeps):
    """Lines on one figure must come from the same clean dataset and SNR definition."""
    ref = sweeps[0]
    for s in sweeps[1:]:
        # the dataset is stored by folder name only, so also compare the labels' fingerprint
        for key in ("dataset", "labels_sha1", "snr_definition", "scored_split", "n_examples_used",
                    "fs_hz", "ref_power"):
            a, b = _run(ref, key), _run(s, key)
            if key == "dataset" and a and b:
                a, b = _name(a), _name(b)       # older summaries stored the full path
            if a is None or b is None:
                continue                        # older summaries lack this key; the clean-row check below still applies
            if a != b:
                raise SystemExit(f"cannot compare {_name(ref['folder'])} and {_name(s['folder'])}: "
                                 f"'{key}' differs ({a!r} vs {b!r})")
        if abs(s["clean_bal"] - ref["clean_bal"]) > 1e-9:
            raise SystemExit("the clean rows differ: the sweeps were not run on the same dataset")
    types = [s["noise_type"] for s in sweeps]
    if len(set(types)) != len(types):
        raise SystemExit(f"two sweeps have the same noise type: {types}")


def _run(sweep, key):
    """Run info; summaries from script version 1.0 called the reference power msg_power."""
    if key == "ref_power":
        return sweep["run"].get("ref_power", sweep["run"].get("msg_power"))
    return sweep["run"].get(key)


def check_control(main, control):
    """The control must be the main dataset rebuilt with invisible messages: same examples,
    same labels, same split, same noise type and the SAME noise levels."""
    if not control["run"].get("is_control"):
        raise SystemExit(f"{control['folder']} is not a control sweep: build the dataset with "
                         f"msg_power 1e-6 and run noise_sweep.py with --ref-power 1.0")
    for key in ("noise_type", "snr_definition", "scored_split", "n_examples_used", "fs_hz", "ref_power"):
        if _run(control, key) != _run(main, key):
            raise SystemExit(f"control does not match the main sweep: '{key}' differs "
                             f"({_run(main, key)!r} vs {_run(control, key)!r})")
    if (main["n_test"], main["pos_test"]) != (control["n_test"], control["pos_test"]):
        raise SystemExit("control scores a different set of examples (n_test / pos_test differ)")
    a, b = main["run"].get("labels_sha1"), control["run"].get("labels_sha1")
    if a and b and a != b:
        raise SystemExit("control has different labels: rebuild it with the same seed and settings, "
                         "changing only msg_power")
    missing = set(main["points"]["snr_db"]) - set(control["points"]["snr_db"])
    if missing:
        raise SystemExit(f"control is missing SNR points {sorted(missing, reverse=True)}: run it "
                         f"with the same --snr list as the main sweep")


def control_numbers(main, control):
    """Per SNR: control accuracy and the message effect (main - control), plus the
    verdict. The no-noise row only counts when the dataset's background is not
    exactly zero (see the module docstring)."""
    c = control["points"].set_index("snr_db")
    rows = []
    for _, p in main["points"].iterrows():
        q = c.loc[p["snr_db"]]
        rows.append({"snr_db": p["snr_db"], "main": p["bal_mean"], "control": q["bal_mean"],
                     "control_min": q["bal_min"], "control_max": q["bal_max"],
                     "effect": p["bal_mean"] - q["bal_mean"]})
    background = (control["run"].get("dataset_config") or {}).get("background", "zero")
    clean_valid = background != "zero"
    judged = [r["control"] for r in rows] + ([control["clean_bal"]] if clean_valid else [])
    level = float(np.mean(judged))
    verdict = ("near_chance" if level <= SMALL_RESIDUAL
               else "small_residual" if level <= NEAR_CHANCE else "shortcut")
    return {"clean": control["clean_bal"], "clean_valid": clean_valid,
            "clean_effect": main["clean_bal"] - control["clean_bal"],
            "per_snr": rows, "level": level, "max_control": float(max(judged)),
            "verdict": verdict, "shortcut": verdict != "near_chance"}


def dip_explained_by_shortcut(key, cnum):
    """Does the control move with the main curve where the main curve rises again?
    If the control is flat there (< 2 points apart), the shortcut is not the cause.
    `key` is key_numbers() of the main sweep the control belongs to."""
    k = key
    if not k["rises_again"] or k["dip"] is None:
        return None
    ctrl = {r["snr_db"]: r["control"] for r in cnum["per_snr"]}
    pts = [k["dip"][0]] + k["rises_again"]
    vals = [ctrl[s] for s in pts if s in ctrl]
    return bool(len(vals) > 1 and max(vals) - min(vals) >= 0.02)


# ---------------------------------------------------------------------------
# key numbers
# ---------------------------------------------------------------------------
def key_numbers(sweep):
    """Halfway point, chance point and whether the curve rises again (see module docstring)."""
    pts = sweep["points"]
    snr, bal = pts["snr_db"].to_numpy(), pts["bal_mean"].to_numpy()
    half = (sweep["clean_bal"] + CHANCE) / 2
    out = {"halfway_level": half, "halfway_snr_db": None, "halfway_bracket": None,
           "chance_snr_db": None, "rises_again": [], "dip": None, "peak_noisy": None}
    i = next((k for k, b in enumerate(bal) if b <= half), None)
    if i is not None:
        if i == 0:
            out["halfway_snr_db"] = float(snr[0])
        else:
            s0, s1, b0, b1 = snr[i - 1], snr[i], bal[i - 1], bal[i]
            out["halfway_snr_db"] = float(s0 + (half - b0) / (b1 - b0) * (s1 - s0))
            out["halfway_bracket"] = (float(s0), float(s1))
        # points further down that climb back above the dip's highest seed
        hi = pts["bal_max"].to_numpy()
        m = i                                              # the lowest point so far (the dip)
        for q in range(i + 1, len(snr)):
            if bal[q] > hi[m]:
                if out["dip"] is None:
                    out["dip"] = (float(snr[m]), float(bal[m]))
                out["rises_again"].append(float(snr[q]))
            elif bal[q] < bal[m] and out["dip"] is None:
                m = q
    j = next((k for k in range(len(pts)) if pts["bal_min"][k] <= CHANCE <= pts["bal_max"][k]), None)
    if j is not None:
        out["chance_snr_db"] = float(snr[j])
    k = int(np.argmax(bal))
    out["peak_noisy"] = (float(snr[k]), float(bal[k]))
    return out


# ---------------------------------------------------------------------------
# figure
# ---------------------------------------------------------------------------
def plot(sweeps, keys, out_dir, controls=None):
    controls = controls or {}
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
            ax.plot(p["snr_db"], p[f"{m}_mean"], "-o", color=c, ms=4, lw=1.8, label=label)
        h = keys[n]["halfway_snr_db"]
        if h is not None:
            ax1.plot([h], [keys[n]["halfway_level"]], marker="D", color=c, ms=7, mec="white", zorder=5)
            ax1.annotate(f"halfway: {h:+.1f} dB", (h, keys[n]["halfway_level"]),
                         xytext=(8, -16 - 13 * n), textcoords="offset points", color=c, fontsize=9)
    msg_power = None
    for n, s in enumerate(sweeps):
        control = controls.get(s["noise_type"])
        if control is None:
            continue
        p = control["points"]
        c = CONTROL_COLOR if len(sweeps) == 1 else COLORS[n % len(COLORS)]
        label = "Control" if len(sweeps) == 1 else \
            f"Control, {NOISE_LABELS.get(s['noise_type'], s['noise_type'])}"
        for ax, m in ((ax1, "bal"), (ax2, "auc")):
            ax.fill_between(p["snr_db"], p[f"{m}_min"], p[f"{m}_max"], color=c, alpha=0.08, lw=0)
            ax.plot(p["snr_db"], p[f"{m}_mean"], "--s", color=c, ms=3.5, lw=1.3, alpha=0.75,
                    label=label)
        msg_power = control["run"].get("dataset_msg_power")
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
    ax1.legend(loc="upper left", bbox_to_anchor=(0, 0.84), fontsize=8.5, frameon=False)
    seeds = int(min(s["points"]["n_seeds"].min() for s in sweeps))
    note = f"Solid: mean of {seeds} noise seeds, band = lowest to highest seed."
    if msg_power is not None:
        note += (f"  Dashed: control, same examples with the messages made invisible "
                 f"(power {msg_power:g}).")
    ax2.set_xlabel("SNR (dB): message power / total added noise power over the whole "
                   f"{ref['run']['fs_hz'] / 1e6:g} MHz band")
    off = next((s["run"]["inband_offset_db"] for s in sweeps
                if s["run"].get("inband_offset_db") is not None), None)
    if off is not None:
        only = " (white noise only)" if len(sweeps) > 1 else ""
        top = ax1.secondary_xaxis("top", functions=(lambda x: x + off, lambda x: x - off))
        top.set_xlabel(f"SNR inside the message's own band (dB) = bottom axis + {off:.1f} dB{only}",
                       color=MUTE)
        top.tick_params(colors=MUTE)
    r = ref["run"]
    fig.suptitle(f"Level 1 noise sweep: baseline classifier, matched train/test SNR\n"
                 f"{r.get('n_recordings')} recordings, {r.get('n_source_pairs')} pairs, scored on "
                 f"'{r.get('scored_split')}' ({ref['n_test']} examples, {ref['pos_test']} with a message)",
                 fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.text(0.01, 0.008, note, fontsize=8.5, color=MUTE, ha="left", va="bottom")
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
    return "\n".join(L) + "\n"


def control_table_md(main, control, cnum):
    L = [f"**Shortcut control, {NOISE_LABELS.get(main['noise_type'], main['noise_type'])}** "
         f"(same examples and labels, messages at power "
         f"{control['run'].get('dataset_msg_power'):g}; anything above 50% is not from the messages)", "",
         "| SNR (dB) | main | control, mean (min–max) | message effect (main − control) |",
         "|---:|---:|---|---:|",
         (f"| clean | {_pct(main['clean_bal'])} | {_pct(cnum['clean'])} | "
          f"{100 * cnum['clean_effect']:+.1f} pts |" if cnum["clean_valid"] else
          f"| clean | {_pct(main['clean_bal'])} | {_pct(cnum['clean'])} (not a valid control: "
          f"exact-zero gaps make even 1e-6 messages visible) | — |")]
    for r in cnum["per_snr"]:
        L.append(f"| {_db(r['snr_db'])} | {_pct(r['main'])} | {_pct(r['control'])} "
                 f"({_pct(r['control_min'])}–{_pct(r['control_max'])}) | {100 * r['effect']:+.1f} pts |")
    L += ["", f"Control average over the valid points: {_pct(cnum['level'])} "
              f"(highest {_pct(cnum['max_control'])}). Verdict: **{VERDICT_TEXT[cnum['verdict']]}**."]
    return "\n".join(L) + "\n\n"


VERDICT_TEXT = {"near_chance": "near chance (no meaningful shortcut)",
                "small_residual": "small residual shortcut",
                "shortcut": "shortcut"}


def _interpretation(k, cnum):
    """Draft interpretation lines for one noise type: k = key_numbers() of its main
    sweep, cnum = control_numbers() of its control (None if no control was run)."""
    L = []
    if cnum is None:
        L += ["- **Shortcut control not run yet.** Messages only go into quiet gaps, so whether an "
              "example holds a message depends on how much drone traffic it has, which the classifier "
              "can see in the strong drone bursts. At low SNR the message adds well under 1% of an "
              "example's power, so accuracy clearly above 50% there may come from the drone bursts, "
              "not the messages. Run the control (`--control`) before reading this curve as message "
              "detection."]
        if k["rises_again"]:
            L.append("- The rise after the first drop is consistent across noise seeds, so it is not "
                     "chance. More noise cannot make the messages easier to find. Two possible causes: "
                     "the classifier falling back on the drone-burst shortcut once the messages vanish, "
                     "or some of its features (e.g. the share of samples above 3x the median) changing "
                     "behaviour as noise fills the exact-zero gaps. The control tells them apart.")
    else:
        effects = cnum["per_snr"]
        best = max(effects, key=lambda r: r["effect"])
        gone = None                       # highest SNR from which every lower point is <= 2 points
        for r in sorted(effects, key=lambda r: r["snr_db"]):
            if r["effect"] > 0.02:
                break
            gone = r["snr_db"]
        zero_note = ("" if cnum["clean_valid"] else
                     f" The control's no-noise row ({_pct(cnum['clean'])}) is left out: with "
                     f"exact-zero gaps (Level 0) even a 1e-6 message is visible, so it is not a "
                     f"valid control. Adding the lightest noise hides those messages at once.")
        if cnum["verdict"] == "near_chance":
            L.append(f"- **No meaningful shortcut.** With the messages made invisible, the "
                     f"classifier averages {_pct(cnum['level'])} over the noisy points (highest "
                     f"{_pct(cnum['max_control'])}): chance. The curve is about the messages."
                     + zero_note)
        else:
            strong = cnum["verdict"] == "shortcut"
            L.append(f"- **{'Shortcut' if strong else 'Small residual shortcut'}.** With the "
                     f"messages made invisible, the classifier still averages "
                     f"{_pct(cnum['level'])} over the noisy points (highest "
                     f"{_pct(cnum['max_control'])}), so about "
                     f"{100 * (cnum['level'] - CHANCE):.0f} points above chance come from something "
                     f"other than the messages, most likely the drone bursts: messages only go "
                     f"into quiet gaps, so the label tracks how much drone traffic an example has. "
                     + ("This must be fixed in the dataset before the curve is used as a result."
                        if strong else
                        "It is below the 55% near-chance line, but consistent across seeds; the "
                        "dataset fix is to give examples without a message the same gap structure "
                        "as examples with one.")
                     + zero_note)
        L.append(f"- **Real message detection** is the gap between the two lines: "
                 f"{100 * best['effect']:+.1f} points at {_db(best['snr_db'])} dB, shrinking as "
                 f"noise grows"
                 + (f"; 2 points or less at {_db(gone)} dB and every lower point, where the "
                    f"messages are effectively not detected." if gone is not None else "."))
        dip = dip_explained_by_shortcut(k, cnum)
        if dip is False:
            L.append("- The rise after the first drop is **not** caused by the shortcut: the "
                     "control is flat there. More noise cannot make messages easier to find, so "
                     "it is a quirk of this baseline's five features. Not investigated further: "
                     "the baseline is a fixed checking tool, not the product.")
        elif dip:
            L.append("- Where the main curve rises again, the control moves too: the rise is at "
                     "least partly the shortcut.")
    return L


def compare_lines(sweeps, keys):
    """One measured sentence per extra noise type, against the first sweep. Strong signal =
    the SNR points at or above both halfway points; weak signal = the rest."""
    if len(sweeps) < 2:
        return []
    ref, kref = sweeps[0], keys[0]
    a = ref["points"].set_index("snr_db")["bal_mean"]
    name_ref = NOISE_LABELS.get(ref["noise_type"], ref["noise_type"])
    out = []
    for s, k in zip(sweeps[1:], keys[1:]):
        b = s["points"].set_index("snr_db")["bal_mean"]
        common = sorted(set(a.index) & set(b.index), reverse=True)
        halves = [x["halfway_snr_db"] for x in (kref, k) if x["halfway_snr_db"] is not None]
        edge = max(halves) if halves else None
        strong = [x for x in common if edge is not None and x >= edge]
        weak = [x for x in common if x not in strong]
        name = NOISE_LABELS.get(s["noise_type"], s["noise_type"])
        if not strong or not weak:
            continue
        d = {x: 100 * (b[x] - a[x]) for x in common}
        same = max(abs(d[x]) for x in strong)
        worst = min(weak, key=lambda x: d[x])
        mean_weak = float(np.mean([d[x] for x in weak]))
        direction = "harder" if mean_weak < 0 else "easier"
        out.append(f"- **{name} vs {name_ref}:** from {_db(min(strong))} dB up the two give the same "
                   f"accuracy (within {same:.1f} points). Below that, it is {direction}: "
                   f"on average {abs(mean_weak):.1f} points {'lower' if mean_weak < 0 else 'higher'} "
                   f"from {_db(max(weak))} dB down (largest gap {d[worst]:+.1f} points at "
                   f"{_db(worst)} dB). So the noise's shape, not only its power, changes detection "
                   f"when the signal is weak. Why is not tested here.")
    return out


def noise_limit(sweeps):
    """The Limits line about the noise itself, depending on which noise types were swept."""
    types = {s["noise_type"] for s in sweeps}
    if "fitted" not in types:
        return ("- White noise is a textbook reference; the fitted background model (PR #18) is the "
                "realistic case, and its sweep is the next step. The SNR points are proposals, not verified.")
    used = {}
    for s in sweeps:
        used.update(s["run"].get("noise_models_used") or {})
    return ("- The fitted background model copies the background of **the DroneDetect recordings** (its "
            "spectrum shape, I/Q imbalance and power wobble"
            + (f"; models used: {', '.join(sorted(used))}" if used else "")
            + "). Other radios' short packets were cut out of those recordings before fitting "
            "(see `noise_model/fit_report.md`). It is realistic for those recordings, not for every "
            "outdoor environment: other ")


def report_md(sweeps, keys, table, controls=None, cnums=None):
    controls, cnums = controls or {}, cnums or {}
    r = sweeps[0]["run"]
    off = next((s["run"]["inband_offset_db"] for s in sweeps
                if s["run"].get("inband_offset_db") is not None), None)
    cfg = r.get("dataset_config", {})
    L = ["# Level 1 noise sweep: results", "",
         f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} by "
         f"`scripts/plot_noise_sweep.py` from {', '.join('`' + _name(s['folder']) + '`' for s in sweeps)}.", "",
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
         + (f" Inside the message's own band the SNR is {off:.1f} dB higher" if off is not None else "")
         + (" for white noise; the fitted background is not flat, so its in-band SNR depends on "
            "where the message sits in the spectrum and is not reported." if
            any(s["noise_type"] == "fitted" for s in sweeps) else "." if off is not None else ""),
         f"- Each SNR point is repeated with {r.get('seeds_per_point')} noise seeds; the band shows the "
         f"lowest and highest seed.", "",
         "## Key numbers", ""]
    for s, k in zip(sweeps, keys):
        name = NOISE_LABELS.get(s["noise_type"], s["noise_type"])
        off = s["run"].get("inband_offset_db")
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
            L.append(f"- The curve is not monotonic: after dropping to {_pct(k['dip'][1])} at "
                     f"{_db(k['dip'][0])} dB, accuracy climbs back above that point's highest seed at "
                     f"{', '.join(_db(x) for x in k['rises_again'])} dB.")
        if k["peak_noisy"][1] > s["clean_bal"]:
            L.append(f"- Light noise scores above clean: {_pct(k['peak_noisy'][1])} at "
                     f"{k['peak_noisy'][0]:+.0f} dB.")
        L.append("")
    L += ["## Results table", "", table,
          "## Interpretation (DRAFT: for the team to review and edit)", ""]
    for s_, k_ in zip(sweeps, keys):
        if len(sweeps) > 1:
            L += [f"**{NOISE_LABELS.get(s_['noise_type'], s_['noise_type'])}**", ""]
        L += _interpretation(k_, cnums.get(s_["noise_type"]))
        L.append("")

    L.append("- The curve reflects **this baseline classifier**, not how detectable the messages are: "
             "its five features summarise the whole example (all frequencies, all 5 ms), while the "
             "message fills about 4 MHz for about 0.23 ms. A detector that looks at the message's own "
             "band, or matches the known preamble, would be expected to do much better.")
    for line in compare_lines(sweeps, keys):
        L.append(line)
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
          noise_limit(sweeps),
          "- The control removes the messages' power but keeps everything else; it detects shortcuts "
          "that do not need the messages, not every possible artefact.",
          "- Level 0 (no added noise) is not realistic: in exact-zero gaps any energy at all is "
          "visible, so the clean numbers overstate how easy detection is.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Plot and report a Level 1 noise sweep.")
    ap.add_argument("sweeps", nargs="+", help="sweep folders from noise_sweep.py (one per noise type)")
    ap.add_argument("--out", help="output folder (default: <first sweep folder>/../sweep_plot)")
    ap.add_argument("--control", nargs="+", help="control sweep folder(s), one per noise type "
                                                 "(dataset rebuilt with msg_power 1e-6, "
                                                 "swept with --ref-power 1.0)")
    a = ap.parse_args(argv)

    sweeps = [load_sweep(p) for p in a.sweeps]
    check_comparable(sweeps)
    keys = [key_numbers(s) for s in sweeps]
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(sweeps[0]["folder"])), "sweep_plot")
    os.makedirs(out, exist_ok=True)
    by_type = {sw["noise_type"]: sw for sw in sweeps}
    controls = {}
    for path in a.control or []:
        c = load_sweep(path)
        nt = c["noise_type"]
        if nt not in by_type:
            raise SystemExit(f"control {path} is for noise type {nt!r}, but no main sweep has it")
        if nt in controls:
            raise SystemExit(f"two controls for noise type {nt!r}")
        check_control(by_type[nt], c)
        controls[nt] = c
    cnums = {nt: control_numbers(by_type[nt], c) for nt, c in controls.items()}
    figs = plot(sweeps, keys, out, controls)
    table = table_md(sweeps) + "".join(control_table_md(by_type[nt], controls[nt], cnums[nt])
                                       for nt in by_type if nt in controls)
    with open(os.path.join(out, "sweep_table.md"), "w", encoding="utf-8") as f:
        f.write(table)
    with open(os.path.join(out, "sweep_report.md"), "w", encoding="utf-8") as f:
        f.write(report_md(sweeps, keys, table, controls, cnums))
    for s, k in zip(sweeps, keys):
        h = "not reached" if k["halfway_snr_db"] is None else f"{k['halfway_snr_db']:+.1f} dB"
        c = "not reached" if k["chance_snr_db"] is None else f"{k['chance_snr_db']:+.0f} dB"
        print(f"  {s['noise_type']}: clean {_pct(s['clean_bal'])}, halfway {h}, chance {c}"
              + (f", rises again at {k['rises_again']}" if k["rises_again"] else ""))
    for nt, cn in cnums.items():
        print(f"  {nt} control (messages invisible): average {_pct(cn['level'])} over the valid "
              f"points, highest {_pct(cn['max_control'])} -> {VERDICT_TEXT[cn['verdict']].upper()}"
              + ("" if cn["clean_valid"] else
                 f"  (no-noise row {_pct(cn['clean'])} left out: exact-zero gaps)"))
    print("  wrote:")
    for p in figs + [os.path.join(out, "sweep_table.md"), os.path.join(out, "sweep_report.md")]:
        print(f"    {p}")


if __name__ == "__main__":
    main()

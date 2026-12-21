#!/usr/bin/env python3
"""Why did W1 fail? An exploratory look, done AFTER the frozen run's FAIL (Member 1). Nothing here is
judged and nothing changes the committed report (docs/validation/whole_dataset_shortcuts.md).

W1 asks whether the background BEFORE our messages tells which 5 ms examples hold a message. The
frozen run gave a quiet-matched AUC of 0.551 (limit 0.55). Two explanations:

  placement  messages only go into silent gaps of at least min_gap_ms, one per gap, 0.1 ms from the
             edges; so WHERE the gaps are (how many, how long) predicts the label. That is the
             dataset's structure, visible to any model through the drone activity, not a side effect
             of our simulation; 5 quiet-share groups match it only roughly.
  side effect  something in the background itself (level, spectrum, ...) differs where messages go,
             beyond the gap structure.

The same build as the check (run_batch with the check's config, on_pair hook, no files written). Per
example: W1's features of the stream before the messages, and its gap structure (from the pair's
gap_list and the activity: quiet share, gaps touching the example, their total and longest length
inside it, activity bursts inside it). Then:

  A  W1 as in the frozen run (5 quiet groups): should reproduce about 0.551
  B  W1 with 10 and 20 quiet groups
  C  each feature alone (its AUC within the 5 quiet groups, either direction): which ones carry it
  D  the gap structure alone, a classifier (plain AUC): how much placement explains
  E  W1 within groups of equal placement chance (10 groups of D's out-of-fold score): a second view
     (an estimated chance leaves some placement in, so E reads somewhat above 0.5 even with placement only)
  F  the gap structure + W1's features (plain AUC)
  G  F - D with a paired bootstrap over pairs: the main number, what the background tells BEYOND the gap
     structure. Near 0 = placement; clearly above 0 = a side effect

Intervals: bootstrap over pairs (300 rounds); no shuffled runs. Output (from src):
  python ../scripts/diagnose_w1.py        -> docs/validation/whole_dataset_w1_diagnosis.md and .json
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import check_whole_dataset as cw                                         # noqa: E402
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism.measure import json_ready                          # noqa: E402

N_BOOT = 300
CONTEXT_NAMES = ["quiet_share", "n_gaps", "gap_ms_total", "gap_ms_longest", "n_bursts"]


def context_features(s, e, act, gaps, fs):
    """Gap structure of the example [s, e): quiet share, gaps of the gap list touching it, their total and
    longest length inside it (ms), activity bursts starting inside it."""
    a = np.asarray(act[s:e], bool)
    ov = [min(e, g1) - max(s, g0) for g0, g1 in gaps if g0 < e and g1 > s]
    starts = int(np.count_nonzero(np.diff(a.astype(np.int8)) == 1) + (1 if len(a) and a[0] else 0))
    return np.array([1.0 - float(a.mean()) if len(a) else 1.0, len(ov), sum(ov) / fs * 1e3,
                     (max(ov) if ov else 0) / fs * 1e3, starts], float)


class DiagCollector:
    """Per example: W1's features of the stream before the messages, the gap structure, label, pair."""

    def __init__(self, cfg, log=print):
        self.base = cw.Collector(cfg)              # only for the floors (same lookup as the check)
        self.X, self.C, self.y, self.group = [], [], [], []
        self.log = log

    def __call__(self, pair_id, parts):
        t0 = time.time()
        fs = float(parts["fs"])
        floor = self.base._floor(parts["name_a"])
        bg = parts["background"]
        n = len(parts["final"])
        act = np.asarray(parts["mask_a"][:n], bool) | np.asarray(parts["mask_b"][:n], bool)
        gaps = [(int(g["start_sample"]), int(g["end_sample"])) for g in parts["gap_list"]]
        for r in parts["rows"]:
            s, e = int(r["start_sample"]), int(r["end_sample"])
            self.X.append(cw.iq_features(bg[s:e], fs, floor))
            self.C.append(context_features(s, e, act, gaps, fs))
            self.y.append(bool(r["interdrone_present"]))
            self.group.append(pair_id)
        self.log(f"  [{pair_id}] {len(parts['rows'])} examples ({time.time() - t0:.0f} s)")


def _res(X, y, g, seed, strata=None):
    r = cw.assess(X, y, g, seed, strata, n_perm=0, n_boot=N_BOOT)
    return {"auc": r["auc"], "interval": r["interval"]}


def added_by_background(C, X, y, g, seed, n_boot=N_BOOT):
    """AUC(gap structure + W1's features) - AUC(gap structure alone), plain, with a paired bootstrap over pairs:
    what the background tells beyond where the gaps are. Near 0 = placement only."""
    sd = cw.oof_scores(C, y, g, seed)
    sf = cw.oof_scores(np.hstack([C, X]), y, g, seed)
    rng = np.random.default_rng(seed)
    ug = np.unique(g)
    idx = {k: np.flatnonzero(g == k) for k in ug}
    vals = []
    for _ in range(n_boot):
        ii = np.concatenate([idx[k] for k in rng.choice(ug, size=len(ug), replace=True)])
        a, b = cw.auc(y[ii], sf[ii]), cw.auc(y[ii], sd[ii])
        if np.isfinite(a) and np.isfinite(b):
            vals.append(a - b)
    iv = [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))] if len(vals) >= 0.9 * n_boot else None
    return {"auc": cw.auc(y, sf) - cw.auc(y, sd), "interval": iv}


def analyse(X, C, y, g, seed=cw.SEED):
    X, C, y, g = np.asarray(X, float), np.asarray(C, float), np.asarray(y, bool), np.asarray(g)
    q = C[:, 0]
    out = {"n": int(len(y)), "n_with_message": int(y.sum())}
    s5 = cw.quiet_groups(q, 5)
    out["A_w1_5_groups"] = _res(X, y, g, seed, s5)
    out["B_w1_10_groups"] = _res(X, y, g, seed, cw.quiet_groups(q, 10))
    out["B_w1_20_groups"] = _res(X, y, g, seed, cw.quiet_groups(q, 20))
    single = []
    for k, name in enumerate(cw.IQ_NAMES):
        a = cw.auc(y, X[:, k], s5)
        single.append({"feature": name, "auc": a, "strength": abs(a - 0.5)})
    out["C_single_features"] = sorted(single, key=lambda d: -d["strength"])
    single_c = []
    for k, name in enumerate(CONTEXT_NAMES):
        a = cw.auc(y, C[:, k])
        single_c.append({"feature": name, "auc": a, "strength": abs(a - 0.5)})
    out["C_single_context_plain"] = sorted(single_c, key=lambda d: -d["strength"])
    out["D_context_only_plain"] = _res(C, y, g, seed)
    prop = cw.oof_scores(C, y, g, seed)
    edges = np.unique(np.quantile(prop, np.linspace(0, 1, 11)[1:-1]))
    sp = np.searchsorted(edges, prop, side="right")
    out["E_w1_within_placement_groups"] = _res(X, y, g, seed, sp)
    out["F_context_plus_w1_plain"] = _res(np.hstack([C, X]), y, g, seed)
    out["G_added_by_background"] = added_by_background(C, X, y, g, seed)
    out["share_with_message_per_placement_group"] = [float(y[sp == k].mean()) if np.any(sp == k) else None
                                                      for k in range(int(sp.max()) + 1)]
    return out


def _ivd(r):
    iv = r.get("interval")
    return f"{r['auc']:+.3f} ({iv[0]:+.3f} to {iv[1]:+.3f})" if iv else f"{r['auc']:+.3f}"


def _iv(r):
    iv = r.get("interval")
    return f"{r['auc']:.3f} ({iv[0]:.3f} to {iv[1]:.3f})" if iv else f"{r['auc']:.3f}"


def write_md(path, res):
    L = ["# W1 diagnosis: why the quiet-matched W1 failed (exploratory, Member 1)", "",
         "Done AFTER the frozen run's FAIL (`whole_dataset_shortcuts.md`, W1 quiet-matched 0.551 vs 0.55). "
         "Nothing here is judged and the committed report is unchanged. Made by `scripts/diagnose_w1.py`: the same "
         "build as the check; intervals from a bootstrap over pairs (300 rounds); no shuffled runs.", "",
         f"{res['n']} examples, {res['n_with_message']} with a message.", "",
         "| Look | AUC (95% interval) | What it says |", "|---|---|---|",
         f"| A W1, 5 quiet groups (as the frozen run) | {_iv(res['A_w1_5_groups'])} | reproduces the run |",
         f"| B W1, 10 quiet groups | {_iv(res['B_w1_10_groups'])} | finer matching on quiet share |",
         f"| B W1, 20 quiet groups | {_iv(res['B_w1_20_groups'])} | |",
         f"| D gap structure alone (plain) | {_iv(res['D_context_only_plain'])} | how much placement explains |",
         f"| E W1 within 10 groups of equal placement chance | {_iv(res['E_w1_within_placement_groups'])} | "
         "what the background tells beyond placement |",
         f"| F gap structure + W1's features (plain) | {_iv(res['F_context_plus_w1_plain'])} | compare with D |",
         f"| G = F - D (paired bootstrap) | {_ivd(res['G_added_by_background'])} | the main number: what the "
         "background adds beyond the gap structure |", "",
         "Share with a message per placement group (lowest chance first): "
         + ", ".join("-" if v is None else f"{v:.2f}" for v in res["share_with_message_per_placement_group"]) + ".", "",
         "## Each feature alone (W1's features, AUC within the 5 quiet groups; strongest first)", "",
         "| Feature | AUC |", "|---|---|"]
    L += [f"| {d['feature']} | {d['auc']:.3f} |" for d in res["C_single_features"][:10]]
    L += ["", "## Gap structure, each alone (plain AUC)", "", "| Feature | AUC |", "|---|---|"]
    L += [f"| {d['feature']} | {d['auc']:.3f} |" for d in res["C_single_context_plain"]]
    L += ["", "Reading: G is the main number. If G's interval holds 0 (or is tiny), the background adds nothing "
          "beyond where the gaps are: W1's failure is placement. If G is clearly above 0, something in the "
          "background itself differs where messages go; the single features then say which. E is a second view "
          "(matching on an estimated placement chance leaves some placement in, so E reads somewhat above 0.5 "
          "even with placement only).", ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=cw.CONFIG)
    ap.add_argument("--catalog", default=cw.CATALOG)
    ap.add_argument("--out", default=os.path.join("..", "docs", "validation", "whole_dataset_w1_diagnosis"))
    a = ap.parse_args(argv)
    cfg = Config.from_yaml(a.config)
    from swarmrf.assembly import run_batch
    col = DiagCollector(cfg)
    t0 = time.time()
    run_batch(a.catalog, cfg, None, on_pair=col)
    print(f"Build and features: {time.time() - t0:.0f} s. Looking ...")
    res = analyse(col.X, col.C, col.y, col.group)
    with open(a.out + ".json", "w", encoding="utf-8") as fh:
        json.dump(json_ready(res), fh, indent=1, allow_nan=False)
        fh.write("\n")
    write_md(a.out + ".md", res)
    for k in ("A_w1_5_groups", "B_w1_10_groups", "B_w1_20_groups", "D_context_only_plain",
              "E_w1_within_placement_groups", "F_context_plus_w1_plain"):
        print(f"  {k}: {_iv(res[k])}")
    print(f"  G_added_by_background: {_ivd(res['G_added_by_background'])}")
    print("  strongest single features: " + ", ".join(f"{d['feature']} {d['auc']:.3f}"
                                                      for d in res["C_single_features"][:5]))
    print(f"Written: {os.path.basename(a.out)}.md / .json")
    return res


if __name__ == "__main__":
    main()

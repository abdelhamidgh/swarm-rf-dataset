#!/usr/bin/env python3
"""Why did W2b fail in v2? An exploratory look, done AFTER the frozen v2 run's FAIL (Member 1). Nothing
here is judged and nothing changes the committed report (docs/validation/whole_dataset_shortcuts_v2.md).

W2b compares 0.1 ms windows just before / after each message ("near") with quiet windows far from any
message ("far"), matched on the distance to the nearest drone activity. v1 (one message per gap): 0.510,
PASS. v2 (messages placed by time): 0.555 (0.533 to 0.577), FAIL; grouped by recording A: 0.499.

Hypothesis: with simulated traffic a message that becomes ready during a burst waits and starts right at
the next gap (after the 0.1 ms edge margin), so a "before" window sits just AFTER a burst ends. Matching on
the distance to the NEAREST activity cannot tell "just after a burst" from "just before one"; a real
burst's tail (the receiver settling after a strong burst) differs from the quiet before the next one.
That would be the real recording, not our messages.

The same build as v2 (run_batch, v2's config, on_pair hook). Per pair, the near windows (as v2) and the
far candidates (as v2), each with its side (after a burst = the nearest activity is behind it; before a
burst = ahead of it) and its distance to that burst. Then:

  A  W2b as v2 (distance-only matching, same seed): should reproduce about 0.555
  B  A split: windows before our messages vs their matched far windows; after our messages vs theirs
  C  matching on side AND distance (a far window on the same side of a burst, distance within MATCH)
  D  C grouped by recording A (folds and bootstrap)
  E  how many near and matched-far windows sit after a burst (A and C)
  F  W2b's features one by one (A's windows): which carry it

Intervals: bootstrap over pairs (300 rounds); no shuffled runs. Output (from src):
  python ../scripts/diagnose_w2b.py        -> docs/validation/whole_dataset_w2b_diagnosis.md and .json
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
import check_whole_dataset_v2 as v2                                      # noqa: E402
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism.measure import json_ready                          # noqa: E402

N_BOOT = 300
DIAG_SEED = 20261224       # the side-and-distance matching (A uses v2's own seed, to reproduce it)


def side_and_distance(w0, w1, act_idx):
    """(side, distance): side 'after' when the nearest activity is behind the window [w0, w1) (a burst
    just ended), 'before' when it is ahead (a burst comes next); distance in samples (inf: no activity)."""
    if act_idx.size == 0:
        return "none", np.inf
    j = np.searchsorted(act_idx, w0)
    d_prev = w0 - act_idx[j - 1] if j > 0 else np.inf
    j2 = np.searchsorted(act_idx, w1)
    d_next = act_idx[j2] - w1 + 1 if j2 < act_idx.size else np.inf
    return ("after", float(d_prev)) if d_prev <= d_next else ("before", float(d_next))


def near_windows(n, act, insertions, fs):
    """v2's near windows with their kind: [(start, 'before_msg' | 'after_msg')]."""
    L = int(round(cw.WIN_S * fs))
    act = np.asarray(act[:n], bool)
    msg = cw.message_mask(n, insertions)
    cum_a = np.concatenate(([0], np.cumsum(act)))
    cum_m = np.concatenate(([0], np.cumsum(msg)))
    out = []
    for r in insertions:
        if r.get("inserted"):
            for w0, kind in ((int(r["pkt_start"]) - L, "before_msg"), (int(r["pkt_end"]), "after_msg")):
                w1 = w0 + L
                if 0 <= w0 and w1 <= n and cum_a[w1] == cum_a[w0] and cum_m[w1] == cum_m[w0]:
                    out.append((w0, kind))
    return out


def match(near, far, rng, use_side):
    """near: [(start, kind, side, d)], far: [(start, side, d)]. Each near window (random order) takes the
    unused far window closest in distance (on the same side when use_side), within MATCH.
    Returns [(near index, far index)]."""
    if not near or not far:
        return []
    fd = np.array([f[2] for f in far], float)
    fs_ = np.array([f[1] for f in far])
    used = np.zeros(len(far), bool)
    out = []
    for k in rng.permutation(len(near)):
        _, _, side, d = near[k]
        ratio = np.abs(np.log(np.maximum(fd, 1) / max(d, 1)))
        ratio[used] = np.inf
        if use_side:
            ratio[fs_ != side] = np.inf
        j = int(np.argmin(ratio))
        if ratio[j] <= np.log(cw.MATCH):
            used[j] = True
            out.append((int(k), j))
    return out


class DiagCollector:
    def __init__(self, cfg, log=print):
        self.base = cw.Collector(cfg)
        self.rng_v2 = np.random.default_rng(v2.SEED)       # as v2's collector: reproduces its matching
        self.rng = np.random.default_rng(DIAG_SEED)
        self.sets = {"A": [], "C": []}                       # per window: (features, near?, pair, rec_a, kind, side)
        self.log = log

    def __call__(self, pair_id, parts):
        t0 = time.time()
        fs = float(parts["fs"])
        floor = self.base._floor(parts["name_a"])
        fin = parts["final"]
        n = len(fin)
        act = np.asarray(parts["mask_a"][:n], bool) | np.asarray(parts["mask_b"][:n], bool)
        act_idx = np.flatnonzero(act)
        L = int(round(cw.WIN_S * fs))
        ins = parts["insertions"]
        # A: exactly v2's windows (same rng, same call order)
        pn, pf = v2.near_far_windows_v2(n, act, ins, parts["gap_list"], fs, self.rng_v2)
        kinds = dict((w0, k) for w0, k in near_windows(n, act, ins, fs))
        for lab, starts in ((True, pn), (False, pf)):
            for w0 in starts:
                side, _ = side_and_distance(w0, w0 + L, act_idx)
                self.sets["A"].append((cw.iq_features(fin[w0:w0 + L], fs, floor), lab, pair_id, parts["name_a"],
                                       kinds.get(w0, "far") if lab else "far", side))
        # C: side and distance
        near = [(w0, k, *side_and_distance(w0, w0 + L, act_idx)) for w0, k in near_windows(n, act, ins, fs)]
        far = [(w0, *side_and_distance(w0, w0 + L, act_idx))
               for w0, _ in v2.far_windows_from_gaps(n, act, ins, parts["gap_list"], fs)]
        for i, j in match(near, far, self.rng, use_side=True):
            w0, kind, side, _ = near[i]
            f0, fside, _ = far[j]
            self.sets["C"].append((cw.iq_features(fin[w0:w0 + L], fs, floor), True, pair_id, parts["name_a"], kind, side))
            self.sets["C"].append((cw.iq_features(fin[f0:f0 + L], fs, floor), False, pair_id, parts["name_a"], "far", fside))
        self.log(f"  [{pair_id}] A {len(pn)} pairs, C {sum(1 for r in self.sets['C'] if r[2] == pair_id) // 2} pairs "
                 f"({time.time() - t0:.0f} s)")


def _arr(rows):
    X = np.array([r[0] for r in rows], float)
    y = np.array([r[1] for r in rows], bool)
    g = np.array([r[2] for r in rows])
    ga = np.array([r[3] for r in rows])
    kind = np.array([r[4] for r in rows])
    side = np.array([r[5] for r in rows])
    return X, y, g, ga, kind, side


def _res(X, y, g, seed):
    if len(y) < 20 or y.all() or (~y).all():
        return {"auc": float("nan"), "interval": None, "n": int(len(y))}
    r = cw.assess(X, y, g, seed, None, n_perm=0, n_boot=N_BOOT)
    return {"auc": r["auc"], "interval": r["interval"], "n": int(len(y))}


def analyse(sets, seed=cw.SEED):
    out = {}
    XA, yA, gA, gaA, kA, sA = _arr(sets["A"])
    out["A_v2_matching"] = _res(XA, yA, gA, seed)
    # B: near of one kind against the far windows matched to them (A's pairs come in order near..., far...)
    # rebuild the pairing per pair: in A each pair's near list and far list are aligned by position
    pair_of = {}
    for i, r in enumerate(sets["A"]):
        pair_of.setdefault(r[2], {"near": [], "far": []})["near" if r[1] else "far"].append(i)
    for kind in ("before_msg", "after_msg"):
        idx = []
        for p in pair_of.values():
            for a, b in zip(p["near"], p["far"]):
                if kA[a] == kind:
                    idx += [a, b]
        idx = np.array(idx, int)
        out[f"B_{kind}"] = _res(XA[idx], yA[idx], gA[idx], seed) if len(idx) else {"auc": float("nan"), "n": 0}
    XC, yC, gC, gaC, kC, sC = _arr(sets["C"])
    out["C_side_and_distance"] = _res(XC, yC, gC, seed)
    out["D_side_and_distance_by_recording_a"] = _res(XC, yC, gaC, seed)
    out["E_share_after_a_burst"] = {
        "A_near": float(np.mean(sA[yA] == "after")), "A_far": float(np.mean(sA[~yA] == "after")),
        "A_near_before_msg": float(np.mean(sA[yA & (kA == "before_msg")] == "after")) if np.any(kA == "before_msg") else None,
        "A_near_after_msg": float(np.mean(sA[yA & (kA == "after_msg")] == "after")) if np.any(kA == "after_msg") else None,
        "C_near": float(np.mean(sC[yC] == "after")) if len(yC) else None,
        "C_far": float(np.mean(sC[~yC] == "after")) if len(yC) else None}
    single = []
    for k, name in enumerate(cw.IQ_NAMES):
        a = cw.auc(yA, XA[:, k])
        single.append({"feature": name, "auc": a, "strength": abs(a - 0.5)})
    out["F_single_features"] = sorted(single, key=lambda d: -d["strength"])
    return out


def _iv(r):
    iv = r.get("interval")
    a = r.get("auc")
    if a is None or a != a:
        return "-"
    return f"{a:.3f} ({iv[0]:.3f} to {iv[1]:.3f})" if iv else f"{a:.3f}"


def write_md(path, res):
    e = res["E_share_after_a_burst"]

    def pc(v):
        return "-" if v is None else f"{100 * v:.0f}%"
    L = ["# W2b diagnosis: why W2b failed in v2 (exploratory, Member 1)", "",
         "Done AFTER the frozen v2 run's FAIL (`whole_dataset_shortcuts_v2.md`, W2b 0.555 vs 0.5 +- 0.058). Nothing here "
         "is judged and the committed report is unchanged. Made by `scripts/diagnose_w2b.py`: the same build as v2; "
         "intervals from a bootstrap over pairs (300 rounds); no shuffled runs. 'After a burst' = the nearest drone "
         "activity is behind the window.", "",
         "| Look | AUC (95% interval) | Windows | What it says |", "|---|---|---|---|",
         f"| A W2b as v2 (distance-only matching) | {_iv(res['A_v2_matching'])} | {res['A_v2_matching']['n']} | reproduces the run |",
         f"| B windows before our messages vs their far windows | {_iv(res['B_before_msg'])} | {res['B_before_msg'].get('n', 0)} | |",
         f"| B windows after our messages vs their far windows | {_iv(res['B_after_msg'])} | {res['B_after_msg'].get('n', 0)} | |",
         f"| C matched on side AND distance | {_iv(res['C_side_and_distance'])} | {res['C_side_and_distance']['n']} | "
         "near 0.5 = the failure was which side of a burst |",
         f"| D as C, grouped by recording A | {_iv(res['D_side_and_distance_by_recording_a'])} | "
         f"{res['D_side_and_distance_by_recording_a']['n']} | |", "",
         "Share of windows sitting after a burst:", "",
         "| | Near | Far (matched) |", "|---|---|---|",
         f"| A (distance only) | {pc(e['A_near'])} (before our messages {pc(e['A_near_before_msg'])}, after them "
         f"{pc(e['A_near_after_msg'])}) | {pc(e['A_far'])} |",
         f"| C (side and distance) | {pc(e['C_near'])} | {pc(e['C_far'])} |", "",
         "## W2b's features one by one (A's windows, plain AUC; strongest first)", "", "| Feature | AUC |", "|---|---|"]
    L += [f"| {d['feature']} | {d['auc']:.3f} |" for d in res["F_single_features"][:10]]
    L += ["", "Reading: if C is near 0.5 while A is not, and A's near windows sit after a burst far more often than its "
          "far ones, the failure came from comparing burst tails with the quiet before the next burst: the real "
          "recording, not our messages. If C still fails, something near our messages differs; B and the single "
          "features then say where.", ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=v2.CONFIG)
    ap.add_argument("--catalog", default=cw.CATALOG)
    ap.add_argument("--out", default=os.path.join("..", "docs", "validation", "whole_dataset_w2b_diagnosis"))
    a = ap.parse_args(argv)
    cfg = Config.from_yaml(a.config)
    from swarmrf.assembly import run_batch
    col = DiagCollector(cfg)
    t0 = time.time()
    run_batch(a.catalog, cfg, None, on_pair=col)
    print(f"Build and windows: {time.time() - t0:.0f} s. Looking ...")
    res = analyse(col.sets)
    with open(a.out + ".json", "w", encoding="utf-8") as fh:
        json.dump(json_ready(res), fh, indent=1, allow_nan=False)
        fh.write("\n")
    write_md(a.out + ".md", res)
    for k in ("A_v2_matching", "B_before_msg", "B_after_msg", "C_side_and_distance",
              "D_side_and_distance_by_recording_a"):
        print(f"  {k}: {_iv(res[k])}")
    print("  share after a burst: " + ", ".join(f"{k} {'-' if v is None else f'{100 * v:.0f}%'}"
                                                for k, v in res["E_share_after_a_burst"].items()))
    print("  strongest single features: " + ", ".join(f"{d['feature']} {d['auc']:.3f}"
                                                      for d in res["F_single_features"][:5]))
    print(f"Written: {os.path.basename(a.out)}.md / .json")
    return res


if __name__ == "__main__":
    main()

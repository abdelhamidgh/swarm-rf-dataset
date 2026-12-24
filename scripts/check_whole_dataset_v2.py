#!/usr/bin/env python3
"""Whole-dataset shortcut checks, v2 (Member 1, validated by Member 4).

v1 (`check_whole_dataset.py`, report `whole_dataset_shortcuts.md`) failed on W1 only: 0.551 vs 0.55.
The diagnosis (`whole_dataset_w1_diagnosis.md`, done after the FAIL) showed it was placement: with
`traffic_mode: per_gap` each gap gets at most one message, so examples with more, shorter gaps hold
more messages; the background itself added nothing (G = -0.004). Decided on #49: v2 places messages by
time (`traffic_mode: simulated`, config `whole_dataset_check_v2.yaml`, nothing else changed), judges G
as well as W1, and adds Member 2's review points as reported rows. v1's code and report are untouched.

The same checks as v1 (see its docstring: W1, W2a, W2b, W3, V1, V4a, V4b), plus:

  G   what W1's features add beyond the gap structure: AUC(gap structure + W1's features) minus
      AUC(gap structure alone), plain, paired bootstrap over pairs. Judged: interval inside
      +- delta_G (delta_G = max(0.02, 2 x the 97.5th percentile of |G| over label-shuffled runs)).
  V1  the planted 0.5 dB leak must also be caught by G (low end above delta_G).
  Reported (Member 2's review on #49):
      V4c rounding onto A's grid WITHOUT the code table (empty codes not avoided): W3's features
      empty-code samples of the final stream, by where they are (our messages, B's region, A's own)
      sensitivity: W1, G, W2b and W3 with folds and bootstrap grouped by recording A, not by pair
  W2b's far windows come from the gap list (message-free stretches of the gaps at least FAR_MS from any
  message): the simulated traffic logs no record for a gap without a message.

Two steps, so the rules are fixed before the run (from src):
  python ../scripts/check_whole_dataset_v2.py --write-rules      rules only: commit the file
  python ../scripts/check_whole_dataset_v2.py --dry-run          one pair, nothing judged
  python ../scripts/check_whole_dataset_v2.py                    the build, the checks, the report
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
import diagnose_w1 as dg                                                 # noqa: E402
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402
from swarmrf.realism.measure import json_ready                          # noqa: E402

STEP = "whole_dataset_shortcuts_v2"
TITLE = "Whole-dataset shortcut checks v2: messages placed by time (Member 1)"
CONFIG = os.path.join("..", "configs", "whole_dataset_check_v2.yaml")
SEED = 20261222
N_PERM = cw.N_PERM
N_PERM_G = 50              # label-shuffled runs for delta_G (each needs two classifier fits)
DELTA_G_MIN = 0.02         # G of 0.02 AUC or less counts as nothing added
FAR_MS = 1.0               # W2b: a far window is at least this far from any message

RULES = [
    {"check": "W1 label leak (invisible messages), quiet-matched",
     "metric": "as v1: per example, W1's features of the stream before our messages; classifier -> "
               f"interdrone_present; AUC within {cw.QUIET_BINS} quiet-time groups; messages placed by time "
               "(traffic_mode simulated)",
     "rule": f"PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max({cw.DELTA_MIN}, 2 x the 97.5th "
             f"percentile of |AUC - 0.5| over {N_PERM} label-shuffled runs)); the plain AUC is reported"},
    {"check": "G background beyond the gap structure",
     "metric": "AUC(gap structure + W1's features) - AUC(gap structure alone), plain, out-of-fold; gap structure "
               "= quiet share, gaps touching the example, their total and longest length inside it, activity "
               "bursts in it; 95% interval from a paired bootstrap over pairs",
     "rule": f"PASS when the whole 95% interval lies inside 0 +- delta_G (delta_G = max({DELTA_G_MIN}, 2 x the "
             f"97.5th percentile of |G| over {N_PERM_G} label-shuffled runs))"},
    {"check": "W2a untouched samples (exact)",
     "metric": "as v1: per pair, samples outside B's activity region and outside our messages where the final "
               "stream differs from recording A (bit for bit)",
     "rule": "0 in every pair"},
    {"check": "W2b background around messages",
     "metric": "as v1, except the far windows: 0.1 ms windows in the gap list's quiet stretches at least "
               f"{FAR_MS} ms from any message, matched on the distance to the nearest drone activity "
               f"(within x{cw.MATCH})",
     "rule": "PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs)"},
    {"check": "W3 12-bit grid (rounding on)",
     "metric": "as v1: per example, share off A's 12-bit codes and share on A's empty codes, final stream",
     "rule": "PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs)"},
    {"check": "V1 planted leak caught (W1 and G)",
     "metric": f"a {cw.PLANT_DB} dB level lift on the examples holding a message; W1 quiet-matched and G",
     "rule": "caught by both: W1's interval low end above 0.5 + W1's delta, and G's low end above delta_G"},
    {"check": "V4a visible messages found",
     "metric": "W1's features of the final stream (with the messages), plain AUC",
     "rule": "found: the 95% interval's low end above 0.5 + W1's delta"},
    {"check": "V4b rounding off found",
     "metric": "W3's features of the stream with the messages BEFORE the 12-bit rounding",
     "rule": "found: the 95% interval's low end above 0.5 + W3's delta"},
    {"check": "Reported, not judged",
     "metric": "W1 plain; V4c (our messages rounded onto A's grid WITHOUT the code table, W3's features); the "
               "final stream's samples on empty codes by region (messages, B's region, A's own); W1, G, W2b "
               "and W3 with folds and bootstrap grouped by recording A; the gap structure alone (plain AUC)",
     "rule": "reported (Member 2's review on #49); no pass rule"},
]


# ---------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------
def empty_mask(x, conv):
    """Samples on A's grid and on one of A's empty codes (as code_features counts them)."""
    ci, cq = conv.to_codes(np.asarray(x))
    ki, kq = np.rint(ci), np.rint(cq)
    off = (np.abs(ci - ki) > cw.GRID_TOL) | (np.abs(cq - kq) > cw.GRID_TOL)
    emp = np.zeros(len(ci), bool)
    for k, c in ((ki, "i"), (kq, "q")):
        e = conv.ch[c].empty
        if e:
            emp |= np.isin(k.astype(np.int64), np.fromiter(e, np.int64))
    return emp & ~off


def plain_round(unrounded, conv):
    """V4c: our samples rounded onto A's grid by plain rounding to the nearest code, clipped at A's
    limits, WITHOUT the code table (empty codes are not avoided)."""
    ci, cq = conv.to_codes(np.asarray(unrounded))
    out = []
    for c, v in (("i", ci), ("q", cq)):
        lo, hi = conv.ch[c].rails
        out.append(np.clip(np.rint(v), lo, hi))
    return conv.from_codes(out[0], out[1])


def far_windows_from_gaps(n, act, insertions, gap_list, fs):
    """W2b v2 far candidates: 0.1 ms windows in the gap list's stretches, fully quiet, at least FAR_MS
    from any message. Returns [(start, distance to the nearest activity)]."""
    L = int(round(cw.WIN_S * fs))
    keep = int(round(FAR_MS * 1e-3 * fs))
    act = np.asarray(act[:n], bool)
    act_idx = np.flatnonzero(act)
    msg = cw.message_mask(n, insertions)
    near_msg = msg.copy()
    if msg.any():
        d = np.diff(np.concatenate(([0], msg.astype(np.int8), [0])))
        for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
            near_msg[max(0, s - keep):min(n, e + keep)] = True
    cum_a = np.concatenate(([0], np.cumsum(act)))
    cum_m = np.concatenate(([0], np.cumsum(near_msg)))
    out = []
    for g in gap_list:
        s, e = int(g["start_sample"]), int(g["end_sample"])
        for w0 in range(s, e - L + 1, L):
            w1 = w0 + L
            if w1 <= n and cum_a[w1] == cum_a[w0] and cum_m[w1] == cum_m[w0]:
                out.append((w0, cw._distance(w0, w1, act_idx)))
    return out


def near_far_windows_v2(n, act, insertions, gap_list, fs, rng):
    """W2b v2: near = as v1 (just before / after each message, quiet, touching no other message);
    far = far_windows_from_gaps; matched on the distance to the nearest activity within MATCH."""
    L = int(round(cw.WIN_S * fs))
    act = np.asarray(act[:n], bool)
    act_idx = np.flatnonzero(act)
    msg = cw.message_mask(n, insertions)
    cum_a = np.concatenate(([0], np.cumsum(act)))
    cum_m = np.concatenate(([0], np.cumsum(msg)))

    def clean(w0):
        w1 = w0 + L
        return 0 <= w0 and w1 <= n and cum_a[w1] == cum_a[w0] and cum_m[w1] == cum_m[w0]

    near = []
    for r in insertions:
        if r.get("inserted"):
            for w0 in (int(r["pkt_start"]) - L, int(r["pkt_end"])):
                if clean(w0):
                    near.append((w0, cw._distance(w0, w0 + L, act_idx)))
    far = far_windows_from_gaps(n, act, insertions, gap_list, fs)
    if not near or not far:
        return [], []
    far = np.array(far)
    used = np.zeros(len(far), bool)
    pn, pf = [], []
    for k in rng.permutation(len(near)):
        w0, d = near[k]
        ratio = np.abs(np.log(np.maximum(far[:, 1], 1) / max(d, 1)))
        ratio[used] = np.inf
        j = int(np.argmin(ratio))
        if ratio[j] <= np.log(cw.MATCH):
            used[j] = True
            pn.append(int(w0))
            pf.append(int(far[j, 0]))
    return pn, pf


def g_with_delta(C, X, y, g, seed, n_perm=N_PERM_G, n_boot=cw.N_BOOT):
    """G (dg.added_by_background) and delta_G from label-shuffled runs."""
    C, X, y, g = np.asarray(C, float), np.asarray(X, float), np.asarray(y, bool), np.asarray(g)
    r = dg.added_by_background(C, X, y, g, seed, n_boot=n_boot)
    out = {"g": r["auc"], "interval": r["interval"]}
    if n_perm:
        rng = np.random.default_rng(seed + 1)
        CX = np.hstack([C, X])
        null = []
        for _ in range(n_perm):
            yp = rng.permutation(y)
            null.append(abs(cw.auc(yp, cw.oof_scores(CX, yp, g, seed)) - cw.auc(yp, cw.oof_scores(C, yp, g, seed))))
        out["null_abs_975"] = float(np.percentile(null, 97.5))
        out["delta"] = max(DELTA_G_MIN, 2 * out["null_abs_975"])
    return out


def g_within(r, delta):
    iv = r.get("interval")
    return iv is not None and -delta <= iv[0] and iv[1] <= delta


def g_caught(r, delta):
    iv = r.get("interval")
    return iv is not None and iv[0] > delta


# ---------------------------------------------------------------------------------------------
# collecting per pair
# ---------------------------------------------------------------------------------------------
class Collector2(cw.Collector):
    """v1's collector plus: the gap structure per example, V4c's features, empty codes by region,
    recording A per example; W2b's far windows from the gap list."""

    def __init__(self, cfg, seed=SEED, floors=None, converters=None, log=print):
        super().__init__(cfg, seed, floors, converters, log)
        self.ctx, self.code_plain, self.rec_a, self.win_rec_a = [], [], [], []
        self.empty_by_region = {"messages": [0, 0], "b_region": [0, 0], "a_own": [0, 0]}

    def __call__(self, pair_id, parts):
        t0 = time.time()
        fs = float(parts["fs"])
        floor, conv = self._floor(parts["name_a"]), self._conv(parts["name_a"])
        bg, fin, unr = parts["background"], parts["final"], parts["unrounded"]
        n = len(fin)
        mb = np.asarray(parts["mask_b"][:n], bool)
        act = np.asarray(parts["mask_a"][:n], bool) | mb
        msg = cw.message_mask(n, parts["insertions"])
        gaps = [(int(g["start_sample"]), int(g["end_sample"])) for g in parts["gap_list"]]
        gain = np.float32(10 ** (cw.PLANT_DB / 20))
        ra = parts["name_a"]
        for r in parts["rows"]:
            s, e = int(r["start_sample"]), int(r["end_sample"])
            lab = bool(r["interdrone_present"])
            fb = cw.iq_features(bg[s:e], fs, floor)
            self.ex["bg"].append(fb)
            self.ex["bg_plant"].append(cw.iq_features(bg[s:e] * gain, fs, floor) if lab else fb)
            self.ex["final"].append(cw.iq_features(fin[s:e], fs, floor))
            cf, cu = cw.code_features(fin[s:e], conv), cw.code_features(unr[s:e], conv)
            self.ex["code"].append(cf)
            self.ex["code_unrounded"].append(cu)
            self.code_totals["final"] += cf
            self.code_totals["unrounded"] += cu
            m = msg[s:e]
            xp = np.array(fin[s:e], copy=True)
            if m.any():
                xp[m] = plain_round(unr[s:e][m], conv)
            self.code_plain.append(cw.code_features(xp, conv))
            em = empty_mask(fin[s:e], conv)
            b = mb[s:e] & ~m
            own = ~mb[s:e] & ~m
            for key, sel in (("messages", m), ("b_region", b), ("a_own", own)):
                self.empty_by_region[key][0] += int(em[sel].sum())
                self.empty_by_region[key][1] += int(sel.sum())
            self.ctx.append(dg.context_features(s, e, act, gaps, fs))
            self.y.append(lab)
            self.quiet.append(1.0 - float(act[s:e].mean()))
            self.group.append(pair_id)
            self.rec_a.append(ra)
        bad, checked = cw.untouched_differences(fin, parts["a"], parts["mask_b"], parts["insertions"])
        self.w2a.append({"pair": pair_id, "differ": bad, "checked": checked})
        near, far = near_far_windows_v2(n, act, parts["insertions"], parts["gap_list"], fs, self.rng)
        L = int(round(cw.WIN_S * fs))
        for lab, starts in ((True, near), (False, far)):
            for w0 in starts:
                self.win.append(cw.iq_features(fin[w0:w0 + L], fs, floor))
                self.win_y.append(lab)
                self.win_group.append(pair_id)
                self.win_rec_a.append(ra)
        n_msg = sum(1 for r in parts["insertions"] if r.get("inserted"))
        self.log(f"  [{pair_id}] {len(parts['rows'])} examples, {n_msg} messages, {len(near)} matched window "
                 f"pairs, W2a {bad} of {checked} differ ({time.time() - t0:.0f} s)")


# ---------------------------------------------------------------------------------------------
# judging
# ---------------------------------------------------------------------------------------------
def judge(col, seed=SEED, n_perm=N_PERM, n_perm_g=N_PERM_G, n_boot=cw.N_BOOT):
    y, g = np.array(col.y, bool), np.array(col.group)
    ga = np.array(col.rec_a)
    strata = cw.quiet_groups(np.array(col.quiet))
    X, Xp, C = np.array(col.ex["bg"]), np.array(col.ex["bg_plant"]), np.array(col.ctx)
    ev = {"n_examples": int(len(y)), "n_with_message": int(y.sum()), "n_pairs": int(len(np.unique(g))),
          "n_recordings_a": int(len(np.unique(ga))),
          "share_with_message_per_quiet_group": [float(y[strata == k].mean()) if np.any(strata == k) else None
                                                 for k in range(cw.QUIET_BINS)],
          "code_share_means": {k: (v / max(len(y), 1)).tolist() for k, v in col.code_totals.items()},
          "code_share_means_plain_round": np.mean(np.array(col.code_plain), axis=0).tolist() if len(y) else None,
          "empty_codes_by_region": {k: {"on_empty": v[0], "samples": v[1]} for k, v in col.empty_by_region.items()},
          "w2a": col.w2a, "feature_names": {"iq": cw.IQ_NAMES, "code": cw.CODE_NAMES,
                                            "context": dg.CONTEXT_NAMES}}
    w1 = cw.assess(X, y, g, seed, strata, n_perm, n_boot, also_plain=True)
    gg = g_with_delta(C, X, y, g, seed, n_perm_g, n_boot)
    plant = cw.assess(Xp, y, g, seed, strata, 0, n_boot)
    gplant = g_with_delta(C, Xp, y, g, seed, 0, n_boot)
    vis = cw.assess(np.array(col.ex["final"]), y, g, seed, None, 0, n_boot)
    w3 = cw.assess(np.array(col.ex["code"]), y, g, seed, None, n_perm, n_boot)
    w3off = cw.assess(np.array(col.ex["code_unrounded"]), y, g, seed, None, 0, n_boot)
    v4c = cw.assess(np.array(col.code_plain), y, g, seed, None, 0, n_boot)
    ctx_only = cw.assess(C, y, g, seed, None, 0, n_boot)
    wy, wg, wa = np.array(col.win_y, bool), np.array(col.win_group), np.array(col.win_rec_a)
    have_w = bool(wy.any() and (~wy).any())
    w2b = (cw.assess(np.array(col.win), wy, wg, seed, None, n_perm, n_boot) if have_w
           else {"n": int(len(wy)), "auc": float("nan"), "interval": None, "delta": cw.DELTA_MIN})
    sens = {"W1": cw.assess(X, y, ga, seed, strata, 0, n_boot),
            "G": g_with_delta(C, X, y, ga, seed, 0, n_boot),
            "W3": cw.assess(np.array(col.ex["code"]), y, ga, seed, None, 0, n_boot),
            "W2b": (cw.assess(np.array(col.win), wy, wa, seed, None, 0, n_boot) if have_w
                    else {"auc": float("nan"), "interval": None})}
    ev.update({"W1": w1, "G": gg, "V1_plant": plant, "V1_plant_G": gplant, "V4a_visible": vis, "W3": w3,
               "V4b_unrounded": w3off, "V4c_plain_round": v4c, "gap_structure_alone": ctx_only, "W2b": w2b,
               "by_recording_a": sens})

    npairs = f"{ev['n_pairs']} pairs"

    def row(check, value, iv, margin, result, note, expected="PASS"):
        r = {"check": check, "recording": npairs, "value": value, "interval": iv, "margin": margin,
             "result": result, "note": note}
        if expected != "PASS":
            r["expected"] = expected
        return r

    def auc_row(check, res, delta, ok, note, plain=False):
        return row(check, res.get("auc_plain" if plain else "auc"), res.get("interval_plain" if plain else "interval"),
                   f"0.5 +- {delta:.3f}", "PASS" if ok else "FAIL", note)

    def reported(check, value, iv, note, margin=""):
        return row(check, value, iv, margin, "reported", note, expected="reported")

    d1, d3, d2, dG = w1["delta"], w3["delta"], w2b.get("delta", cw.DELTA_MIN), gg["delta"]
    rows = [auc_row("W1 quiet-matched", w1, d1, cw.within(w1, d1),
                    f"{w1['n']} examples, {w1['n_pos']} with a message; AUC within quiet-time groups"),
            row("G beyond the gap structure", gg["g"], gg["interval"], f"0 +- {dG:.3f}",
                "PASS" if g_within(gg, dG) else "FAIL",
                f"gap structure alone {ctx_only['auc']:.3f}; shuffled |G| 97.5th pct {gg['null_abs_975']:.4f}")]
    for p in col.w2a:
        rows.append(row("W2a untouched", p["differ"], None, "0", "PASS" if p["differ"] == 0 else "FAIL",
                        f"{p['checked']} samples checked") | {"recording": p["pair"]})
    rows += [auc_row("W2b around messages", w2b, d2, cw.within(w2b, d2),
                     f"{w2b.get('n', 0)} windows ({int(wy.sum())} near, {int((~wy).sum())} far, matched)"),
             auc_row("W3 12-bit grid", w3, d3, cw.within(w3, d3), "mean share off grid / on empty codes: "
                     + ", ".join(f"{v:.2e}" for v in ev["code_share_means"]["final"])),
             auc_row("V1 planted leak caught by W1", plant, d1, cw.caught(plant, d1),
                     f"{cw.PLANT_DB} dB lift on the examples with a message, quiet-matched"),
             row("V1 planted leak caught by G", gplant["g"], gplant["interval"], f"0 +- {dG:.3f}",
                 "PASS" if g_caught(gplant, dG) else "FAIL", "the same lift, G"),
             auc_row("V4a visible messages found", vis, d1, cw.caught(vis, d1), "W1's features of the final stream"),
             auc_row("V4b rounding off found", w3off, d3, cw.caught(w3off, d3),
                     "mean share off grid / on empty codes before rounding: "
                     + ", ".join(f"{v:.2e}" for v in ev["code_share_means"]["unrounded"])),
             reported("W1 plain", w1["auc_plain"], w1.get("interval_plain"), "all examples together"),
             reported("V4c rounded without the code table", v4c["auc"], v4c["interval"],
                      "W3's features; mean share off grid / on empty codes: "
                      + ", ".join(f"{v:.2e}" for v in ev["code_share_means_plain_round"] or [])),
             reported("Gap structure alone", ctx_only["auc"], ctx_only["interval"], "plain AUC")]
    for key, label in (("messages", "our messages"), ("b_region", "B's region"), ("a_own", "A's own samples")):
        v = ev["empty_codes_by_region"][key]
        rows.append(reported(f"Empty codes: {label}", v["on_empty"], None,
                             f"final-stream samples on A's empty codes, of {v['samples']} in the examples"))
    for key in ("W1", "G", "W2b", "W3"):
        r = sens[key]
        val = r.get("g", r.get("auc"))
        rows.append(reported(f"By recording A: {key}", val, r.get("interval"),
                             f"folds and bootstrap grouped by recording A ({ev['n_recordings_a']} groups)"))
    return rows, ev


# ---------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--catalog", default=cw.CATALOG)
    ap.add_argument("--dry-run", action="store_true", help="build ONE pair, nothing judged")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=None, help="report file (default docs/validation/<step>.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run this script again "
              "without --write-rules.")
        return None
    if not a.dry_run:
        fp, _ = gates._read_rules_file(gates._report_path(STEP, a.out))
        if fp is None or fp != gates.rules_fingerprint(RULES):
            raise SystemExit("no committed rules for this check (or they differ): run --write-rules, commit "
                             "the file, then run again")
    cfg = Config.from_yaml(a.config)
    if cfg.background_mode != "one_real" or not cfg.adc_bits or not cfg.receiver_flaws_dir:
        raise SystemExit("the check needs background_mode one_real, adc_bits and receiver_flaws_dir in the config")
    if cfg.traffic_mode != "simulated":
        raise SystemExit("v2 places messages by time: the config needs traffic_mode simulated")
    from swarmrf.assembly import run_batch
    if a.dry_run:
        col = Collector2(cfg, a.seed, log=lambda m: print(m.split(", W2a")[0]))
        t0 = time.time()
        run_batch(a.catalog, cfg, None, max_pairs=1, on_pair=col)
        y = np.array(col.y, bool)
        print(f"Dry run: 1 pair built and its features computed in {time.time() - t0:.0f} s; "
              f"{int(y.sum())} of {len(y)} examples hold a message, {len(col.win_y) // 2} matched window pairs. "
              "Nothing judged.")
        return None
    col = Collector2(cfg, a.seed)
    t0 = time.time()
    run_batch(a.catalog, cfg, None, on_pair=col)
    print(f"Build and features: {time.time() - t0:.0f} s. Judging ...")
    rows, ev = judge(col, a.seed)
    data = (f"The pipeline's own build (assembly.run_batch, no files written) of {ev['n_pairs']} pairs, config "
            f"{os.path.basename(a.config)} (v1's settings with traffic_mode simulated): {ev['n_examples']} examples "
            f"of {cfg.example_ms:g} ms, {ev['n_with_message']} holding a message. Share with a message per "
            "quiet-time group (quietest last): "
            + ", ".join('-' if v is None else f'{v:.2f}' for v in ev['share_with_message_per_quiet_group']) + ".")
    w1, gg = ev["W1"], ev["G"]
    effect = (f"W1 {w1['auc']:.3f} quiet-matched, {w1['auc_plain']:.3f} plain; G {gg['g']:+.3f}; gap structure "
              f"alone {ev['gap_structure_alone']['auc']:.3f}; W2b {ev['W2b']['auc']:.3f}; W3 {ev['W3']['auc']:.3f}; "
              f"planted {cw.PLANT_DB} dB {ev['V1_plant']['auc']:.3f} (G {ev['V1_plant_G']['g']:+.3f}); visible "
              f"{ev['V4a_visible']['auc']:.3f}; rounding off {ev['V4b_unrounded']['auc']:.3f}; rounding without "
              f"the code table {ev['V4c_plain_round']['auc']:.3f}.")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect, "seed": a.seed,
        "config": os.path.basename(a.config) + f" (dataset seed {cfg.seed})",
        "measured": ["the dataset as the pipeline builds it with messages placed by time (the 12 recordings, all "
                     "pairs)"],
        "assumed": ["a gradient-boosted classifier on these features stands for 'a model'; a stronger model "
                    "(e.g. a network on the raw IQ) could find what these features miss"],
        "notes": ("v2 of whole_dataset_shortcuts (v1 FAIL on W1 by placement, see whole_dataset_w1_diagnosis.md; "
                  "decided on #49). Not here: B's noise shape vs A's (Member 4's A1 noise-shape test), B's receiver "
                  "fingerprint inside its bursts (a stated limit). Pairs share recordings: see the rows grouped by "
                  "recording A."),
        "fix": "find which feature carries it (as whole_dataset_w1_diagnosis.md) before changing anything"}, a.out)
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), f"{STEP}_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


if __name__ == "__main__":
    main()

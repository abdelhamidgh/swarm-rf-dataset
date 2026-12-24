#!/usr/bin/env python3
"""Whole-dataset shortcut checks (Member 1, validated by Member 4; Phase A carried over).

Can a model find our messages from SIDE EFFECTS instead of from the messages themselves? The
dataset is built once with the real pipeline (assembly.run_batch, its on_pair hook: no example
files written); for every pair the streams the pipeline holds are checked. In one_real every
sample outside B's region is recording A's own sample, our messages are added only in gaps, and
the 12-bit rounding touches only message samples, so:

  W1  label leak: features of the stream BEFORE our messages (the "invisible messages" build:
      the very same examples, positions and labels, message multiplied by 0), per example;
      a classifier predicts interdrone_present. Gate: judged within groups of similar quiet
      time (messages only go into gaps, so quiet examples hold more of them: a team question);
      the plain number is reported.
  W2a untouched samples (exact): outside B's region and outside our messages, the final stream
      equals recording A sample for sample.
  W2b background around messages: 0.1 ms windows just before / after each message vs windows
      in gaps without a message, matched on the distance to the nearest drone activity;
      a classifier tells them apart?
  W3  12-bit (Member 2's check): per example, share of samples off A's code grid and on A's
      empty codes; a classifier predicts interdrone_present.
  Controls: V1 a 0.5 dB level lift planted in the examples with a message (W1's features) must
      be caught; V4a the stream WITH the messages must be found (W1's features); V4b the
      messages before the rounding must be found by W3's features.

Statistics: a gradient-boosted classifier (scikit-learn), 5 folds split by recording pair,
out-of-fold scores; AUC with a 95% interval from a bootstrap over pairs; the margin delta =
max(0.05, 2 x the 97.5th percentile of |AUC - 0.5| over label-shuffled runs: room for
the interval's own width). Equivalent to chance =
the whole interval inside 0.5 +- delta; caught = the interval's low end above 0.5 + delta.

Two steps, so the rules are fixed before the run (from src):
  python ../scripts/check_whole_dataset.py --write-rules      rules only: commit the file
  python ../scripts/check_whole_dataset.py                    the build, the checks, the report
"""
import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402
from swarmrf.realism.measure import json_ready                          # noqa: E402

STEP = "whole_dataset_shortcuts"
TITLE = "Whole-dataset shortcut checks (Member 1)"
CONFIG = os.path.join("..", "configs", "whole_dataset_check.yaml")
CATALOG = "corpus_catalog.csv"
SEED = 20261220            # classifier, folds, shuffles, bootstrap, window choice (not the build)
N_FOLDS = 5
N_PERM = 100
N_BOOT = 1000
DELTA_MIN = 0.05           # an AUC of 0.45-0.55 counts as chance level (a small effect)
QUIET_BINS = 5             # W1: quiet-time groups (quantiles of the examples' quiet share)
PLANT_DB = 0.5             # V1: the level lift planted (the re-snap's worst miss, A6)
BLOCK = 600                # 10 us blocks for the power features
NFFT = 256
WIN_S = 1e-4               # W2b: 0.1 ms windows
MATCH = 1.25               # W2b: a far window matches a near one within this factor of distance
GRID_TOL = 0.01            # a value is on a code when within 1/100 code of it (as A6)

RULES = [
    {"check": "W1 label leak (invisible messages), quiet-matched",
     "metric": "per example, features of the stream before our messages (power level and its spread over 10 us "
               "blocks, also relative to A's measured floor; busy share; kurtosis; 16-band spectrum shape; DC; "
               "mirror ratio); classifier -> interdrone_present; AUC over example pairs in the same quiet-time "
               f"group ({QUIET_BINS} quantile groups of the example's quiet share)",
     "rule": "PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max(0.05, 2 x the 97.5th "
             f"percentile of |AUC - 0.5| over {N_PERM} label-shuffled runs)); the plain AUC is reported (team "
             "decision)"},
    {"check": "W2a untouched samples (exact)",
     "metric": "per pair: samples outside B's activity region and outside our messages where the final stream "
               "differs from recording A (bit for bit)",
     "rule": "0 in every pair"},
    {"check": "W2b background around messages",
     "metric": "0.1 ms windows just before and after each message (quiet, no other message) vs windows in gaps "
               f"without a message, matched on the distance to the nearest drone activity (within x{MATCH}); "
               "the W1 features of the final stream; classifier -> near / far",
     "rule": "PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs)"},
    {"check": "W3 12-bit grid (rounding on)",
     "metric": "per example, share of samples off A's 12-bit codes and share on A's empty codes, final stream; "
               "classifier -> interdrone_present",
     "rule": "PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs)"},
    {"check": "V1 planted leak caught",
     "metric": f"W1 with a {PLANT_DB} dB level lift on the examples holding a message",
     "rule": "caught: the 95% interval's low end above 0.5 + W1's delta (else W1 cannot see a leak this size: FAIL)"},
    {"check": "V4a visible messages found",
     "metric": "W1's features of the final stream (with the messages), plain AUC",
     "rule": "found: the 95% interval's low end above 0.5 + W1's delta"},
    {"check": "V4b rounding off found",
     "metric": "W3's features of the stream with the messages BEFORE the 12-bit rounding",
     "rule": "found: the 95% interval's low end above 0.5 + W3's delta"},
]


# ---------------------------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------------------------
IQ_NAMES = (["power_db", "block_p10_db", "block_p50_db", "block_p90_db", "block_sd_db", "busy_share",
             "p10_over_floor_db", "p50_over_floor_db", "power_over_floor_db", "kurt_i", "kurt_q", "dc_db",
             "mirror"] + [f"band{k:02d}" for k in range(16)])
CODE_NAMES = ["off_grid_share", "empty_code_share"]


def _db(v):
    return 10 * np.log10(np.maximum(v, 1e-30))


def iq_features(x, fs, floor=None):
    """IQ-only features of one example or window (see IQ_NAMES)."""
    x = np.asarray(x, np.complex64)
    p = (x.real.astype(np.float64) ** 2 + x.imag.astype(np.float64) ** 2)
    nb = max(1, len(p) // BLOCK)
    bp = _db(p[:nb * BLOCK].reshape(nb, -1).mean(axis=1)) if len(p) >= BLOCK else _db(np.array([p.mean()]))
    p10, p50, p90 = np.percentile(bp, [10, 50, 90])
    mean_db = float(_db(p.mean()))
    fl = _db(floor) if floor else 0.0

    def kurt(v):
        v = v.astype(np.float64) - v.mean()
        s2 = np.mean(v ** 2)
        return float(np.mean(v ** 4) / s2 ** 2 - 3.0) if s2 > 0 else 0.0

    dc = float(_db(abs(complex(x.mean())) ** 2 / max(p.mean(), 1e-30)))
    k = len(x) // NFFT
    if k >= 1:
        fr = x[:k * NFFT].reshape(k, NFFT) * np.hanning(NFFT).astype(np.float32)
        X = np.fft.fft(fr, axis=1)
        P = np.mean(np.abs(X) ** 2, axis=0)
        Ps = np.fft.fftshift(P)
        bands = _db(Ps.reshape(16, -1).sum(axis=1) / max(Ps.sum(), 1e-30))
        f = np.fft.fftfreq(NFFT, 1 / fs) / 1e6
        pos = np.flatnonzero((f >= 0.6) & (f <= 2.2))
        neg = (NFFT - pos) % NFFT
        num = np.sum(X[:, pos] * X[:, neg])
        den = np.sum(np.abs(X[:, pos]) ** 2 + np.abs(X[:, neg]) ** 2)
        mirror = float(abs(num) / den) if den > 0 else 0.0
    else:
        bands, mirror = np.zeros(16), 0.0
    return np.array([mean_db, p10, p50, p90, float(np.std(bp)), float(np.mean(bp > p50 + 6.0)),
                     p10 - fl, p50 - fl, mean_db - fl, kurt(x.real), kurt(x.imag), dc, mirror, *bands])


def code_features(x, conv):
    """Share of samples off A's code grid, and on A's empty codes (see CODE_NAMES)."""
    ci, cq = conv.to_codes(np.asarray(x))
    ki, kq = np.rint(ci), np.rint(cq)
    off = (np.abs(ci - ki) > GRID_TOL) | (np.abs(cq - kq) > GRID_TOL)
    emp = np.zeros(len(ci), bool)
    for k, c in ((ki, "i"), (kq, "q")):
        e = conv.ch[c].empty
        if e:
            emp |= np.isin(k.astype(np.int64), np.fromiter(e, np.int64))
    emp &= ~off
    return np.array([float(off.mean()), float(emp.mean())])


# ---------------------------------------------------------------------------------------------
# windows and the exact check
# ---------------------------------------------------------------------------------------------
def message_mask(n, insertions):
    m = np.zeros(n, bool)
    for r in insertions:
        if r.get("inserted"):
            m[max(0, int(r["pkt_start"])):min(n, int(r["pkt_end"]))] = True
    return m


def untouched_differences(final, a, mask_b, insertions):
    """W2a: (samples outside B's region and our messages that differ from A, how many checked)."""
    n = len(final)
    keep = ~np.asarray(mask_b[:n], bool) & ~message_mask(n, insertions)
    fa, aa = np.asarray(final[:n]), np.asarray(a[:n])
    if fa.dtype == aa.dtype == np.complex64:
        diff = fa.view(np.uint64)[keep] != aa.view(np.uint64)[keep]
    else:
        diff = fa[keep] != aa[keep]
    return int(diff.sum()), int(keep.sum())


def _distance(w0, w1, act_idx):
    """Samples from window [w0, w1) to the nearest active sample (inf when none)."""
    if act_idx.size == 0:
        return np.inf
    j = np.searchsorted(act_idx, w0)
    d = np.inf
    if j > 0:
        d = min(d, w0 - act_idx[j - 1])
    j2 = np.searchsorted(act_idx, w1)
    if j2 < act_idx.size:
        d = min(d, act_idx[j2] - w1 + 1)
    return float(d)


def near_far_windows(n, act, insertions, fs, rng):
    """W2b: matched (near, far) window starts. Near = just before / after each message, fully quiet
    and touching no other message; far = in gaps without a message, the one closest in distance
    to the nearest activity (within MATCH), each far window used once."""
    L = int(round(WIN_S * fs))
    act = np.asarray(act[:n], bool)
    act_idx = np.flatnonzero(act)
    msg = message_mask(n, insertions)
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
                    near.append((w0, _distance(w0, w0 + L, act_idx)))
    far = []
    for r in insertions:
        if not r.get("inserted"):
            s, e = int(r["gap_start"]), int(r["gap_end"])
            for w0 in range(s, e - L + 1, L):
                if clean(w0):
                    far.append((w0, _distance(w0, w0 + L, act_idx)))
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
        if ratio[j] <= np.log(MATCH):
            used[j] = True
            pn.append(int(w0))
            pf.append(int(far[j, 0]))
    return pn, pf


# ---------------------------------------------------------------------------------------------
# the statistics
# ---------------------------------------------------------------------------------------------
def auc(y, s, strata=None):
    """AUC (ties count half). With strata: only pairs of examples in the same stratum count."""
    y = np.asarray(y, bool)
    s = np.asarray(s, float)
    if strata is None:
        strata = np.zeros(len(y), int)
    from scipy.stats import rankdata
    num = den = 0.0
    for g in np.unique(strata):
        k = strata == g
        yy, ss = y[k], s[k]
        npos, nneg = int(yy.sum()), int((~yy).sum())
        if npos == 0 or nneg == 0:
            continue
        r = rankdata(ss)
        num += r[yy].sum() - npos * (npos + 1) / 2
        den += npos * nneg
    return float(num / den) if den > 0 else float("nan")


def oof_scores(X, y, groups, seed, n_folds=N_FOLDS):
    """Out-of-fold scores of a gradient-boosted classifier, folds split by group."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import GroupKFold
    X, y, groups = np.asarray(X, float), np.asarray(y, bool), np.asarray(groups)
    s = np.full(len(y), 0.5)
    k = min(n_folds, len(np.unique(groups)))
    if k < 2 or y.all() or not y.any():
        return s
    for tr, te in GroupKFold(n_splits=k).split(X, y, groups):
        if y[tr].all() or not y[tr].any():
            s[te] = y[tr].mean()
            continue
        if np.ptp(X[tr], axis=0).max() == 0:        # nothing to learn from
            s[te] = 0.5
            continue
        m = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.1, random_state=seed)
        m.fit(X[tr], y[tr])
        s[te] = m.predict_proba(X[te])[:, 1]
    return s


def boot_interval(y, s, groups, strata, rng, n_boot=N_BOOT):
    """95% interval of the AUC, resampling whole groups (pairs)."""
    groups = np.asarray(groups)
    ug = np.unique(groups)
    idx = {g: np.flatnonzero(groups == g) for g in ug}
    vals = []
    for _ in range(n_boot):
        pick = rng.choice(ug, size=len(ug), replace=True)
        ii = np.concatenate([idx[g] for g in pick])
        v = auc(y[ii], s[ii], None if strata is None else strata[ii])
        if np.isfinite(v):
            vals.append(v)
    if len(vals) < 0.9 * n_boot:
        return None
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def assess(X, y, groups, seed, strata=None, n_perm=N_PERM, n_boot=N_BOOT, also_plain=False):
    """The classifier check: AUC (strata: within the strata), its interval, delta from shuffled runs."""
    rng = np.random.default_rng(seed)
    y = np.asarray(y, bool)
    s = oof_scores(X, y, groups, seed)
    out = {"n": int(len(y)), "n_pos": int(y.sum()), "n_groups": int(len(np.unique(groups))),
           "auc": auc(y, s, strata), "interval": boot_interval(y, s, groups, strata, rng, n_boot)}
    if also_plain:
        out["auc_plain"] = auc(y, s)
        out["interval_plain"] = boot_interval(y, s, groups, None, rng, n_boot)
    if n_perm:
        null = [abs(auc(yp, oof_scores(X, yp, groups, seed), strata) - 0.5)
                for yp in (rng.permutation(y) for _ in range(n_perm))]
        out["null_abs_975"] = float(np.percentile(null, 97.5))
        out["delta"] = max(DELTA_MIN, 2 * out["null_abs_975"])
    return out


def within(res, delta):
    iv = res.get("interval")
    return iv is not None and 0.5 - delta <= iv[0] and iv[1] <= 0.5 + delta


def caught(res, delta):
    iv = res.get("interval")
    return iv is not None and iv[0] > 0.5 + delta


def quiet_groups(q, bins=QUIET_BINS):
    edges = np.unique(np.quantile(q, np.linspace(0, 1, bins + 1)[1:-1]))
    return np.searchsorted(edges, q, side="right")


# ---------------------------------------------------------------------------------------------
# collecting per pair (the on_pair hook)
# ---------------------------------------------------------------------------------------------
class Collector:
    """Gathers, per pair, the features of every example and window (no stream is kept)."""

    def __init__(self, cfg, seed=SEED, floors=None, converters=None, log=print):
        self.cfg, self.rng, self.log = cfg, np.random.default_rng(seed), log
        self.floors, self.converters = floors or {}, converters or {}
        self.ex = {k: [] for k in ("bg", "bg_plant", "final", "code", "code_unrounded")}
        self.y, self.quiet, self.group = [], [], []
        self.win, self.win_y, self.win_group = [], [], []
        self.w2a = []
        self.code_totals = {"final": np.zeros(2), "unrounded": np.zeros(2)}

    def _floor(self, name):
        if name not in self.floors:
            from swarmrf.realism.params import load_measurements
            self.floors[name] = float(load_measurements(self.cfg.receiver_flaws_dir, name)["floor_power"])
        return self.floors[name]

    def _conv(self, name):
        if name not in self.converters:
            from swarmrf.realism.converter import load_converter
            self.converters[name] = load_converter(self.cfg.adc_converter_dir, name)
        return self.converters[name]

    def __call__(self, pair_id, parts):
        t0 = time.time()
        fs = float(parts["fs"])
        floor, conv = self._floor(parts["name_a"]), self._conv(parts["name_a"])
        bg, fin, unr = parts["background"], parts["final"], parts["unrounded"]
        n = len(fin)
        act = (np.asarray(parts["mask_a"][:n], bool) | np.asarray(parts["mask_b"][:n], bool))
        gain = 10 ** (PLANT_DB / 20)
        for r in parts["rows"]:
            s, e = int(r["start_sample"]), int(r["end_sample"])
            lab = bool(r["interdrone_present"])
            fb = iq_features(bg[s:e], fs, floor)
            self.ex["bg"].append(fb)
            self.ex["bg_plant"].append(iq_features(bg[s:e] * np.float32(gain), fs, floor) if lab else fb)
            self.ex["final"].append(iq_features(fin[s:e], fs, floor))
            cf, cu = code_features(fin[s:e], conv), code_features(unr[s:e], conv)
            self.ex["code"].append(cf)
            self.ex["code_unrounded"].append(cu)
            self.code_totals["final"] += cf
            self.code_totals["unrounded"] += cu
            self.y.append(lab)
            self.quiet.append(1.0 - float(act[s:e].mean()))
            self.group.append(pair_id)
        bad, checked = untouched_differences(fin, parts["a"], parts["mask_b"], parts["insertions"])
        self.w2a.append({"pair": pair_id, "differ": bad, "checked": checked})
        near, far = near_far_windows(n, act, parts["insertions"], fs, self.rng)
        L = int(round(WIN_S * fs))
        for lab, starts in ((True, near), (False, far)):
            for w0 in starts:
                self.win.append(iq_features(fin[w0:w0 + L], fs, floor))
                self.win_y.append(lab)
                self.win_group.append(pair_id)
        self.log(f"  [{pair_id}] {len(parts['rows'])} examples, {len(near)} matched window pairs, "
                 f"W2a {bad} of {checked} differ ({time.time() - t0:.0f} s)")


def judge(col, seed=SEED, n_perm=N_PERM, n_boot=N_BOOT):
    """Rows of the report and the evidence, from a filled Collector."""
    y, g = np.array(col.y, bool), np.array(col.group)
    strata = quiet_groups(np.array(col.quiet))
    ev = {"n_examples": int(len(y)), "n_with_message": int(y.sum()), "n_pairs": int(len(np.unique(g))),
          "quiet_group_edges": [float(v) for v in np.unique(np.quantile(col.quiet, np.linspace(0, 1, QUIET_BINS + 1)))],
          "share_with_message_per_quiet_group": [float(y[strata == k].mean()) if np.any(strata == k) else None
                                                 for k in range(QUIET_BINS)],
          "code_share_means": {k: (v / max(len(y), 1)).tolist() for k, v in col.code_totals.items()},
          "w2a": col.w2a, "feature_names": {"iq": IQ_NAMES, "code": CODE_NAMES}}
    w1 = assess(np.array(col.ex["bg"]), y, g, seed, strata, n_perm, n_boot, also_plain=True)
    plant = assess(np.array(col.ex["bg_plant"]), y, g, seed, strata, 0, n_boot)
    vis = assess(np.array(col.ex["final"]), y, g, seed, None, 0, n_boot)
    w3 = assess(np.array(col.ex["code"]), y, g, seed, None, n_perm, n_boot)
    w3off = assess(np.array(col.ex["code_unrounded"]), y, g, seed, None, 0, n_boot)
    wy, wg = np.array(col.win_y, bool), np.array(col.win_group)
    w2b = (assess(np.array(col.win), wy, wg, seed, None, n_perm, n_boot) if wy.any() and (~wy).any()
           else {"n": int(len(wy)), "auc": float("nan"), "interval": None, "delta": DELTA_MIN})
    ev.update({"W1": w1, "V1_plant": plant, "V4a_visible": vis, "W3": w3, "V4b_unrounded": w3off, "W2b": w2b})

    def row(check, res, delta, ok, note, plain=False):
        a = res.get("auc_plain" if plain else "auc")
        iv = res.get("interval_plain" if plain else "interval")
        return {"check": check, "recording": f"{ev['n_pairs']} pairs", "value": a, "interval": iv,
                "margin": f"0.5 +- {delta:.3f}", "result": "PASS" if ok else "FAIL", "note": note}

    d1, d3, d2 = w1["delta"], w3["delta"], w2b.get("delta", DELTA_MIN)
    rows = [row("W1 quiet-matched", w1, d1, within(w1, d1),
                f"{w1['n']} examples, {w1['n_pos']} with a message; AUC within quiet-time groups"),
            {**row("W1 plain (reported)", w1, d1, True, "all examples together (team decision on the quiet "
                   "effect)", plain=True), "result": "reported", "expected": "reported"}]
    for p in col.w2a:
        rows.append({"check": "W2a untouched", "recording": p["pair"], "value": p["differ"], "interval": None,
                     "margin": "0", "result": "PASS" if p["differ"] == 0 else "FAIL",
                     "note": f"{p['checked']} samples checked"})
    rows += [row("W2b around messages", w2b, d2, within(w2b, d2),
                 f"{w2b.get('n', 0)} windows ({int(wy.sum())} near, {int((~wy).sum())} far, matched)"),
             row("W3 12-bit grid", w3, d3, within(w3, d3),
                 "mean share off grid / on empty codes: " + ", ".join(f"{v:.2e}" for v in ev["code_share_means"]["final"])),
             row("V1 planted leak caught", plant, d1, caught(plant, d1), f"{PLANT_DB} dB lift on the examples "
                 "with a message, W1's features, quiet-matched"),
             row("V4a visible messages found", vis, d1, caught(vis, d1), "W1's features of the final stream"),
             row("V4b rounding off found", w3off, d3, caught(w3off, d3),
                 "mean share off grid / on empty codes before rounding: "
                 + ", ".join(f"{v:.2e}" for v in ev["code_share_means"]["unrounded"]))]
    return rows, ev


# ---------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--config", default=CONFIG)
    ap.add_argument("--catalog", default=CATALOG)
    ap.add_argument("--dry-run", action="store_true",
                    help="build ONE pair and compute its features: prints the time and memory, no numbers judged")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--n-perm", type=int, default=N_PERM)
    ap.add_argument("--out", default=None, help="report file (default docs/validation/<step>.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run this script again "
              "without --write-rules.")
        return None
    if not a.dry_run:                  # rules first: refuse before the long build, not after it
        fp, _ = gates._read_rules_file(gates._report_path(STEP, a.out))
        if fp is None or fp != gates.rules_fingerprint(RULES):
            raise SystemExit("no committed rules for this check (or they differ): run --write-rules, commit "
                             "the file, then run again")
    cfg = Config.from_yaml(a.config)
    if cfg.background_mode != "one_real" or not cfg.adc_bits or not cfg.receiver_flaws_dir:
        raise SystemExit("the check needs background_mode one_real, adc_bits and receiver_flaws_dir in the config")
    from swarmrf.assembly import run_batch
    if a.dry_run:                      # a crash test: no AUC is computed or shown
        col = Collector(cfg, a.seed, log=lambda m: print(m.split(", W2a")[0]))
        t0 = time.time()
        run_batch(a.catalog, cfg, None, max_pairs=1, on_pair=col)
        print(f"Dry run: 1 pair built and its features computed in {time.time() - t0:.0f} s. Nothing judged.")
        return None
    col = Collector(cfg, a.seed)
    t0 = time.time()
    run_batch(a.catalog, cfg, None, on_pair=col)
    print(f"Build and features: {time.time() - t0:.0f} s. Judging ...")
    rows, ev = judge(col, a.seed, a.n_perm)
    data = (f"The pipeline's own build (assembly.run_batch, no files written) of {ev['n_pairs']} pairs from the "
            f"catalog, config {os.path.basename(a.config)}: {ev['n_examples']} examples of {cfg.example_ms:g} ms, "
            f"{ev['n_with_message']} holding a message. Share of examples with a message per quiet-time group "
            f"(quietest last): {', '.join('-' if v is None else f'{v:.2f}' for v in ev['share_with_message_per_quiet_group'])}.")
    w1 = ev["W1"]
    effect = (f"W1 AUC {w1['auc']:.3f} quiet-matched, {w1['auc_plain']:.3f} plain; W2b {ev['W2b']['auc']:.3f}; "
              f"W3 {ev['W3']['auc']:.3f}; planted {PLANT_DB} dB {ev['V1_plant']['auc']:.3f}; visible "
              f"{ev['V4a_visible']['auc']:.3f}; rounding off {ev['V4b_unrounded']['auc']:.3f}.")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect, "seed": a.seed,
        "config": os.path.basename(a.config) + f" (dataset seed {cfg.seed})",
        "measured": ["the dataset as the pipeline builds it (the 12 recordings, all pairs)"],
        "assumed": ["a gradient-boosted classifier on these features stands for 'a model'; a stronger model "
                    "(e.g. a network on the raw IQ) could find what these features miss"],
        "notes": ("Not here: B's noise shape vs A's (Member 4's A1 noise-shape test) and B's receiver fingerprint "
                  "inside its bursts (a stated limit). Folds and the bootstrap use the pair as the unit; pairs "
                  "share recordings, so the interval is somewhat narrow. W1's quiet effect: see the plain AUC and "
                  "the share with a message per quiet-time group."),
        "fix": "find the side effect (the feature that carries it) before changing anything"}, a.out)
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), f"{STEP}_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


if __name__ == "__main__":
    main()

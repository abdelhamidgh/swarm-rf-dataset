"""
validate_noise.py

Checks whether the fitted background noise behaves like the real noise of our
recordings. It works directly on the conditioned recordings (corpus/), so no
dataset rebuild is needed, and it only uses quiet time that the noise models
never saw (the fit script uses the first --skip-ms of each recording's quiet time).

Test A - can a classifier tell real noise from fitted noise?
    Cuts 1 ms pieces of real quiet noise and makes fitted (and white) noise
    pieces of the same length and the same power. A classifier then tries to
    tell them apart, using one group of features at a time (spectrum, I/Q,
    amplitude shape, power changes over time, 0 Hz spike, converter steps).
    About 50% = it cannot tell them apart; near 100% = easy to tell apart.

Test B - does detection behave the same?
    Puts the same simulated messages, at the same places, into real noise and
    into fitted (and white) noise of the same power, at a range of SNRs, and
    scores the dataset's own baseline detector (the five validation features,
    logistic regression; the classifier is trained and tested on different
    recordings). Also trains on fitted noise and tests on real noise.

Run from the src folder:
    python ../scripts/validate_noise.py
Results go to noise_validation/ (report, tables, figures).
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.config import Config                                          # noqa: E402
from swarmrf.io import load_conditioned, read_catalog                      # noqa: E402
from swarmrf.noise import awgn                                             # noqa: E402
from swarmrf.noise_model import (FittedNoise, even_box_copy, measure_steps,  # noqa: E402
                                 model_file_name, quiet_segments, recording_model_names,
                                 clean_like_fit)
from swarmrf.synthesis import generate_packet                              # noqa: E402
from swarmrf.validation import _features as detector_features              # noqa: E402

GROUPS = ["spectrum", "iq", "amplitude", "time", "dc", "levels"]
KINDS = ["fitted", "fitted_v1", "white"]          # fitted_v1 = the same model without 0 Hz and steps


def without_new_parts(m):
    """The same model as a version-1 model: no 0 Hz offset or hump, no converter steps.
    A version-2 spectrum has the converter's rounding floor taken out, so put it back.
    A model with the (experimental) uneven boxes first gets its spectrum from before the box
    correction (noise_model.even_box_copy), or the comparison is unfair to the old model."""
    m = even_box_copy(m)
    f = getattr(m, "q_step", 0.0) ** 2 / 6
    psd = m.psd * (1 - f) + f if f > 0 else m.psd
    return FittedNoise(psd, m.q_gain, m.iq_phase, m.wobble_sigma, m.wobble_ms, m.fs_hz,
                       m.info, m.wobble_sigmas)


def real_finish(y, chunk):
    """Round real noise plus a message onto the chunk's own converter grid, as the real
    receiver would have; unchanged when the chunk has no regular grid."""
    step, oi, oq = measure_steps([chunk])
    if step <= 0:
        return y
    s = step * np.sqrt(np.mean(np.abs(chunk.astype(np.complex128)) ** 2))
    re = (np.round(y.real / s - oi) + oi) * s
    im = (np.round(y.imag / s - oq) + oq) * s
    return (re + 1j * im).astype(np.complex64)
GROUP_TEXT = {
    "spectrum": "spectrum shape (62 bins, the 2 around 0 Hz left out)",
    "iq": "I/Q balance (gain ratio, correlation)",
    "amplitude": "amplitude shape (kurtosis, tails)",
    "time": "power changes over time (wobble, packets)",
    "dc": "0 Hz spike (power at the centre)",
    "levels": "converter steps (number of distinct values)",
}


# ----------------------------------------------------------------------------- pieces
def unseen_quiet(iq, mask, fs, skip_ms):
    """Quiet stretches AFTER the first `skip_ms` of quiet time (which the fit used)."""
    out, total, cap = [], 0, int(skip_ms * 1e-3 * fs)
    for s, e in quiet_segments(mask, fs):
        if total < cap:                      # the fit script takes whole stretches until it passes cap
            total += e - s
            continue
        out.append(np.array(iq[s:e], dtype=np.complex64))
    return out


def chunks(pieces, n, max_chunks, rng, groups=None):
    """Up to `max_chunks` pieces of exactly n samples, spread over all stretches.
    Returns (chunks, group) - chunks from one stretch share a group. `groups` gives each
    piece's original quiet stretch when the pieces were cut out of stretches (band signals,
    packets), so slices of one stretch never land in both training and test folds."""
    cand = [(k, a) for k, p in enumerate(pieces) for a in range(0, len(p) - n + 1, n)]
    if not cand:
        return [], []
    pick = rng.choice(len(cand), size=min(max_chunks, len(cand)), replace=False)
    pick.sort()
    g = (lambda k: groups[k]) if groups is not None else (lambda k: k)
    return [pieces[cand[i][0]][cand[i][1]:cand[i][1] + n] for i in pick], [g(cand[i][0]) for i in pick]


# ----------------------------------------------------------------------------- test A features
def feats(x, fs):
    """Features of one noise piece, by group. All are independent of the piece's power."""
    import scipy.signal as sig
    from scipy.stats import kurtosis
    i, q = x.real.astype(np.float64), x.imag.astype(np.float64)
    p = i * i + q * q
    pm = p.mean() + 1e-30
    f, P = sig.welch(x, fs=fs, nperseg=256, return_onesided=False, detrend=False)
    P = np.fft.fftshift(P)
    P = P / (P.mean() + 1e-30)
    spec = 10 * np.log10(P.reshape(64, 4).mean(axis=1) + 1e-12)
    spec = np.r_[spec[:31], spec[33:]]                           # 0 Hz is its own group ("dc")
    c = len(P) // 2
    dc = 10 * np.log10(P[c] / (np.median(np.r_[P[c - 12:c - 3], P[c + 4:c + 13]]) + 1e-30))
    win = 3600                                                    # 0.06 ms at 60 MS/s
    wp = p[: len(p) // win * win].reshape(-1, win).mean(axis=1) / pm
    a = np.sqrt(p / pm)
    out = {
        "iq": [np.log(q.std() / (i.std() + 1e-30)), np.corrcoef(i, q)[0, 1]],
        "amplitude": [kurtosis(i), kurtosis(q), np.percentile(a, 99), np.percentile(a, 99.9), np.mean(a > 3)],
        "time": [wp.std(), np.log(wp.max() + 1e-30), np.log(np.median(wp) + 1e-30)],
        "dc": [dc],
        "levels": [np.log(len(np.unique(i)))],
        "spectrum": list(spec),
    }
    return out


def group_matrix(rows, groups):
    return np.array([sum((r[g] for g in groups), []) for r in rows], dtype=np.float64)


def two_sample(real_f, other_f, groups_real, groups_other, use_groups, folds=5, seed=0):
    """Balanced accuracy of telling `other` from `real`, by grouped cross-validation."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import balanced_accuracy_score
    X = np.vstack([group_matrix(real_f, use_groups), group_matrix(other_f, use_groups)])
    y = np.r_[np.zeros(len(real_f)), np.ones(len(other_f))]
    g = np.r_[groups_real, groups_other]
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    k = min(folds, len(np.unique(g)))
    if k < 2:
        return np.nan
    pred = np.zeros_like(y)
    for tr, te in GroupKFold(n_splits=k).split(X, y, g):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
        clf.fit(X[tr], y[tr])
        pred[te] = clf.predict(X[te])
    return balanced_accuracy_score(y, pred)


# ----------------------------------------------------------------------------- test B
def detection_scores(F, y, rec, train_kind, test_kind):
    """Balanced accuracy of the baseline detector: train on `train_kind` noise and test on
    `test_kind` noise, never on the same recording (4-fold, grouped by recording)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import balanced_accuracy_score
    k = min(4, len(np.unique(rec)))
    pred = np.zeros_like(y)
    for tr, te in GroupKFold(n_splits=k).split(F[train_kind], y, rec):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))
        clf.fit(F[train_kind][tr], y[tr])
        pred[te] = clf.predict(F[test_kind][te])
    return balanced_accuracy_score(y, pred)


def verdict_a(acc):
    if np.isnan(acc):
        return "-"
    if acc < 0.60:
        return "cannot tell apart"
    if acc < 0.75:
        return "partly different"
    if acc < 0.90:
        return "clearly different"
    return "very different"


# ----------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate the fitted noise against real recorded noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model", help="folder with the fitted models")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0,
                    help="quiet time the fit used per recording (fit script --max-ms); skipped here")
    ap.add_argument("--chunk-ms", type=float, default=1.0, help="length of each noise piece")
    ap.add_argument("--chunks", type=int, default=300, help="noise pieces per recording")
    ap.add_argument("--snr", type=float, nargs="+", default=[20, 10, 5, 0, -5, -10, -15, -20])
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cfg = Config()
    rng = np.random.default_rng(a.seed)
    cat = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(cat)
    os.makedirs(a.out, exist_ok=True)

    A_rows, B_feats, B_meta = [], {k: [] for k in ["real"] + KINDS}, []
    level_rows = []
    print(f"Validating the fitted noise on {len(cat)} recording(s), using quiet time after the first "
          f"{a.skip_ms:g} ms (never seen by the models).")
    for r_i, (name, (_, r)) in enumerate(zip(names, cat.iterrows())):
        mpath = os.path.join(a.models, model_file_name(name))
        if not os.path.exists(mpath):
            print(f"  {name}: no model in '{a.models}', skipped")
            continue
        model = FittedNoise.load(mpath)
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        n = int(round(a.chunk_ms * 1e-3 * fs))
        raw = unseen_quiet(iq, mask, fs, a.skip_ms)
        del iq, mask
        clean, origin, bs, ev = clean_like_fit(raw, fs, model)   # cleaned as this model was fitted
        raw_c, raw_g = chunks(raw, n, a.chunks, rng)
        cln_c, cln_g = chunks(clean, n, a.chunks, rng, groups=origin)
        if len(raw_c) < 20 or len(cln_c) < 20:
            print(f"  {name}: only {len(raw_c)} unseen 1 ms pieces as recorded and {len(cln_c)} after the "
                  f"band and packet cuts (at least 20 each needed), skipped")
            continue
        unseen_ms = sum(map(len, raw)) / fs * 1e3
        q_power = float(np.median([np.mean(np.abs(c) ** 2) for c in cln_c]))
        level_rows.append({"recording": name, "drone": r["drone_model"], "unseen_quiet_ms": round(unseen_ms, 1),
                           "band_signal_cut_pct": round(100 * bs["removed_fraction"], 1),
                           "quiet_power_db_vs_message": round(10 * np.log10(q_power / cfg.msg_power), 1),
                           "other_radio_share_pct": round(100 * ev["removed_fraction"], 1)})

        # ---- test A: real vs fitted / white, same length and power, piece by piece
        old = without_new_parts(model)

        def gen_like(cs, kind):
            out = []
            for c in cs:
                pw = float(np.mean(np.abs(c) ** 2))
                if kind == "fitted":
                    out.append(model.generate_finished(len(c), pw, rng, fs=fs))
                elif kind == "fitted_v1":
                    out.append(old.generate(len(c), pw, rng, fs=fs))
                else:
                    out.append(awgn(len(c), pw, rng))
            return out
        f_cln = [feats(c, fs) for c in cln_c]
        f_raw = [feats(c, fs) for c in raw_c]
        f_fit = [feats(c, fs) for c in gen_like(cln_c, "fitted")]
        f_old = [feats(c, fs) for c in gen_like(cln_c, "fitted_v1")]
        f_fit_raw = [feats(c, fs) for c in gen_like(raw_c, "fitted")]
        f_wht = [feats(c, fs) for c in gen_like(cln_c, "white")]
        g_cln, g_raw = np.array(cln_g), np.array(raw_g)
        for compare, real_f, other_f, gr in [("fitted vs real (signals cut out)", f_cln, f_fit, g_cln),
                                             ("old fitted vs real (signals cut out)", f_cln, f_old, g_cln),
                                             ("fitted vs real (as recorded)", f_raw, f_fit_raw, g_raw),
                                             ("white vs real (signals cut out)", f_cln, f_wht, g_cln)]:
            row = {"recording": name, "comparison": compare, "n_pieces": len(real_f),
                   "n_stretches": len(set(gr.tolist()))}
            for grp in GROUPS:
                row[grp] = two_sample(real_f, other_f, gr, gr, [grp])
            row["all_but_levels"] = two_sample(real_f, other_f, gr, gr, [g for g in GROUPS if g != "levels"])
            row["all"] = two_sample(real_f, other_f, gr, gr, GROUPS)
            A_rows.append(row)

        # ---- test B: same messages in real, fitted and white noise of the same power
        for c in raw_c:                                 # test B: real noise as recorded
            pw = float(np.mean(np.abs(c) ** 2))
            noise = {"real": c.astype(np.complex64),
                     "fitted": model.generate(len(c), pw, rng, fs=fs),
                     "fitted_v1": old.generate(len(c), pw, rng, fs=fs),
                     "white": awgn(len(c), pw, rng)}
            has = bool(rng.random() < 0.5)
            pkt, start = None, 0
            if has:
                pkt, _ = generate_packet(cfg, rng, fs)
                pkt = pkt[: len(c)]
                start = int(rng.integers(0, len(c) - len(pkt) + 1))
            for snr in a.snr:
                amp = np.sqrt(pw * 10 ** (snr / 10))                 # message power over this piece's noise power
                for kind, x in noise.items():
                    y = x.copy()
                    if has:
                        y[start:start + len(pkt)] += (amp * pkt).astype(np.complex64)
                    if kind == "fitted":                        # the receiver rounds signal + noise
                        y = model.finish(y, pw)
                    elif kind == "real" and has:
                        y = real_finish(y, c)
                    B_feats[kind].append(detector_features(y, fs))
            for snr in a.snr:
                B_meta.append({"recording": name, "rec_index": r_i, "snr_db": snr, "has_message": has})
        print(f"  {name}: {unseen_ms:.0f} ms of unseen quiet time, {len(raw_c)} pieces; "
              f"fitted vs real, all features: {A_rows[-4]['all']*100:.0f}% (old model "
              f"{A_rows[-3]['all']*100:.0f}%), without converter steps: {A_rows[-4]['all_but_levels']*100:.0f}% "
              f"(old {A_rows[-3]['all_but_levels']*100:.0f}%)")

    if not A_rows:
        raise SystemExit("No recording could be tested.")

    # ---------------------------------------------------------------- tables
    A = pd.DataFrame(A_rows)
    A.round(3).to_csv(os.path.join(a.out, "test_a_real_vs_generated.csv"), index=False)
    pd.DataFrame(level_rows).to_csv(os.path.join(a.out, "real_noise_levels.csv"), index=False)

    meta = pd.DataFrame(B_meta)
    # B_feats rows are in order (piece, snr) for every kind; meta was appended per piece after the snr loop
    F_all = {k: np.array(v) for k, v in B_feats.items()}
    b_rows = []
    for snr in a.snr:
        sel = (meta.snr_db == snr).to_numpy()
        y = meta.has_message.to_numpy()[sel].astype(int)
        rec = meta.rec_index.to_numpy()[sel]
        F = {k: v[sel] for k, v in F_all.items()}
        b_rows.append({"snr_db": snr,
                       "real": detection_scores(F, y, rec, "real", "real"),
                       "fitted": detection_scores(F, y, rec, "fitted", "fitted"),
                       "fitted_v1": detection_scores(F, y, rec, "fitted_v1", "fitted_v1"),
                       "white": detection_scores(F, y, rec, "white", "white"),
                       "train_fitted_test_real": detection_scores(F, y, rec, "fitted", "real"),
                       "train_fitted_v1_test_real": detection_scores(F, y, rec, "fitted_v1", "real"),
                       "train_white_test_real": detection_scores(F, y, rec, "white", "real")})
    B = pd.DataFrame(b_rows)
    B.round(4).to_csv(os.path.join(a.out, "test_b_detection.csv"), index=False)

    # ---------------------------------------------------------------- figures
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    cols = GROUPS + ["all_but_levels", "all"]
    labels = [GROUP_TEXT[g].split(" (")[0] for g in GROUPS] + ["all except\nconverter steps", "all features"]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    w = 0.2
    for k, (comp, col) in enumerate([("fitted vs real (signals cut out)", "#55A868"),
                                     ("old fitted vs real (signals cut out)", "#A8D5B0"),
                                     ("fitted vs real (as recorded)", "#4C72B0"),
                                     ("white vs real (signals cut out)", "#999999")]):
        m = A[A.comparison == comp][cols].mean()
        ax.bar(np.arange(len(cols)) + (k - 1.5) * w, m.values * 100, w, color=col, label=comp)
    ax.axhline(50, color="k", lw=0.8, ls=":")
    ax.text(len(cols) - 0.5, 51, "50% = cannot tell apart", ha="right", fontsize=7)
    ax.set_xticks(np.arange(len(cols)))
    ax.set_xticklabels(labels, fontsize=7.5, rotation=25, ha="right")
    ax.set_ylabel("telling them apart\n(balanced accuracy, %)")
    ax.set_ylim(40, 101)
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    ax.set_title("Test A: can a classifier tell generated noise from real noise? (mean over recordings)",
                 fontsize=9, loc="left")
    fig.tight_layout()
    fig.savefig(os.path.join(a.out, "test_a.png"), dpi=170)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 3.8))
    for col, lab, sty in [("real", "real recorded noise", dict(color="k", lw=2)),
                          ("fitted", "fitted noise", dict(color="#55A868", lw=2)),
                          ("fitted_v1", "old fitted noise (no 0 Hz, no steps)", dict(color="#A8D5B0", lw=1.5)),
                          ("white", "white noise", dict(color="#999999", lw=1.5)),
                          ("train_fitted_test_real", "trained on fitted, tested on real", dict(color="#55A868", lw=1.2, ls="--"))]:
        ax.plot(B.snr_db, B[col] * 100, marker="o", ms=3, label=lab, **sty)
    ax.axhline(50, color="k", lw=0.8, ls=":")
    ax.invert_xaxis()
    ax.set_xlabel("SNR: message power over the noise power (dB)")
    ax.set_ylabel("detection, balanced accuracy (%)")
    ax.legend(fontsize=7.5, frameon=False)
    ax.set_title("Test B: the same messages in real, fitted and white noise of the same power",
                 fontsize=9, loc="left")
    fig.tight_layout()
    fig.savefig(os.path.join(a.out, "test_b.png"), dpi=170)
    plt.close(fig)

    # ---------------------------------------------------------------- report
    mfit = A[A.comparison == "fitted vs real (signals cut out)"]
    mold = A[A.comparison == "old fitted vs real (signals cut out)"]
    mraw = A[A.comparison == "fitted vs real (as recorded)"]
    mwht = A[A.comparison == "white vs real (signals cut out)"]
    gap = (B.fitted - B.real) * 100
    tr_gap = (B.train_fitted_test_real - B.real) * 100
    L = ["# Noise validation: fitted noise against real recorded noise", "",
         f"Recordings tested: {A.recording.nunique()}. Only quiet time the noise models never saw is used "
         f"(after the first {a.skip_ms:g} ms of quiet time of each recording). Pieces of {a.chunk_ms:g} ms, "
         f"up to {a.chunks} per recording.", "",
         "## Test A: can a classifier tell them apart?", "",
         "Each generated piece has the same length and power as a real one, so only the noise's character "
         "differs. Balanced accuracy, mean over recordings (50% = cannot tell apart):", "",
         "| Feature group | fitted vs real (signals cut out) | old fitted (no 0 Hz, no steps) | fitted vs real (as recorded) | white vs real |",
         "|---|---|---|---|---|"]
    for g in cols:
        name = GROUP_TEXT.get(g, {"all_but_levels": "all except converter steps", "all": "all features"}.get(g))
        f1, f0, f2, f3 = mfit[g].mean(), mold[g].mean(), mraw[g].mean(), mwht[g].mean()
        L.append(f"| {name} | {f1*100:.0f}% ({verdict_a(f1)}) | {f0*100:.0f}% | {f2*100:.0f}% | {f3*100:.0f}% |")
    L += ["", "Per recording (fitted vs real, signals cut out; all except converter steps / all features; "
          "1 ms pieces from how many quiet stretches):", ""]
    L += [f"- {r.recording}: {r.all_but_levels*100:.0f}% / {r.all*100:.0f}% ({r.n_pieces} pieces from "
          f"{r.n_stretches} stretches{'; few pieces: weak evidence either way' if r.n_pieces < 50 or r.n_stretches < 10 else ''})"
          for r in mfit.itertuples()]
    L += ["", "## Test B: does detection behave the same?", "",
          "The same messages at the same places in real, fitted and white noise of the same power; "
          "the dataset's baseline detector (five features, logistic regression), trained and tested on "
          "different recordings. Balanced accuracy:", "",
          "| SNR (dB) | real noise | fitted noise | old fitted | white noise | fitted - real | old fitted - real | "
          "trained on fitted, tested on real |",
          "|---|---|---|---|---|---|---|---|"]
    for r in B.itertuples():
        L.append(f"| {r.snr_db:+g} | {r.real*100:.1f}% | {r.fitted*100:.1f}% | {r.fitted_v1*100:.1f}% | "
                 f"{r.white*100:.1f}% | {(r.fitted - r.real)*100:+.1f} | {(r.fitted_v1 - r.real)*100:+.1f} | "
                 f"{r.train_fitted_test_real*100:.1f}% |")
    gap_old = (B.fitted_v1 - B.real) * 100
    L += ["", f"- Largest difference fitted - real: {gap.abs().max():.1f} points "
              f"(mean {gap.mean():+.1f}); old fitted: {gap_old.abs().max():.1f} (mean {gap_old.mean():+.1f}); "
              f"white - real mean {((B.white - B.real)*100).mean():+.1f}.",
          f"- Training on fitted noise and testing on real noise changes the score by {tr_gap.mean():+.1f} points "
          f"on average compared with training on real noise.", "",
          "## Real noise levels (for reference)", "",
          "| Recording | Drone | Unseen quiet time | Band signals (time cut) | Quiet noise vs message power | Other radios (time cut) |",
          "|---|---|---|---|---|---|"]
    L += [f"| {r['recording']} | {r['drone']} | {r['unseen_quiet_ms']:g} ms | {r['band_signal_cut_pct']:g}% | "
          f"{r['quiet_power_db_vs_message']:+.1f} dB | {r['other_radio_share_pct']:g}% |" for r in level_rows]
    L += ["", "Notes:",
          "- Test A uses a simple linear classifier on summary features; a stronger classifier may find more "
          "differences. A high score in one group shows WHAT differs; it does not by itself mean the noise is "
          "unusable.",
          "- Test B uses the real noise as recorded (band signals and packets included). 'Signals cut out' in "
          "test A means the same cleaning as the model's fit, with the settings stored in its file: band signals "
          "(switched-on bands the burst detector misses) and other radios' packets removed. Test A's folds keep "
          "whole quiet stretches together, also when the cuts split a stretch into several pieces.",
          "- A recording with few pieces (under 50, or from under 10 stretches) gives weak evidence: 'cannot "
          "tell apart' there may only mean there was too little data.",
          "- Test B uses 1 ms pieces of quiet noise, not full 5 ms examples with drone bursts, so its scores "
          "are not comparable to the dataset sweep; only the real-vs-fitted comparison matters here.",
          "- In test B, real noise plus a message is rounded onto that piece's own converter grid, and fitted "
          "noise plus a message onto the model's grid, as a real receiver rounds signal plus noise.",
          "- 'Old fitted' is the same model with the 0 Hz parts and converter steps switched off, i.e. the "
          "version used for the datasets and sweeps so far.",
          "- The converter-step feature counts distinct sample values; it can still separate real and fitted "
          "noise when the number of values differs slightly (for example because of the wobble)."]
    with open(os.path.join(a.out, "validation_report.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See '{os.path.join(a.out, 'validation_report.md')}' and the figures next to it.")


if __name__ == "__main__":
    main()

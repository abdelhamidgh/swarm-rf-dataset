"""
diagnose_detection.py

NOTE (review of PR 28, 16 Dec): the "rare value near zero" seen here is one of the real
receivers' FIXED missing codes, which span their whole range (counted in the raw files), not
a property of the boxes near zero. The uneven boxes are therefore experimental and off by
default in noise_model.fit_noise, and the converter's codes belong to the 12-bit rounding step
(realism.receiver.quantize). This script is kept as a record of the diagnosis.

Why are messages a little harder to detect in fitted noise than in real noise at high SNR
(test B, +20 dB: about 96% against 99.7%) once the model rounds with the converter's uneven
boxes? Suspected cause: test B's real side adds the message to real noise that is ALREADY
rounded and rounds it again with EVEN boxes. In the recordings whose box around zero is very
narrow (Inspire 2, Mavic Pro, Mavic 2), real noise alone almost never uses the zero value,
but noise plus a message rounded evenly uses it normally, so the real side may carry a clue
("zero value present = message") that a real receiver would not give.

This script repeats test B at a few SNRs with four kinds of noise:
  real          test B's real side: real noise + message, rounded again with even boxes
  real_uneven   real noise + message, rounded with the recording's measured uneven boxes
                (what a receiver with uneven boxes would do)
  fitted        the fitted model (uneven boxes)
  fitted_even   the same model with even boxes
and reports, per SNR: detection for each kind, detection when trained on fitted and tested
on real; per recording; per detector feature alone; and how often the zero value is used
with and without a message.

Run from the src folder:
    python ../scripts/diagnose_detection.py --models noise_model_v5 --out noise_validation_v5 --skip-ms 600
Results: detection_diagnosis.md and detection_diagnosis_*.csv in the --out folder.
"""
import argparse
import os
import sys
import warnings

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.config import Config                                              # noqa: E402
from swarmrf.io import load_conditioned, read_catalog                          # noqa: E402
from swarmrf.noise_model import (FittedNoise, even_box_copy, model_file_name,  # noqa: E402
                                 measure_steps, recording_model_names, _round_on_grid)
from swarmrf.synthesis import generate_packet                                  # noqa: E402
from swarmrf.validation import _features as detector_features                  # noqa: E402
from validate_noise import unseen_quiet, chunks, real_finish                    # noqa: E402

KINDS = ["real", "real_uneven", "fitted", "fitted_even"]
FEATURES = ["level (dB)", "power spread", "spectral flatness", "share above 3x median", "peak to average"]


def even_copy(m):
    """The model with even boxes, made fairly (noise_model.even_box_copy): with the spectrum
    from before the box correction, not the corrected one (review of PR 28, point 4)."""
    return even_box_copy(m)


def chunk_grid(c):
    """(step, offset_i, offset_q) of a real chunk's converter grid, absolute units; step 0 = none."""
    step, oi, oq = measure_steps([c])
    if step <= 0:
        return 0.0, 0.0, 0.0
    return step * float(np.sqrt(np.mean(np.abs(c.astype(np.complex128)) ** 2))), oi, oq


def round_uneven(y, grid, boxes):
    s, oi, oq = grid
    if s <= 0:
        return y
    b = boxes or {}
    return (_round_on_grid(y.real, s, oi, b.get("i")) + 1j * _round_on_grid(y.imag, s, oq, b.get("q"))).astype(np.complex64)


def zero_share(y, grid):
    s, oi, _ = grid
    if s <= 0:
        return np.nan
    return float(np.mean(np.round(y.real / s - oi) == 0))


def scores(F, y, rec, train, test, cols=None):
    """Balanced accuracy, trained on `train` noise, tested on `test` noise, never on the same
    recording; also the per-sample predictions (for the per-recording table)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import balanced_accuracy_score
    Xtr, Xte = F[train], F[test]
    if cols is not None:
        Xtr, Xte = Xtr[:, cols], Xte[:, cols]
    pred = np.zeros_like(y)
    for tr, te in GroupKFold(n_splits=min(4, len(np.unique(rec)))).split(Xtr, y, rec):
        clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced"))
        clf.fit(Xtr[tr], y[tr])
        pred[te] = clf.predict(Xte[te])
    return balanced_accuracy_score(y, pred), pred


def main(argv=None):
    warnings.filterwarnings("ignore", message="Mean of empty slice")       # recordings with no grid
    ap = argparse.ArgumentParser(description="Break test B down by recording and feature.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0, help="quiet time the fit read; skipped here")
    ap.add_argument("--snr", type=float, nargs="+", default=[20.0, 10.0, 5.0])
    ap.add_argument("--chunks", type=int, default=150, help="1 ms pieces per recording")
    ap.add_argument("--chunk-ms", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cfg = Config()
    rng = np.random.default_rng(a.seed)
    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    feats = {k: [] for k in KINDS}
    meta, zero_rows = [], []
    names = []
    for r_i, (name, (_, r)) in enumerate(zip(recording_model_names(cat), cat.iterrows())):
        mpath = os.path.join(a.models, model_file_name(name))
        if not os.path.exists(mpath):
            print(f"  {name}: no model, skipped")
            continue
        model = FittedNoise.load(mpath)
        even = even_copy(model)
        iq, mask, m = load_conditioned(r["conditioned_npz_path"])
        fs = float(m["fs_hz"])
        n = int(round(a.chunk_ms * 1e-3 * fs))
        raw = unseen_quiet(iq, mask, fs, a.skip_ms)
        del iq, mask
        cs, _ = chunks(raw, n, a.chunks, rng)
        del raw
        if len(cs) < 20:
            print(f"  {name}: only {len(cs)} unseen pieces, skipped")
            continue
        names.append(name)
        z = {k: {True: [], False: []} for k in KINDS}
        for c in cs:
            pw = float(np.mean(np.abs(c) ** 2))
            grid = chunk_grid(c)
            mgrid = (model.q_step * np.sqrt(pw), model.q_offset[0], model.q_offset[1]) if model.q_step > 0 else (0.0, 0.0, 0.0)
            noise = {"real": c.astype(np.complex64), "real_uneven": c.astype(np.complex64),
                     "fitted": model.generate(len(c), pw, rng, fs=fs),
                     "fitted_even": even.generate(len(c), pw, rng, fs=fs)}
            has = bool(rng.random() < 0.5)
            pkt, start = None, 0
            if has:
                pkt, _ = generate_packet(cfg, rng, fs)
                pkt = pkt[: len(c)]
                start = int(rng.integers(0, len(c) - len(pkt) + 1))
            for snr in a.snr:
                amp = np.sqrt(pw * 10 ** (snr / 10))
                for kind, x in noise.items():
                    y = x.copy()
                    if has:
                        y[start:start + len(pkt)] += (amp * pkt).astype(np.complex64)
                    if kind == "fitted":
                        y = model.finish(y, pw)
                    elif kind == "fitted_even":
                        y = even.finish(y, pw)
                    elif kind == "real" and has:
                        y = real_finish(y, c)
                    elif kind == "real_uneven" and has:
                        y = round_uneven(y, grid, model.q_boxes)
                    feats[kind].append(detector_features(y, fs))
                    if snr == a.snr[0]:
                        z[kind][has].append(zero_share(y, grid if kind.startswith("real") else mgrid))
            for snr in a.snr:
                meta.append({"recording": name, "rec_index": r_i, "snr_db": snr, "has_message": has})
        row = {"recording": name, "converter_step_x_rms": round(model.q_step, 3)}
        for k in KINDS:
            row[f"{k}_zero_no_msg"] = float(np.nanmean(z[k][False])) if z[k][False] else np.nan
            row[f"{k}_zero_msg"] = float(np.nanmean(z[k][True])) if z[k][True] else np.nan
        zero_rows.append(row)
        print(f"  {name}: {len(cs)} pieces; zero value used (no message / message, at {a.snr[0]:+g} dB): "
              f"real {row['real_zero_no_msg']:.3f}/{row['real_zero_msg']:.3f}, "
              f"fitted {row['fitted_zero_no_msg']:.3f}/{row['fitted_zero_msg']:.3f}")

    if not meta:
        raise SystemExit("no recording could be tested")
    meta = pd.DataFrame(meta)
    F_all = {k: np.nan_to_num(np.array(v, dtype=float)) for k, v in feats.items()}
    overall, per_rec, per_feat = [], [], []
    for snr in a.snr:
        sel = (meta.snr_db == snr).to_numpy()
        y = meta.has_message.to_numpy()[sel].astype(int)
        rec = meta.rec_index.to_numpy()[sel]
        recname = meta.recording.to_numpy()[sel]
        F = {k: v[sel] for k, v in F_all.items()}
        row = {"snr_db": snr}
        preds = {}
        for k in KINDS:
            row[k], preds[k] = scores(F, y, rec, k, k)
        row["trained_fitted_tested_real"], preds["fit_to_real"] = scores(F, y, rec, "fitted", "real")
        row["trained_fitted_tested_real_uneven"], _ = scores(F, y, rec, "fitted", "real_uneven")
        overall.append(row)
        for nm in names:
            m_ = recname == nm
            pr = {"snr_db": snr, "recording": nm}
            for k in KINDS + ["fit_to_real"]:
                pr[k] = float(np.mean(preds[k][m_] == y[m_]))
            per_rec.append(pr)
        for j, fname in enumerate(FEATURES):
            pf = {"snr_db": snr, "feature": fname}
            for k in KINDS:
                pf[k], _ = scores(F, y, rec, k, k, cols=[j])
            per_feat.append(pf)
    O, R, Fe, Z = pd.DataFrame(overall), pd.DataFrame(per_rec), pd.DataFrame(per_feat), pd.DataFrame(zero_rows)
    for df, tag in ((O, "overall"), (R, "per_recording"), (Fe, "per_feature"), (Z, "zero_value")):
        df.round(4).to_csv(os.path.join(a.out, f"detection_diagnosis_{tag}.csv"), index=False)
    _report(O, R, Fe, Z, a, os.path.join(a.out, "detection_diagnosis.md"))
    print(f"\nDone. See '{os.path.basename(os.path.normpath(a.out))}/detection_diagnosis.md'.")


def _report(O, R, Fe, Z, a, path):
    p = lambda v: "-" if pd.isna(v) else f"{100 * v:.1f}%"
    s = lambda v: "-" if pd.isna(v) else f"{v:.3f}"
    L = ["# Test B broken down: real vs fitted detection at high SNR", "",
         f"Unseen quiet time (after the first {a.skip_ms:g} ms of quiet time, as recorded), {a.chunk_ms:g} ms "
         f"pieces, up to {a.chunks} per recording; detector = test B's 5 features + logistic regression, "
         "trained and tested on different recordings.", "",
         "Kinds of noise: **real** = test B's real side (message added to the rounded real noise, rounded again "
         "with even boxes); **real_uneven** = the same, rounded with the recording's measured uneven boxes; "
         "**fitted** = the model (uneven boxes); **fitted_even** = the same model with even boxes.", "",
         "## Overall", "",
         "| SNR (dB) | real | real_uneven | fitted | fitted_even | trained fitted, tested real | trained fitted, tested real_uneven |",
         "|---|---|---|---|---|---|---|"]
    for r in O.itertuples():
        L.append(f"| {r.snr_db:+g} | {p(r.real)} | {p(r.real_uneven)} | {p(r.fitted)} | {p(r.fitted_even)} | "
                 f"{p(r.trained_fitted_tested_real)} | {p(r.trained_fitted_tested_real_uneven)} |")
    top = a.snr[0]
    L += ["", f"## How often the zero value is used (I, at {top:+g} dB)", "",
          "Share of samples on the grid value at zero, in pieces without and with a message. A large jump "
          "between the two on the real side, but not on the uneven or fitted sides, means test B's real side "
          "carries a clue that a receiver with uneven boxes would not give.", "",
          "| recording | step (x rms) | real: none / msg | real_uneven: none / msg | fitted: none / msg | fitted_even: none / msg |",
          "|---|---|---|---|---|---|"]
    for r in Z.itertuples():
        L.append(f"| {r.recording} | {r.converter_step_x_rms:g} | {s(r.real_zero_no_msg)} / {s(r.real_zero_msg)} | "
                 f"{s(r.real_uneven_zero_no_msg)} / {s(r.real_uneven_zero_msg)} | {s(r.fitted_zero_no_msg)} / "
                 f"{s(r.fitted_zero_msg)} | {s(r.fitted_even_zero_no_msg)} / {s(r.fitted_even_zero_msg)} |")
    L += ["", f"## Per recording (share of its pieces classified right, at {top:+g} dB)", "",
          "| recording | real | real_uneven | fitted | fitted_even | trained fitted, tested real |", "|---|---|---|---|---|---|"]
    for r in R[R.snr_db == top].itertuples():
        L.append(f"| {r.recording} | {p(r.real)} | {p(r.real_uneven)} | {p(r.fitted)} | {p(r.fitted_even)} | {p(r.fit_to_real)} |")
    L += ["", f"## One feature at a time (at {top:+g} dB)", "",
          "| feature | real | real_uneven | fitted | fitted_even |", "|---|---|---|---|---|"]
    for r in Fe[Fe.snr_db == top].itertuples():
        L.append(f"| {r.feature} | {p(r.real)} | {p(r.real_uneven)} | {p(r.fitted)} | {p(r.fitted_even)} |")
    L += ["", "How to read it:",
          "- real_uneven close to fitted, and real well above both: the gap is test B's even re-rounding, "
          "not the model.",
          "- real_uneven close to real, fitted lower: the model makes messages harder to see than a real "
          "receiver would; the per-recording and per-feature tables show where.",
          "- fitted_even close to real: the uneven boxes are what changes detection."]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

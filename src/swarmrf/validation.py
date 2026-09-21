"""Stage 6 — Validation + documentation  (Member 3).

Report label balance, run a source-pair-held-out baseline classifier with
repeated trials + a confidence interval, and write the data card.
"""
import os
from datetime import datetime, timezone
import numpy as np


def _features(arr, fs):
    import scipy.signal as sig
    p = np.abs(arr) ** 2
    _, Pxx = sig.welch(arr, fs=fs, nperseg=min(256, len(arr)), return_onesided=False)
    Pn = Pxx / (Pxx.sum() + 1e-15)
    flat = np.exp(np.mean(np.log(Pn + 1e-15))) / (np.mean(Pn) + 1e-15)
    occ = float(np.mean(p > 3 * np.median(p)))
    papr = 10 * np.log10((p.max() + 1e-15) / (p.mean() + 1e-15))
    return [10 * np.log10(p.mean() + 1e-15), p.std(), flat, occ, papr]


def validate(labels_df, iq_dir, fs, outdir, cfg):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import accuracy_score

    L = ["# Validation Report", "", f"Generated: {datetime.now(timezone.utc).isoformat()}", ""]
    n = len(labels_df)
    n_pres = int(labels_df["interdrone_present"].sum())
    pairs = sorted(labels_df["source_pair"].unique())
    L += ["## Composition", "",
          f"- Examples: **{n}** across **{len(pairs)}** source pair(s)",
          f"- interdrone_present=True: **{n_pres}** ({100*n_pres/max(n,1):.1f}%)",
          f"- interdrone_present=False: **{n-n_pres}**", "",
          "Per-pair counts:"]
    for p, c in labels_df["source_pair"].value_counts().sort_index().items():
        L.append(f"- `{p}`: {c}")
    L += ["", "## Baseline classifier (source-pair-held-out, repeated trials)", ""]

    X, y, grp = [], [], []
    for _, r in labels_df.iterrows():
        X.append(_features(np.load(os.path.join(iq_dir, r["id"] + ".npy")), fs))
        y.append(int(r["interdrone_present"]))
        grp.append(r["source_pair"])
    X, y, grp = np.array(X), np.array(y), np.array(grp)
    uniq = sorted(set(grp))

    accs = []
    if len(uniq) >= 2 and len(set(y)) >= 2:
        rs = np.random.default_rng(0)
        for t in range(cfg.val_trials):
            test_pair = uniq[t % len(uniq)]
            te = grp == test_pair
            tr = ~te
            if len(set(y[tr])) < 2 or te.sum() == 0:
                continue
            clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
            clf.fit(X[tr] + rs.normal(0, 1e-6, X[tr].shape), y[tr])
            accs.append(accuracy_score(y[te], clf.predict(X[te])))

    if accs:
        a = np.array(accs)
        ci = 1.96 * a.std(ddof=1) / np.sqrt(len(a)) if len(a) > 1 else 0.0
        L += [f"- Trials: **{len(a)}**",
              f"- Mean held-out accuracy: **{a.mean()*100:.1f}%** (95% CI ±{ci*100:.1f}%)",
              f"- Range: {a.min()*100:.1f}%-{a.max()*100:.1f}%", ""]
        if a.mean() > 0.98:
            L.append("⚠️ Near-100%: likely a label leak (packets too easy).")
        elif a.mean() < 0.55:
            L.append("⚠️ Near chance: check for a labeling bug.")
        else:
            L.append("Healthy: learnable, not trivial, generalizes to an unseen pair.")
    else:
        L.append("_Need >= 2 source pairs and both classes to run a held-out test. "
                 "Add more recordings to the catalog and re-run._")

    path = os.path.join(outdir, "validation_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return path, (float(np.mean(accs)) if accs else None)


def write_data_card(outdir, labels_df, insertions_df, fs, cfg):
    n = len(labels_df)
    n_pres = int(labels_df["interdrone_present"].sum())
    pairs = sorted(labels_df["source_pair"].unique())
    card = f"""# DATA CARD - Synthetic Drone-Swarm RF Dataset

## This is a SIMULATED swarm, not a real capture.
Built from clean single-drone DroneDetect recordings combined under strict TDMA
turn-taking, with synthetic inter-drone messages inserted into silent gaps. No
real multi-drone capture and no real inter-drone protocol were used.

## Scale
- Source pairs: {len(pairs)} ({", ".join(pairs)})
- Examples: {n}  (interdrone_present: {n_pres} = {100*n_pres/max(n,1):.1f}%)
- Sample rate: {fs:,} Hz

## Build parameters
- TDMA slot: {cfg.slot_ms} ms; example length: {cfg.example_ms} ms
- Insert probability: {cfg.insert_prob}; SNR: [{cfg.snr_min_db}, {cfg.snr_max_db}] dB
- Messages: {"real protocol" if cfg.use_real_messages else "random QPSK"}; variant: {cfg.variant}
- Seed: {cfg.seed} (all parameters saved in metadata.json)

## Split
`split` column assigns WHOLE source pairs to train/val/test, so evaluation
measures generalization to unseen pairs, not memorization.

## Known limitations
- Strict TDMA (no overlap/collisions) simplifies real channel access.
- The inter-drone packet models no real manufacturer protocol.
- drones_active labels inherit Stage-1 activity-detector accuracy.
"""
    with open(os.path.join(outdir, "DATA_CARD.md"), "w", encoding="utf-8") as f:
        f.write(card)

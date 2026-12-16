"""Stage 6 — Validation + documentation  (Member 3).

Report label balance, then score a baseline classifier the honest way:
  * trained on the dataset's own `train` split, scored on `val` / `test`
  * judged by balanced accuracy (50% = guessing) and ROC AUC, not plain
    accuracy, because most examples contain no message
  * a cross-check that tests every pair exactly once with a model trained only
    on pairs sharing NO recording with it, with a t-distribution interval
Also writes the data card.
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


def _verdict(bal_acc, auc):
    if (auc is not None and auc >= 0.99) or bal_acc > 0.98:
        return "⚠️ Too easy: the injected packets are trivially separable (a shortcut). Widen the SNR range / add realism."
    if bal_acc < 0.55:
        return "⚠️ Near chance: check for a labeling bug, or the signal is invisible."
    return "Healthy: learnable but not trivial."


def _make_clf():
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    return make_pipeline(StandardScaler(),
                         LogisticRegression(max_iter=1000, class_weight="balanced"))


def _scores(clf, X, y):
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score
    pred = clf.predict(X)
    out = {"n": int(len(y)), "pos": int(y.sum()),
           "accuracy": float(accuracy_score(y, pred)),
           "always_no": float(1 - y.mean()),
           "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
           "roc_auc": None}
    if len(set(y)) == 2:
        out["roc_auc"] = float(roc_auc_score(y, clf.predict_proba(X)[:, 1]))
    return out


def validate(labels_df, iq_dir, fs, outdir, cfg):
    from scipy import stats

    L = ["# Validation Report", "", f"Generated: {datetime.now(timezone.utc).isoformat()}", ""]
    df = labels_df.reset_index(drop=True)
    n = len(df)
    n_pres = int(df["interdrone_present"].sum())
    n_part = int(df["interdrone_partial"].sum()) if "interdrone_partial" in df else 0
    recs = sorted(set(df["rec_a"]) | set(df["rec_b"]))
    L += ["## Composition", "",
          f"- Examples: **{n}** from **{df['source_pair'].nunique()}** pair(s) "
          f"built from **{len(recs)}** recording(s)",
          f"- interdrone_present=True: **{n_pres}** ({100*n_pres/max(n,1):.1f}%)",
          f"- interdrone_partial (excluded from scoring): **{n_part}**", "",
          "Per split (recordings / pairs / examples):"]
    for sp in ("train", "val", "test"):
        d = df[df["split"] == sp]
        if len(d):
            r = sorted(set(d["rec_a"]) | set(d["rec_b"]))
            L.append(f"- `{sp}`: {len(r)} / {d['source_pair'].nunique()} / {len(d)}")
    L.append("")

    keep = ~df["interdrone_partial"] if "interdrone_partial" in df else np.ones(n, bool)
    d = df[keep].reset_index(drop=True)
    X = np.array([_features(np.load(os.path.join(iq_dir, r + ".npy")), fs) for r in d["id"]])
    y = d["interdrone_present"].astype(int).to_numpy()

    # --- 1) the dataset's own split -------------------------------------------
    L += ["## Baseline classifier on the dataset split", ""]
    tr = (d["split"] == "train").to_numpy()
    headline = None
    held = [sp for sp in ("val", "test") if (d["split"] == sp).any()]
    if not held or len(set(y[tr])) < 2:
        L += [f"_No held-out split yet ({len(recs)} recording(s)). Need >= 4 recordings "
              f"for train/test, >= 6 for train/val/test._", ""]
    else:
        clf = _make_clf().fit(X[tr], y[tr])
        L += ["| split | n | positives | balanced acc | ROC AUC | accuracy | always-\"no\" |",
              "|---|---|---|---|---|---|---|"]
        for sp in held:
            m = (d["split"] == sp).to_numpy()
            sc = _scores(clf, X[m], y[m])
            auc = f"{sc['roc_auc']:.3f}" if sc["roc_auc"] is not None else "n/a"
            L.append(f"| {sp} | {sc['n']} | {sc['pos']} | {sc['balanced_accuracy']*100:.1f}% "
                     f"| {auc} | {sc['accuracy']*100:.1f}% | {sc['always_no']*100:.1f}% |")
            headline = sc
        L += ["", f"Verdict (on `{held[-1]}`): {_verdict(headline['balanced_accuracy'], headline['roc_auc'])}", ""]

    # --- 2) recording-disjoint cross-check ------------------------------------
    L += ["## Cross-check: each pair tested once, trained on pairs sharing no recording", ""]
    per_pair = []
    for pair, g in d.groupby("source_pair"):
        ra, rb = g["rec_a"].iloc[0], g["rec_b"].iloc[0]
        trm = ~(d["rec_a"].isin([ra, rb]) | d["rec_b"].isin([ra, rb])).to_numpy()
        tem = (d["source_pair"] == pair).to_numpy()
        if len(set(y[trm])) < 2 or len(set(y[tem])) < 2:
            continue
        sc = _scores(_make_clf().fit(X[trm], y[trm]), X[tem], y[tem])
        per_pair.append(sc["balanced_accuracy"])
    if len(per_pair) >= 2:
        a = np.array(per_pair)
        half = stats.t.ppf(0.975, len(a) - 1) * a.std(ddof=1) / np.sqrt(len(a))
        L += [f"- Pairs evaluated: **{len(a)}**",
              f"- Mean balanced accuracy: **{a.mean()*100:.1f}%** (95% t-interval ±{half*100:.1f}%)",
              f"- Range: {a.min()*100:.1f}%-{a.max()*100:.1f}%", ""]
    else:
        L += [f"_Needs >= 4 recordings (and both classes) so some pairs share no "
              f"recording. Currently {len(recs)}._", ""]

    path = os.path.join(outdir, "validation_report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return path, (headline["balanced_accuracy"] if headline else None)


def _fitted_model_parts(path):
    """Which version-2/3 parts the fitted model(s) at `path` (one file or a folder) use:
    (has_dc, has_steps, has_boxes). has_dc: a 0 Hz offset or hump; has_steps: a converter
    grid; has_boxes: uneven converter boxes near zero. Files that do not load count as
    none of them (version 1)."""
    from .noise_model import FittedNoise
    files = ([os.path.join(path, f) for f in sorted(os.listdir(path)) if f.endswith(".json")]
             if os.path.isdir(path) else [path])
    has_dc = has_steps = has_boxes = False
    for f in files:
        try:
            m = FittedNoise.load(f)
        except Exception:
            continue
        has_dc = has_dc or m.dc_profile is not None or m.dc_offset != 0 or m.dc_jitter > 0
        has_steps = has_steps or m.q_step > 0
        has_boxes = has_boxes or getattr(m, "q_boxes", None) is not None
    return has_dc, has_steps, has_boxes


def _fitted_limits_text(has_dc, has_steps, has_boxes=False):
    """Data-card lines on what the fitted noise does and does not copy, for the parts in use."""
    wobble = "- Fitted noise changes its power (wobble) in 0.06 ms steps, not smoothly.\n"
    if not (has_dc or has_steps):                                  # a version-1 model
        return ("- Fitted noise leaves out any receiver spike at 0 Hz (the model smooths that\n"
                "  frequency bin), and the inserted messages sit exactly at 0 Hz, so the one\n"
                "  receiver artefact that overlaps the messages is not in the noise.\n"
                + wobble +
                "- Fitted noise is smooth Gaussian. The real quiet parts are coarsely quantised:\n"
                "  in several recordings they span only about 13 converter (ADC) steps (13\n"
                "  distinct I values in 2M quiet samples of MA1_0010_00). They also hold other\n"
                "  radios' short packets, which were cut out before fitting (see fit_report.md).\n")
    if has_dc:
        text = ("- Fitted noise (model version 2) copies the receiver's 0 Hz offset and the narrow\n"
                "  hump around 0 Hz, where the inserted messages sit (see fit_report.md).\n")
    else:
        text = ("- Fitted noise (model version 2) does NOT copy the receiver's 0 Hz part (fitted\n"
                "  with --no-dc, or none was measured): the frequency where the inserted messages\n"
                "  sit is smoothed.\n")
    if has_steps:
        text += ("- Every noisy example is rounded onto the recording's converter (ADC) step, where\n"
                 "  a regular grid was found in its quiet parts (see fit_report.md).\n")
    else:
        text += ("- The examples are NOT rounded onto converter (ADC) steps (fitted with\n"
                 "  --no-steps, or no regular grid was found), although the real quiet parts are\n"
                 "  coarsely quantised in several recordings.\n")
    if has_steps and has_boxes:
        text += ("- EXPERIMENTAL (not the default): the rounding copies the\n"
                 "  uneven boxes near zero of the real converter (model version 3). It moves the noise\n"
                 "  floor where a strong signal is, and the real converters' rare codes span their whole\n"
                 "  range (review of PR 28). What it copies:\n"
                 "  in several recordings the box around zero is very narrow, which gives the\n"
                 "  real quiet parts flatter (or, in the Mavic Mini recordings, spikier) tails\n"
                 "  than Gaussian. Further from zero the boxes are even (see fit_report.md).\n")
    text += wobble
    if has_steps and has_boxes:
        text += ("- Fitted noise is Gaussian before rounding. The real quiet parts also hold other\n"
                 "  radios' short packets, which were cut out before fitting and are not in the noise.\n")
    else:
        text += ("- Fitted noise is Gaussian" + (" before rounding" if has_steps else "") + ". Some recordings' quiet\n"
                 "  parts have flatter or spikier tails than Gaussian, which the model does not\n"
                 "  copy. They also hold other radios' short packets, which were cut out before\n"
                 "  fitting and are not in the noise.\n")
    return text


def write_data_card(outdir, labels_df, insertions_df, fs, cfg):
    n = len(labels_df)
    n_pres = int(labels_df["interdrone_present"].sum())
    pairs = sorted(labels_df["source_pair"].unique())
    recs = sorted(set(labels_df["rec_a"]) | set(labels_df["rec_b"]))
    if cfg.noise_type == "none":
        noise_line = "CLEAN stage: no noise, no SNR variation and no radio impairments were added"
    else:
        if cfg.noise_type == "fitted":
            src = (f"per-recording models from {os.path.basename(os.path.normpath(cfg.noise_model_path))}, "
                   f"each pair using its own two recordings' models"
                   if os.path.isdir(cfg.noise_model_path)
                   else f"one model file, {os.path.basename(cfg.noise_model_path)}")
            what = (f"fitted noise ({src}: spectrum, I/Q imbalance and power wobble of our "
                    f"recordings' quiet parts; the `noise_model` column says which model each "
                    f"example used)")
        else:
            what = f"{cfg.noise_type} noise"
        noise_line = (f"NOISE (Level 1): {what} added to every sample at "
                      f"{cfg.noise_snr_db} dB against the message power ({cfg.msg_power}); "
                      f"no other radio impairments")
    fitted_limits = ("" if cfg.noise_type != "fitted"
                     else _fitted_limits_text(*_fitted_model_parts(cfg.noise_model_path)))
    card = f"""# DATA CARD - Synthetic Drone-Swarm RF Dataset

## This is a SIMULATED swarm, not a real capture.
Built from clean single-drone DroneDetect recordings combined as recorded (the
drones may overlap in time), with synthetic inter-drone messages inserted into
silent gaps under a TDMA rule (messages only). No
real multi-drone capture and no real inter-drone protocol were used.

## Scale
- Recordings: {len(recs)}; pairs: {len(pairs)}
- Examples: {n}  (interdrone_present: {n_pres} = {100*n_pres/max(n,1):.1f}%)
- Sample rate: {fs:,} Hz

## Build parameters
- Recordings: kept as recorded, may overlap; background: {cfg.background}
  ("zero" = Level 0, exact silence between bursts, before any added noise)
- Messages follow TDMA: {cfg.slot_ms} ms slots alternating drone 1 / drone 2; a message
  sits inside a gap AND inside its sender's slot (else skipped as `outside_slot`)
- Traffic: {cfg.traffic_mode}{f" (MAC {cfg.mac}, GCS on channel: {cfg.include_gcs}; see TRAFFIC_SPEC.md)" if cfg.traffic_mode == "simulated" else " (one message in some gaps)"}
- Example length: {cfg.example_ms} ms
- Insert probability: {cfg.insert_prob}; message power: {cfg.msg_power} (fixed, same for all)
- Messages: {"real protocol" if cfg.use_real_messages else "random QPSK"}
- {noise_line}
- A packet counts as present if >= {cfg.min_packet_overlap:.0%} of it is inside the
  example; smaller pieces are flagged `interdrone_partial`.
- A drone counts as active if it transmits >= {cfg.min_active_frac:.0%} of the example.
- Seed: {cfg.seed} (all parameters saved in metadata.json; output is reproducible)

## Label meanings
- `drones_active`, `drone_a_active_frac`, `drone_b_active_frac`: each drone's
  link to its **controller** (from the real recordings).
- `interdrone_present`, `num_packets`, `interdrone_msg_types`, `interdrone_links`:
  the inserted **drone-to-drone** messages; `interdrone_links` shows sender->receiver.

## Message power
Every message is inserted with the same fixed power (`msg_power`). The
recordings are normalized to average power 1.0, so 1.0 means "as loud as the
recording on average". `insertion_log.csv` also stores each gap's natural
background power (`gap_background_power`) for the later noise stage.

## Split
RECORDINGS are assigned to train/val/test first, and pairs are only built from
two recordings in the same split, so no recording's signal appears in more than
one split.

## Known limitations
- Messages follow strict TDMA and never overlap the drone bursts; real radios
  can collide.
- The inter-drone packet models no real manufacturer protocol.
- drones_active labels inherit Stage-1 activity-detector accuracy.
{fitted_limits}"""
    with open(os.path.join(outdir, "DATA_CARD.md"), "w", encoding="utf-8") as f:
        f.write(card)

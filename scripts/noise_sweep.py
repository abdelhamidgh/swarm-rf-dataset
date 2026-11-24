#!/usr/bin/env python3
"""Level 1 noise sweep  (Member 4, Task B).

Question: as the added noise gets stronger, how much harder is it for the
baseline classifier to tell whether an inter-drone message is in an example?

How (matched condition: train and test at the same SNR):
  1. Take a CLEAN dataset that was already built (noise_type: none).
  2. For every SNR point and every noise seed, add noise to each example in
     memory with the pipeline's own `add_noise` (nothing extra is written).
  3. Compute the baseline's own features (`validation._features`), train the
     baseline classifier (`validation._make_clf`) on the noisy `train` split and
     score it on the noisy held-out split (`test`, else `val`).
  4. Write one row per (noise type, SNR, seed) to sweep_results.csv, a summary
     per SNR point to sweep_summary.json. Task C plots these two files.

A "clean" row (no added noise) is always included: it must equal the balanced
accuracy in the dataset's validation_report.md, which checks the set-up.

SNR definition (same as noise.py): message power (cfg.msg_power) over the TOTAL
added noise power across the whole sampled band (fs_hz wide). The
`snr_inband_db` column converts it to the SNR inside the message's own band,
fs / (symbol_rate x (1 + rrc_beta)) wider, for comparison with other work.
That conversion holds for white noise only (flat spectrum). The fitted
background is not flat, so its in-band SNR depends on where the message sits in
the spectrum: it is left empty for `--noise fitted`.

Shortcut control (reviewer request, PR B+C): build the SAME dataset with
`msg_power: 1e-6` (same seed -> same gaps, insertions and labels, but messages
nobody can see) and sweep it with `--ref-power 1.0`, so its noise is identical
to the main sweep's. If the classifier still beats 50% there, it is reading
something other than the messages (e.g. the drone bursts). `labels_sha1` in the
summary lets the plot check that both datasets have the same labels.

Fitted noise (`--noise fitted`, PR #18's models): with a folder of
per-recording models, each pair uses its own two recordings' models and every
example randomly takes one of them, exactly as the pipeline does (the folder
needs `--catalog`, the corpus_catalog.csv the dataset was built from, to know
which recordings form each pair). With one model file, every example uses it.

Usage:
    python scripts/noise_sweep.py --dataset dataset_final --pilot
    python scripts/noise_sweep.py --dataset dataset_final --snr 10 0 -5 -10 -15 -20 --seeds 5
    python scripts/noise_sweep.py --dataset dataset_control --ref-power 1.0 --snr ... --seeds 5
    python scripts/noise_sweep.py --dataset dataset_final --noise fitted \
        --noise-model-path noise_model --catalog corpus_catalog.csv --snr ... --seeds 5
"""
import hashlib
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.noise import add_noise                              # noqa: E402
from swarmrf.validation import _features, _make_clf, _scores     # noqa: E402

SCRIPT_VERSION = "1.2"
PILOT_SNR_DB = [20, 10, 0, -10, -20, -30, -40]
CLEAN = "clean"
SNR_DEFINITION = ("message power (msg_power) / total added noise power over the whole "
                  "sampled band (fs_hz wide); same definition as swarmrf.noise")


# ---------------------------------------------------------------------------
# noise types
# ---------------------------------------------------------------------------
NOISE_TYPES = ("awgn", "fitted")


def make_noise_models(noise_type, labels, fs, noise_model_path=None, catalog_path=None):
    """The noise model(s) every example may use, as {example id: [models]}, plus
    {example id: [names]} for the record. One entry = always that model; two = pick
    one per example (the pipeline's per-pair choice). None stands for white noise.

    Uses the pipeline's own pair_noise_models / recording_model_names, so the sweep
    picks exactly the models the pipeline would."""
    if noise_type == "awgn":
        return {i: [None] for i in labels["id"]}, {i: ["none"] for i in labels["id"]}
    if noise_type != "fitted":
        raise SystemExit(f"unknown noise type {noise_type!r}; use one of {NOISE_TYPES}")
    if not noise_model_path:
        raise SystemExit("--noise fitted needs --noise-model-path (the folder made by "
                         "scripts/fit_noise_model.py, or one model .json)")
    from swarmrf.assembly import pair_noise_models, pair_noise_model_names, recording_ids
    from swarmrf.config import Config
    from swarmrf.noise_model import recording_model_names
    cfg = Config(noise_type="fitted", noise_model_path=noise_model_path)
    if not os.path.isdir(noise_model_path):                      # one model for everything
        try:
            m = pair_noise_models(cfg, fs, None, None)
        except (FileNotFoundError, ValueError) as e:
            raise SystemExit(f"cannot load the noise model: {e}")
        names = pair_noise_model_names(cfg)
        return {i: m for i in labels["id"]}, {i: names for i in labels["id"]}
    if not catalog_path:
        raise SystemExit("a folder of per-recording models needs --catalog (the "
                         "corpus_catalog.csv this dataset was built from)")
    cat = pd.read_csv(catalog_path)
    model_name = dict(zip(recording_ids(cat), recording_model_names(cat)))
    models, names, cache = {}, {}, {}
    for ex_id, ra, rb in zip(labels["id"], labels["rec_a"], labels["rec_b"]):
        if ra not in model_name or rb not in model_name:
            raise SystemExit(f"recording {ra if ra not in model_name else rb!r} of example "
                             f"{ex_id} is not in {os.path.basename(catalog_path)}: use the "
                             f"catalog the dataset was built from")
        key = (ra, rb)
        if key not in cache:
            na, nb = model_name[ra], model_name[rb]
            try:
                cache[key] = (pair_noise_models(cfg, fs, na, nb), [na, nb])
            except (FileNotFoundError, ValueError) as e:
                raise SystemExit(f"cannot load the models for pair {ra} + {rb}: {e}")
        models[ex_id], names[ex_id] = cache[key]
    return models, names


# ---------------------------------------------------------------------------
# reading the clean dataset
# ---------------------------------------------------------------------------
def load_dataset(dataset):
    """labels (partial examples dropped, as validate() does), metadata, iq dir."""
    meta_path = os.path.join(dataset, "metadata.json")
    labels_path = os.path.join(dataset, "labels.csv")
    iq_dir = os.path.join(dataset, "iq")
    for p in (meta_path, labels_path, iq_dir):
        if not os.path.exists(p):
            raise SystemExit(f"missing {p}: --dataset must be a folder made by the pipeline "
                             f"(labels.csv, metadata.json, iq/)")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    cfg = meta.get("config", {})
    if cfg.get("noise_type", "none") != "none":
        raise SystemExit(f"this dataset was built WITH noise ({cfg['noise_type']} at "
                         f"{cfg.get('noise_snr_db')} dB). The sweep adds its own noise, so "
                         f"build a clean one (noise_type: none) first.")
    labels = pd.read_csv(labels_path, keep_default_na=False)
    if "interdrone_partial" in labels:
        part = labels["interdrone_partial"].astype(str).str.lower().isin(["true", "1"])
        labels = labels[~part]
    labels = labels.sort_values("id").reset_index(drop=True)   # fixed order -> same noise
    labels["y"] = labels["interdrone_present"].astype(str).str.lower().isin(["true", "1"]).astype(int)
    return labels, meta, cfg, iq_dir


def choose_splits(labels, score_on="test"):
    """Train on `train`. Score on:
      "test"    -> `test`, else `val` (the split validate() reports last; default)
      "heldout" -> `val` and `test` together (more examples with a message)."""
    have = set(labels["split"])
    if score_on == "heldout":
        held_set = [s for s in ("val", "test") if s in have]
        held = "+".join(held_set) if held_set else None
    else:
        held = "test" if "test" in have else ("val" if "val" in have else None)
        held_set = [held]
    if "train" not in have or held is None:
        raise SystemExit(f"need a train split and a held-out split; this dataset has {sorted(have)}. "
                         f"Use >= 4 recordings so the pipeline can make a test split.")
    tr = (labels["split"] == "train").to_numpy()
    te = labels["split"].isin(held_set).to_numpy()
    y = labels["y"].to_numpy()
    if len(set(y[tr])) < 2:
        raise SystemExit("the train split has only one class (no messages or only messages)")
    return tr, te, held


def inband_offset_db(cfg, fs):
    """dB to add to the full-band SNR to get the SNR inside the message's band."""
    sps, beta = cfg.get("sps"), cfg.get("rrc_beta")
    if not sps or beta is None:
        return None
    bw = fs / sps * (1 + beta)
    return float(10 * np.log10(fs / bw))


def noise_rng(base_seed, snr_db, seed_index):
    """The noise stream for one (SNR, seed) combination: independent of every
    other combination, and identical every time the same arguments are given."""
    return np.random.default_rng([int(base_seed), int(seed_index),
                                  int(round((float(snr_db) + 1000) * 1000))])


def git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=HERE,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# the sweep
# ---------------------------------------------------------------------------
def labels_fingerprint(labels):
    """Short hash of (example id, label): equal only if two datasets have the same labels."""
    text = "\n".join(f"{i},{y}" for i, y in zip(labels["id"], labels["y"]))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def run_sweep(dataset, snr_list, n_seeds, noise_type="awgn", base_seed=None, progress=True,
              score_on="test", ref_power=None, noise_model_path=None, catalog_path=None):
    """Return (rows, info). Each example file is read once; for every
    (SNR, seed) combination a dedicated, seeded noise stream walks the examples
    in a fixed order, so the same arguments always give the same numbers.

    ref_power: the power the SNR is measured against. Default: the dataset's own
    msg_power. Give it explicitly (1.0) for a control dataset built with a tiny
    msg_power, so its noise is the same as the main sweep's.
    noise_model_path / catalog_path: for noise_type "fitted" (see make_noise_models)."""
    labels, meta, cfg, iq_dir = load_dataset(dataset)
    tr, te, held = choose_splits(labels, score_on)
    fs = float(meta["fs_hz"])
    dataset_msg_power = float(cfg.get("msg_power", 1.0))
    ref_power = dataset_msg_power if ref_power is None else float(ref_power)
    base_seed = int(cfg.get("seed", 0) if base_seed is None else base_seed)
    models, model_names = make_noise_models(noise_type, labels, fs, noise_model_path, catalog_path)
    used = {}                                   # model name -> examples it was drawn for

    combos = [(CLEAN, 0)] + [(float(s), k) for s in snr_list for k in range(n_seeds)]
    rngs = {c: noise_rng(base_seed, c[0], c[1]) for c in combos if c[0] != CLEAN}
    feats = {c: np.empty((len(labels), 5)) for c in combos}

    t0 = time.time()
    for i, ex_id in enumerate(labels["id"]):
        x = np.load(os.path.join(iq_dir, ex_id + ".npy"))
        for c in combos:
            if c[0] == CLEAN:
                xn = x
            else:
                ms = models[ex_id]
                k = int(rngs[c].integers(len(ms))) if len(ms) > 1 else 0   # as the pipeline does
                xn = add_noise(x, c[0], rngs[c], ref_power=ref_power, model=ms[k])
                if c == combos[1]:
                    used[model_names[ex_id][k]] = used.get(model_names[ex_id][k], 0) + 1
            feats[c][i] = _features(xn, fs)
        if progress and (i + 1) % 50 == 0:
            done = (i + 1) / len(labels)
            print(f"  {i + 1}/{len(labels)} examples, ~{(time.time() - t0) / done * (1 - done):.0f} s left",
                  flush=True)

    y = labels["y"].to_numpy()
    off = inband_offset_db(cfg, fs) if noise_type == "awgn" else None   # flat noise only
    rows = []
    for (snr, seed) in combos:
        X = feats[(snr, seed)]
        sc = _scores(_make_clf().fit(X[tr], y[tr]), X[te], y[te])
        clean = snr == CLEAN
        rows.append({
            "noise_type": "none" if clean else noise_type,
            "snr_db": None if clean else snr,
            "snr_inband_db": None if clean or off is None else round(snr + off, 2),
            "seed": None if clean else seed,
            "scored_split": held,
            "n_train": int(tr.sum()), "n_test": sc["n"], "pos_test": sc["pos"],
            "balanced_accuracy": sc["balanced_accuracy"], "roc_auc": sc["roc_auc"],
            "accuracy": sc["accuracy"], "always_no": sc["always_no"],
        })
    info = {
        "script_version": SCRIPT_VERSION, "git_commit": git_commit(),
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "noise_model_path": (os.path.basename(os.path.normpath(noise_model_path))
                             if noise_model_path else None),
        "noise_models_used": used or None,
        # folder name only: no paths from anyone's computer in shared files
        "dataset": os.path.basename(os.path.normpath(os.path.abspath(dataset))), "noise_type": noise_type,
        "snr_points_db": [float(s) for s in snr_list], "seeds_per_point": n_seeds,
        "base_seed": base_seed, "condition": "matched (train and test at the same SNR)",
        "snr_definition": SNR_DEFINITION, "inband_offset_db": off,
        "fs_hz": fs, "ref_power": ref_power, "dataset_msg_power": dataset_msg_power,
        "is_control": bool(dataset_msg_power < ref_power * 1e-3),
        "labels_sha1": labels_fingerprint(labels),
        "n_examples_used": int(len(labels)), "n_recordings": meta.get("n_recordings"),
        "n_source_pairs": meta.get("n_source_pairs"), "scored_split": held,
        "dataset_config": {k: cfg.get(k) for k in ("background", "traffic_mode", "example_ms",
                                                    "sps", "rrc_beta", "insert_prob", "seed",
                                                    "allow_same_drone_pairs")},
        "runtime_s": round(time.time() - t0, 1),
    }
    return rows, info


def summarize(rows):
    df = pd.DataFrame(rows)
    out = []
    for (nt, snr), g in df.groupby(["noise_type", "snr_db"], dropna=False, sort=False):
        auc = g["roc_auc"].dropna()
        out.append({
            "noise_type": nt, "snr_db": None if pd.isna(snr) else float(snr),
            "snr_inband_db": None if g["snr_inband_db"].isna().all() else float(g["snr_inband_db"].iloc[0]),
            "n_seeds": int(len(g)),
            "balanced_accuracy_mean": float(g["balanced_accuracy"].mean()),
            "balanced_accuracy_std": float(g["balanced_accuracy"].std(ddof=1)) if len(g) > 1 else 0.0,
            "balanced_accuracy_min": float(g["balanced_accuracy"].min()),
            "balanced_accuracy_max": float(g["balanced_accuracy"].max()),
            "roc_auc_mean": float(auc.mean()) if len(auc) else None,
            "roc_auc_std": float(auc.std(ddof=1)) if len(auc) > 1 else (0.0 if len(auc) else None),
        })
    return out


def write_outputs(rows, info, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "sweep_results.csv")
    json_path = os.path.join(out_dir, "sweep_summary.json")
    pd.DataFrame(rows).to_csv(csv_path, index=False)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"run": info, "points": summarize(rows)}, f, indent=2)
    return csv_path, json_path


def print_table(points):
    print(f"\n  {'noise':6} {'SNR dB':>7} {'in-band':>8} {'seeds':>5}  {'bal. acc':>15}  {'AUC':>13}")
    for p in points:
        snr = "clean" if p["snr_db"] is None else f"{p['snr_db']:+.1f}"
        ib = "" if p["snr_inband_db"] is None else f"{p['snr_inband_db']:+.1f}"
        auc = "n/a" if p["roc_auc_mean"] is None else f"{p['roc_auc_mean']:.3f} ± {p['roc_auc_std']:.3f}"
        print(f"  {p['noise_type']:6} {snr:>7} {ib:>8} {p['n_seeds']:>5}  "
              f"{p['balanced_accuracy_mean'] * 100:6.1f}% ± {p['balanced_accuracy_std'] * 100:4.1f}  {auc:>13}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Level 1 noise sweep: accuracy against SNR (matched).")
    ap.add_argument("--dataset", required=True, help="clean dataset folder (labels.csv, metadata.json, iq/)")
    ap.add_argument("--snr", type=float, nargs="+", help="SNR points in dB (full-band definition)")
    ap.add_argument("--seeds", type=int, default=5, help="noise seeds per SNR point (default 5)")
    ap.add_argument("--noise", default="awgn", choices=NOISE_TYPES, help="noise type (default awgn)")
    ap.add_argument("--noise-model-path", help="for --noise fitted: the folder made by "
                                               "scripts/fit_noise_model.py, or one model .json")
    ap.add_argument("--catalog", help="for a folder of models: the corpus_catalog.csv the "
                                      "dataset was built from")
    ap.add_argument("--pilot", action="store_true",
                    help=f"quick coarse run: SNR {PILOT_SNR_DB}, 1 seed, to find where accuracy falls")
    ap.add_argument("--out", help="output folder (default: <dataset>/sweep_<noise>[_pilot])")
    ap.add_argument("--base-seed", type=int, help="default: the dataset's own seed")
    ap.add_argument("--ref-power", type=float,
                    help="power the SNR is measured against (default: the dataset's msg_power). "
                         "Use 1.0 for a control dataset built with msg_power 1e-6")
    ap.add_argument("--score-on", choices=["test", "heldout"], default="test",
                    help="test (default, as validation_report.md) or heldout (val + test together)")
    a = ap.parse_args(argv)

    if a.pilot:
        snr, seeds = PILOT_SNR_DB, 1
    else:
        if not a.snr:
            ap.error("give --snr points, or use --pilot first")
        snr, seeds = a.snr, a.seeds
    if seeds < 1:
        ap.error("--seeds must be >= 1")
    out = a.out or os.path.join(a.dataset, f"sweep_{a.noise}" + ("_pilot" if a.pilot else ""))

    print(f"Noise sweep: {a.noise}, SNR {snr} dB, {seeds} seed(s) per point, matched train/test")
    rows, info = run_sweep(a.dataset, snr, seeds, a.noise, a.base_seed, score_on=a.score_on,
                           ref_power=a.ref_power, noise_model_path=a.noise_model_path,
                           catalog_path=a.catalog)
    if info["is_control"]:
        print(f"  CONTROL: messages at power {info['dataset_msg_power']:g}, noise set against "
              f"{info['ref_power']:g}. Anything clearly above 50% is not from the messages.")
    elif info["dataset_msg_power"] < 1e-3 and a.ref_power is None:
        print("  [WARNING] this dataset's msg_power is tiny but no --ref-power was given: the "
              "noise is scaled to the tiny messages. For a control, add --ref-power 1.0.")
    csv_path, json_path = write_outputs(rows, info, out)
    with open(json_path, encoding="utf-8") as f:
        print_table(json.load(f)["points"])
    print(f"\n  scored on '{info['scored_split']}' ({rows[0]['n_test']} examples, "
          f"{rows[0]['pos_test']} with a message); {info['runtime_s']} s")
    if info["inband_offset_db"] is not None:
        print(f"  in-band SNR = full-band SNR + {info['inband_offset_db']:.1f} dB")
    if rows[0]["pos_test"] < 20:
        print(f"  [WARNING] only {rows[0]['pos_test']} scored examples contain a message: balanced "
              f"accuracy will jump around. Use more recordings, or --score-on heldout.")
    print(f"  clean row should match validation_report.md (with --score-on test); wrote\n    {csv_path}\n    {json_path}")


if __name__ == "__main__":
    main()

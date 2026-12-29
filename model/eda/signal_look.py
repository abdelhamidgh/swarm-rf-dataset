#!/usr/bin/env python3
"""Signal-level look at the swarm RF examples. Read-only on the datasets.

Sources: No external code adapted.

What it does (train + val rows only, the test split is never read):
  1. Reads a sample of examples from each dataset folder (all positives of
     train + val, plus random negatives), one file at a time.
  2. Per example: basic IQ facts (dtype, shape, finite, power, noise floor),
     where the logged message packet sits, and how far it stands above the
     floor in the centre band and in the bands next to it.
  3. Three fixed, hand-set reference detectors (nothing is trained):
       energy    rise of the centre-band energy (|f| <= 2 MHz) over its median
       contrast  centre band (|f| <= 2 MHz) against its flanks (2.6-5 MHz),
                 averaged over one packet length (0.227 ms)
       symrate   strength of the 3 MHz symbol-rate line in |x|^2 of the
                 low-passed signal, over one packet length
  4. Writes plots, a per-example CSV and a JSON summary next to this file.

Usage:
  python3 signal_look.py --root ~/swarm_task1 --out ~/swarm_task1/model_runs/eda
"""
import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import scipy.fft
import scipy.signal
from sklearn.metrics import average_precision_score, roc_auc_score

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

FS = 60e6
N_SAMPLES = 300_000
NFFT, HOP = 256, 64
WIN = scipy.signal.get_window("hann", NFFT).astype(np.float32)
WIN_ENERGY = float((WIN.astype(np.float64) ** 2).sum())
FREQ = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / FS))          # Hz, low to high
CENTER = np.abs(FREQ) <= 2.0e6                                 # the message band
FLANK = (np.abs(FREQ) >= 2.6e6) & (np.abs(FREQ) <= 5.0e6)      # just outside it
PKT_SAMPLES = 13_620                                           # median packet, 0.227 ms
PKT_FRAMES = PKT_SAMPLES // HOP                                # 212 STFT frames
DEC = 4                                                        # 60 -> 15 MS/s for the symbol-rate check
LOWPASS = scipy.signal.firwin(129, 2.7e6, fs=FS).astype(np.float32)
SYM_RATE = 3e6
PKT_DEC = PKT_SAMPLES // DEC
EPS = 1e-12
DETECTORS = ["energy", "contrast", "symrate"]

# name, folder under --root, number of examples to read
DATASETS = [
    ("out_countryside", "test_sample/out_countryside", 1000),
    ("b6_blue6", "test_sample/b6_blue6", 500),
    ("final_base", "test_final/base", 500),
    ("final_countryside", "test_final/countryside", 500),
]
SNR_BINS = [(-10, 5), (5, 10), (10, 15), (15, 20), (20, 60)]


def stft_power(x):
    """Power spectrogram, shape (256 freq bins low->high, 4684 frames)."""
    frames = np.lib.stride_tricks.sliding_window_view(x, NFFT)[::HOP]
    X = scipy.fft.fft(frames * WIN, axis=1)
    P = (X.real ** 2 + X.imag ** 2) / WIN_ENERGY          # mean over bins = power per sample
    return np.fft.fftshift(P, axes=1).T


def boxcar(v, length):
    """Moving average over `length` points (valid part only)."""
    dtype = np.complex128 if np.iscomplexobj(v) else np.float64
    c = np.concatenate([np.zeros(1, dtype), np.cumsum(v, dtype=dtype)])
    return (c[length:] - c[:-length]) / length


def db(v):
    return 10.0 * np.log10(np.asarray(v, dtype=np.float64) + EPS)


def process(job):
    """Read one example and return its numbers. `job` is a dict."""
    t0 = time.perf_counter()
    x = np.load(job["path"])
    t1 = time.perf_counter()
    out = {k: job[k] for k in ("dataset", "id", "split", "label", "snr_db", "n_packets_log")}
    out["dtype"] = str(x.dtype)
    out["n_samples"] = int(x.shape[0])
    out["finite"] = bool(np.isfinite(x.real).all() and np.isfinite(x.imag).all())
    power = x.real ** 2 + x.imag ** 2
    out["mean_power_db"] = float(db(power.mean()))
    out["max_abs"] = float(np.sqrt(power.max()))

    P = stft_power(x)
    wide = P.mean(0)
    out["floor_db"] = float(db(np.percentile(wide, 10)))        # quiet-time level, all bins
    out["busy_frac"] = float((wide > 10 * np.percentile(wide, 10)).mean())   # share of time 10 dB above the floor

    C = P[CENTER].mean(0)
    F = P[FLANK].mean(0)
    Cs, Fs = boxcar(C, PKT_FRAMES), boxcar(F, PKT_FRAMES)
    out["energy"] = float(db(Cs.max()) - db(np.median(Cs)))
    out["contrast"] = float((db(Cs) - db(Fs)).max())

    y = scipy.signal.fftconvolve(x, LOWPASS, mode="same")[::DEC]
    p = (y.real ** 2 + y.imag ** 2).astype(np.float64)
    z = p * np.exp(-2j * np.pi * (SYM_RATE / (FS / DEC)) * np.arange(len(p)))
    out["symrate"] = float((np.abs(boxcar(z, PKT_DEC)) / (boxcar(p, PKT_DEC) + EPS)).max())

    # where the logged packet sits (positives only; used for description, never as a model input)
    out["pkt_center_excess_db"] = np.nan
    out["pkt_flank_excess_db"] = np.nan
    out["pkt_start"] = np.nan
    out["pkt_end"] = np.nan
    if job["packets"]:
        a, b = max(job["packets"], key=lambda ab: ab[1] - ab[0])
        a, b = max(a, 0), min(b, N_SAMPLES)
        i0, i1 = -(-a // HOP), (b - NFFT) // HOP
        out["pkt_start"], out["pkt_end"] = a, b
        if i1 > i0:
            out["pkt_center_excess_db"] = float(db(C[i0:i1 + 1].mean()) - db(np.percentile(C, 10)))
            out["pkt_flank_excess_db"] = float(db(F[i0:i1 + 1].mean()) - db(np.percentile(F, 10)))
    t2 = time.perf_counter()
    out["load_ms"] = (t1 - t0) * 1e3
    out["proc_ms"] = (t2 - t1) * 1e3
    return out


def build_jobs(root, limit, seed):
    """Pick the sample: train + val rows only, partial rows dropped."""
    rng = np.random.default_rng(seed)
    jobs, weights = [], {}
    for name, rel, n_read in DATASETS:
        folder = os.path.join(root, rel)
        lab = pd.read_csv(os.path.join(folder, "labels.csv"))
        lab = lab[lab["split"].isin(["train", "val"]) & ~lab["interdrone_partial"].astype(bool)]
        log = pd.read_csv(os.path.join(folder, "insertion_log.csv"), low_memory=False)
        log = log[log["inserted"].astype(str) == "True"]
        by_pair = {k: g[["pkt_start", "pkt_end", "msg_snr_db"]].to_numpy(dtype=float)
                   for k, g in log.groupby("source_pair")}
        y = lab["interdrone_present"].astype(bool)
        pos, neg = lab[y], lab[~y]
        n_pos_all = int(len(pos))
        if limit:
            pos = pos.iloc[: limit // 2]
            n_read = limit
        n_neg = min(len(neg), max(n_read - len(pos), 0))
        neg_s = neg.iloc[np.sort(rng.choice(len(neg), n_neg, replace=False))]
        weights[name] = {"neg_weight": len(neg) / max(n_neg, 1), "n_neg_all": int(len(neg)),
                         "n_pos_all": n_pos_all, "n_neg_read": int(n_neg)}
        for _, r in pd.concat([pos, neg_s]).iterrows():
            packets, snr = [], np.nan
            if bool(r["interdrone_present"]):
                rows = by_pair.get(r["source_pair"], np.empty((0, 3)))
                hit = rows[(rows[:, 1] > r["start_sample"]) & (rows[:, 0] < r["end_sample"])]
                packets = [(int(a - r["start_sample"]), int(b - r["start_sample"])) for a, b, _ in hit]
                snr = float(np.nanmax(hit[:, 2])) if len(hit) else np.nan
            jobs.append({"dataset": name, "id": r["id"], "split": r["split"],
                         "label": int(bool(r["interdrone_present"])), "snr_db": snr,
                         "n_packets_log": len(packets), "packets": packets,
                         "path": os.path.join(folder, "iq", f"{r['id']}.npy")})
    return jobs, weights


def summarise(df, weights):
    """Per-dataset numbers for the JSON summary and the printed report."""
    summary = {}
    for name, g in df.groupby("dataset", sort=False):
        y = g["label"].to_numpy()
        w = np.where(y == 1, 1.0, weights[name]["neg_weight"])
        pos = g[g["label"] == 1]
        q = lambda s: [round(float(v), 2) for v in np.nanpercentile(s, [10, 50, 90])]
        s = {
            "n_read": int(len(g)), "positives_read": int(y.sum()),
            "splits_read": sorted(g["split"].unique().tolist()),
            "dtype": sorted(g["dtype"].unique().tolist()),
            "n_samples": sorted(int(v) for v in g["n_samples"].unique()),
            "all_finite": bool(g["finite"].all()),
            "mean_power_db_p10_p50_p90": q(g["mean_power_db"]),
            "floor_db_p10_p50_p90": q(g["floor_db"]),
            "max_abs_p50_max": [round(float(g["max_abs"].median()), 3), round(float(g["max_abs"].max()), 3)],
            "busy_frac_p10_p50_p90": q(g["busy_frac"]),
            "packet_center_excess_db_p10_p50_p90": q(pos["pkt_center_excess_db"]),
            "packet_center_excess_minus_logged_snr_db_p50":
                round(float(np.nanmedian(pos["pkt_center_excess_db"] - pos["snr_db"])), 2),
            "packet_flank_excess_db_p10_p50_p90": q(pos["pkt_flank_excess_db"]),
            "packets_in_quiet_gap_share":      # flanks within 3 dB of their floor during the packet
                round(float((pos["pkt_flank_excess_db"].dropna() <= 3).mean()), 3),
            "detectors": {},
        }
        for d in DETECTORS:
            sc = g[d].to_numpy()
            thr = np.quantile(sc[y == 0], 0.95)            # 5% false alarms on the sampled negatives
            by_snr = {}
            for lo, hi in SNR_BINS:
                m = (pos["snr_db"] >= lo) & (pos["snr_db"] < hi)
                if m.sum():
                    by_snr[f"{lo}..{hi} dB"] = {"n": int(m.sum()),
                                               "detected": round(float((pos.loc[m, d] > thr).mean()), 3)}
            s["detectors"][d] = {
                "roc_auc": round(float(roc_auc_score(y, sc)), 4),
                "pr_auc_at_true_prevalence": round(float(average_precision_score(y, sc, sample_weight=w)), 4),
                "n": int(len(g)), "positives": int(y.sum()),
                "detected_at_5pct_false_alarm": round(float((sc[y == 1] > thr).mean()), 3),
                "detected_by_snr_at_5pct_false_alarm": by_snr,
            }
        s["prevalence_train_val"] = round(
            weights[name]["n_pos_all"] / (weights[name]["n_pos_all"] + weights[name]["n_neg_all"]), 4)
        summary[name] = s
    return summary


def pick_examples(df):
    """Per dataset: three single-packet train positives (high / median / low SNR) and one negative."""
    picks = {}
    for name, g in df.groupby("dataset", sort=False):
        pos = g[(g["label"] == 1) & (g["n_packets_log"] == 1) & (g["split"] == "train")
                & g["pkt_center_excess_db"].notna()].sort_values("snr_db")
        idx = [int(round(f * (len(pos) - 1))) for f in (0.9, 0.5, 0.1)]
        neg = g[(g["label"] == 0) & (g["split"] == "train")]
        picks[name] = [pos.iloc[i] for i in idx] + [neg.iloc[0]]
    return picks


def pool_128(P):
    """Mean-power pooling of a (256, 4684) spectrogram to (128, 128)."""
    Pf = P.reshape(128, 2, -1).mean(1)
    edges = np.linspace(0, Pf.shape[1], 129).astype(int)
    return np.add.reduceat(Pf, edges[:-1], axis=1) / np.diff(edges), edges


def make_plots(df, paths, out):
    picks = pick_examples(df)
    ext_full = [0, N_SAMPLES / FS * 1e3, FREQ[0] / 1e6, FREQ[-1] / 1e6]

    # 1. whole examples
    fig, axes = plt.subplots(len(picks), 4, figsize=(17, 3.2 * len(picks)), squeeze=False)
    cache = {}
    for i, (name, rows) in enumerate(picks.items()):
        for j, r in enumerate(rows):
            P = stft_power(np.load(paths[(name, r["id"])]))
            cache[(name, j)] = P
            Pt = P[:, : (P.shape[1] // 8) * 8].reshape(NFFT, -1, 8).mean(2)
            img = db(Pt)
            ax = axes[i, j]
            ax.imshow(img, origin="lower", aspect="auto", extent=ext_full, cmap="viridis",
                      vmin=np.percentile(img, 5), vmax=np.percentile(img, 99.8))
            if r["label"] == 1:
                a, b = r["pkt_start"] / FS * 1e3, r["pkt_end"] / FS * 1e3
                ax.add_patch(Rectangle((a - 0.04, -3.5), b - a + 0.08, 7.0, fill=False, ec="red", lw=1.2))
                ax.set_title(f"{name}: message, logged SNR {r['snr_db']:.1f} dB", fontsize=9)
            else:
                ax.set_title(f"{name}: no message", fontsize=9)
            ax.set_xlabel("time (ms)", fontsize=8)
            ax.set_ylabel("frequency (MHz)", fontsize=8)
    fig.suptitle("Whole 5 ms examples, 256-point STFT (hop 64), time averaged x8. Red box = logged message.", fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "spectrogram_examples.png"), dpi=90)
    plt.close(fig)

    # 2. zoom on the message: native STFT against the 128 x 128 pooled picture
    fig, axes = plt.subplots(len(picks), 3, figsize=(15, 3.4 * len(picks)), squeeze=False)
    for i, (name, rows) in enumerate(picks.items()):
        r, P = rows[1], cache[(name, 1)]                       # the median-SNR positive
        mid = 0.5 * (r["pkt_start"] + r["pkt_end"])
        t_lo, t_hi = max(mid - 0.5e-3 * FS, 0), min(mid + 0.5e-3 * FS, N_SAMPLES)
        f_sel = np.abs(FREQ) <= 10e6
        k0, k1 = int(t_lo // HOP), int(t_hi // HOP)
        img = db(P[f_sel][:, k0:k1])
        vmin, vmax = np.percentile(img, 5), np.percentile(img, 99.8)
        ext = [t_lo / FS * 1e3, t_hi / FS * 1e3, -10, 10]
        axes[i, 0].imshow(img, origin="lower", aspect="auto", extent=ext, cmap="viridis", vmin=vmin, vmax=vmax)
        axes[i, 0].set_title(f"{name}: native STFT, zoom (SNR {r['snr_db']:.1f} dB)", fontsize=9)
        pooled, edges = pool_128(P)
        pimg = db(pooled)
        axes[i, 1].imshow(pimg, origin="lower", aspect="auto", extent=ext_full, cmap="viridis",
                          vmin=np.percentile(pimg, 5), vmax=np.percentile(pimg, 99.8))
        a, b = r["pkt_start"] / FS * 1e3, r["pkt_end"] / FS * 1e3
        axes[i, 1].add_patch(Rectangle((a - 0.04, -3.5), b - a + 0.08, 7.0, fill=False, ec="red", lw=1.2))
        axes[i, 1].set_title(f"{name}: whole example pooled to 128 x 128", fontsize=9)
        c0 = int(np.searchsorted(edges, k0, side="right") - 1)
        c1 = int(np.searchsorted(edges, k1, side="left"))
        f128 = FREQ.reshape(128, 2).mean(1)
        fs_sel = np.abs(f128) <= 10e6
        zimg = pimg[fs_sel][:, c0:c1]
        axes[i, 2].imshow(zimg, origin="lower", aspect="auto", extent=ext, cmap="viridis",
                          vmin=vmin, vmax=vmax, interpolation="nearest")
        axes[i, 2].set_title(f"{name}: same zoom at 128 x 128 ({zimg.shape[1]} x {zimg.shape[0]} pixels shown)", fontsize=9)
        for ax in axes[i]:
            ax.set_xlabel("time (ms)", fontsize=8)
            ax.set_ylabel("frequency (MHz)", fontsize=8)
    fig.suptitle("Is the message still visible after pooling to 128 x 128? (median-SNR message per dataset)", fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "zoom_resolution.png"), dpi=90)
    plt.close(fig)

    # 3. reference detector scores
    names = list(picks)
    fig, axes = plt.subplots(len(names), 3, figsize=(15, 3.0 * len(names)), squeeze=False)
    for i, name in enumerate(names):
        g = df[df["dataset"] == name]
        for j, d in enumerate(DETECTORS):
            ax = axes[i, j]
            lo, hi = np.percentile(g[d], [0.5, 99.5])
            bins = np.linspace(lo, hi, 50)
            ax.hist(g.loc[g["label"] == 0, d], bins=bins, density=True, alpha=0.6, label="no message")
            ax.hist(g.loc[g["label"] == 1, d], bins=bins, density=True, alpha=0.6, label="message")
            auc = roc_auc_score(g["label"], g[d])
            ax.set_title(f"{name}: {d}  (ROC AUC {auc:.3f}, n={len(g)}, pos={int(g['label'].sum())})", fontsize=9)
            ax.legend(fontsize=7)
    fig.suptitle("Three fixed reference detectors on train + val (nothing trained, not a test result)", fontsize=11)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "reference_detectors.png"), dpi=90)
    plt.close(fig)


def time_stft_torch(paths, n=16):
    """Batch STFT timing on CPU and on the Apple GPU (MPS)."""
    try:
        import torch
    except Exception as e:                                     # torch missing: report, don't fail
        return {"error": repr(e)}
    x = torch.from_numpy(np.stack([np.load(p) for p in paths[:n]]))
    res = {"batch": int(x.shape[0])}
    for dev in ["cpu"] + (["mps"] if torch.backends.mps.is_available() else []):
        try:
            xd = x.to(dev)
            win = torch.hann_window(NFFT, device=dev)
            f = lambda: torch.stft(xd, NFFT, HOP, window=win, center=False, return_complex=True).abs().square().sum().item()
            f()                                                # warm-up
            t0 = time.perf_counter()
            for _ in range(3):
                f()
            res[f"{dev}_ms_per_example"] = round((time.perf_counter() - t0) / 3 / x.shape[0] * 1e3, 2)
        except Exception as e:
            res[f"{dev}_error"] = repr(e)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.expanduser("~/swarm_task1"))
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="read only this many per dataset (quick check)")
    args = ap.parse_args()
    args.workers = min(args.workers, 4)                        # project rule: at most 4 parallel jobs
    os.makedirs(args.out, exist_ok=True)

    jobs, weights = build_jobs(args.root, args.limit, args.seed)
    assert not any(j["split"] == "test" for j in jobs), "test rows must not be read here"
    print(f"reading {len(jobs)} examples with {args.workers} workers (train + val only)", flush=True)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(args.workers) as ex:
        rows = list(ex.map(process, jobs))
    wall = time.perf_counter() - t0
    df = pd.DataFrame(rows)
    paths = {(j["dataset"], j["id"]): j["path"] for j in jobs}

    summary = summarise(df, weights)
    timing = {"examples": int(len(df)), "wall_s": round(wall, 1),
              "examples_per_s_with_workers": round(len(df) / wall, 1), "workers": args.workers,
              "load_ms_mean": round(float(df["load_ms"].mean()), 1),
              "numpy_stft_and_detectors_ms_mean": round(float(df["proc_ms"].mean()), 1),
              "torch_stft": time_stft_torch([j["path"] for j in jobs])}
    tag = "_quick" if args.limit else ""
    df.drop(columns=["load_ms", "proc_ms"]).to_csv(os.path.join(args.out, f"signal_scores{tag}.csv"), index=False)
    with open(os.path.join(args.out, f"signal_summary{tag}.json"), "w") as fh:
        json.dump({"sample": weights, "per_dataset": summary, "timing": timing,
                   "settings": {"nfft": NFFT, "hop": HOP, "center_band_hz": 2.0e6, "flank_band_hz": [2.6e6, 5.0e6],
                                "packet_frames": PKT_FRAMES, "seed": args.seed}}, fh, indent=2)
    if not args.limit:
        make_plots(df, paths, args.out)

    print(json.dumps({"per_dataset": summary, "timing": timing}, indent=1))


if __name__ == "__main__":
    main()

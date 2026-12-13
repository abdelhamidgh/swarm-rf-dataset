"""
diagnose_two_levels.py

Some recordings' quiet noise switches between a high and a low level (seen in
diagnose_wobble.py for Inspire 2 and Mavic Pro). This script finds the two states and
asks what the switch is:

  * same spectrum shape in both states, only louder  -> the receiver changed its gain
  * a different shape (extra power in some band)      -> another signal switches on and off;
                                                         its spectrum is (high - low)

It also measures what a two-level model would need: the level difference, the share of
time in each state, and how long each state lasts.

Uses the unseen quiet time (after the first --skip-ms, which the fit used), without the
packet cut (the cut can mistake the high state for packets). Windows far above the high
level (real packets) and windows next to a switch are left out.

Run from the src folder:
    python ../scripts/diagnose_two_levels.py
    python ../scripts/diagnose_two_levels.py --only INS_0010_02 INS_0010_03
Results: noise_validation/two_levels.md, two_levels.csv, two_levels_<recording>.png
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.io import load_conditioned, read_catalog                    # noqa: E402
from swarmrf.noise_model import quiet_segments, recording_model_names    # noqa: E402

DEFAULT = ["INS_0010_02", "INS_0010_03", "MA1_0010_00", "MA1_0010_01", "MAV_0010_00"]


def unseen_quiet(iq, mask, fs, skip_ms):
    out, total, cap = [], 0, int(skip_ms * 1e-3 * fs)
    for s, e in quiet_segments(mask, fs):
        if total < cap:
            total += e - s
            continue
        out.append(np.array(iq[s:e], dtype=np.complex64))
    return out


def otsu(x, bins=200):
    """Threshold that best splits x into two groups (Otsu's method)."""
    h, edges = np.histogram(x, bins=bins)
    c = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(h)
    w1 = w0[-1] - w0
    m0 = np.cumsum(h * c) / np.maximum(w0, 1)
    m1 = (np.sum(h * c) - np.cumsum(h * c)) / np.maximum(w1, 1)
    between = w0 * w1 * (m0 - m1) ** 2
    return float(c[np.argmax(between)])


def runs(states):
    """(state, length) of each run of equal values."""
    edges = np.flatnonzero(np.diff(states)) + 1
    starts = np.r_[0, edges]
    ends = np.r_[edges, len(states)]
    return [(int(states[a]), int(b - a)) for a, b in zip(starts, ends)]


def psd_of(chunks, fs, nfft=256):
    import scipy.signal as sig
    acc, w = None, 0
    for x in chunks:
        if len(x) < nfft:
            continue
        _, p = sig.welch(x - x.mean(), fs=fs, nperseg=nfft, return_onesided=False, detrend=False)
        acc = p * len(x) if acc is None else acc + p * len(x)
        w += len(x)
    return None if acc is None else np.fft.fftshift(acc / w)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find and describe two-level switching in the quiet noise.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0)
    ap.add_argument("--only", nargs="*", default=DEFAULT, help="recording names (default: Inspire 2, Mavic Pro and "
                    "one calm Mavic 2 recording for comparison); give none for all")
    ap.add_argument("--win-ms", type=float, default=0.06)
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rows, plots = [], {}
    for name, (_, r) in zip(recording_model_names(cat), cat.iterrows()):
        if a.only and name not in a.only:
            continue
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        win = max(1, int(round(a.win_ms * 1e-3 * fs)))
        pieces = [p for p in unseen_quiet(iq, mask, fs, a.skip_ms) if len(p) >= 20 * win]
        del iq, mask
        if not pieces:
            print(f"  {name}: no long unseen quiet stretch, skipped")
            continue

        # window powers in dB, pooled, and the split between the two levels
        wps = [np.mean(np.abs(p[:len(p) // win * win].astype(np.complex128)).reshape(-1, win) ** 2, axis=1)
               for p in pieces]
        db_all = 10 * np.log10(np.concatenate(wps))
        thr = otsu(db_all)
        low_mean = float(np.mean(db_all[db_all <= thr]))
        high_mean = float(np.mean(db_all[db_all > thr]))
        spread = float(np.mean([np.std(db_all[db_all <= thr]), np.std(db_all[db_all > thr])]))
        step_db = high_mean - low_mean
        clear = step_db > 4 * spread and step_db > 1.0          # two separate levels, not one wide one

        lo_chunks, hi_chunks, dwell = [], [], {0: [], 1: []}
        n_win = {0: 0, 1: 0}
        packets = 0
        for p, wp in zip(pieces, wps):
            db = 10 * np.log10(wp)
            st = (db > thr).astype(int)
            pk = db > high_mean + 3.0                              # real packets: far above the high level
            packets += int(pk.sum())
            rr = runs(st)
            pos = 0
            for k, (s, n) in enumerate(rr):
                inner = (k > 0 and k < len(rr) - 1)               # runs cut by the stretch edges are not full
                if inner:
                    dwell[s].append(n * a.win_ms)
                if n >= 3:                                        # skip the windows next to each switch
                    a0, a1 = pos + 1, pos + n - 1
                    keep = ~pk[a0:a1]
                    for j in np.flatnonzero(keep):
                        w0 = (a0 + j) * win
                        (hi_chunks if s else lo_chunks).append(p[w0:w0 + win])
                        n_win[s] += 1
                pos += n
        res = {"recording": name, "drone": r["drone_model"], "two_levels_clear": bool(clear),
               "level_step_db": round(step_db, 2), "spread_within_level_db": round(spread, 2),
               "share_low_pct": round(100 * n_win[0] / max(1, n_win[0] + n_win[1]), 1),
               "low_stay_ms_median": round(float(np.median(dwell[0])), 2) if dwell[0] else np.nan,
               "low_stay_ms_p90": round(float(np.percentile(dwell[0], 90)), 2) if dwell[0] else np.nan,
               "high_stay_ms_median": round(float(np.median(dwell[1])), 2) if dwell[1] else np.nan,
               "high_stay_ms_p90": round(float(np.percentile(dwell[1], 90)), 2) if dwell[1] else np.nan,
               "switches_per_ms": round((len(dwell[0]) + len(dwell[1])) /
                                        (sum(map(len, pieces)) / fs * 1e3), 3),
               "packet_windows_pct": round(100 * packets / len(db_all), 2)}

        verdict = "one level only"
        if clear and len(lo_chunks) > 20 and len(hi_chunks) > 20:
            # concatenating 3600-sample windows into longer runs is fine for a 256-bin Welch
            P_lo = psd_of([np.concatenate(lo_chunks[i:i + 30]) for i in range(0, len(lo_chunks), 30)], fs)
            P_hi = psd_of([np.concatenate(hi_chunks[i:i + 30]) for i in range(0, len(hi_chunks), 30)], fs)
            f = np.fft.fftshift(np.fft.fftfreq(256, 1 / fs)) / 1e6
            keep = np.abs(f) > 0.5                               # leave out the 0 Hz bin
            diff_db = 10 * np.log10(P_hi / P_lo)
            flat_spread = float(np.std(diff_db[keep]))
            extra = np.maximum(P_hi - P_lo * (10 ** (np.median(diff_db[keep]) / 10) if flat_spread < 0.5 else 1.0), 0)
            # where does the extra power sit? share of it within +-B MHz of its peak band
            ex = np.where(keep, P_hi - P_lo, 0)
            ex = np.maximum(ex, 0)
            band_share = {}
            for lo_f, hi_f, lab in [(-30, -10, "-30..-10"), (-10, -2, "-10..-2"), (-2, 2, "-2..+2"),
                                    (2, 10, "+2..+10"), (10, 30, "+10..+30")]:
                sel = (f >= lo_f) & (f < hi_f)
                band_share[lab] = float(ex[sel].sum() / max(ex.sum(), 1e-30))
            smooth = np.convolve(ex, np.ones(5) / 5, mode="same")
            peak_mhz = float(f[np.argmax(smooth)])
            if flat_spread < 0.5:
                verdict = "gain change (same shape, only louder)"
            else:
                verdict = f"extra signal switching on and off (its power peaks near {peak_mhz:+.1f} MHz)"
            res.update({"extra_peak_mhz": round(peak_mhz, 1),
                        "diff_db_mean": round(float(np.mean(diff_db[keep])), 2),
                        "diff_db_spread_over_freq": round(flat_spread, 2),
                        **{f"extra_share_{k}MHz": round(v, 2) for k, v in band_share.items()}})
            # I/Q gain and DC in each state
            for s_name, ch in (("low", lo_chunks), ("high", hi_chunks)):
                x = np.concatenate(ch)
                res[f"q_over_i_{s_name}"] = round(float(np.std(x.imag) / np.std(x.real)), 3)
                res[f"dc_db_{s_name}"] = round(float(10 * np.log10(abs(x.mean()) ** 2 / np.mean(np.abs(x) ** 2) + 1e-30)), 1)
            plots[name] = (db_all, thr, f, P_lo, P_hi, diff_db, keep)
        res["verdict"] = verdict
        rows.append(res)
        print(f"  {name}: {verdict}; step {step_db:.2f} dB, low {res['share_low_pct']}% of the time, "
              f"low lasts {res['low_stay_ms_median']} ms (median)")

    if not rows:
        raise SystemExit("Nothing measured.")
    d = pd.DataFrame(rows)
    d.to_csv(os.path.join(a.out, "two_levels.csv"), index=False)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
    for name, (db_all, thr, f, P_lo, P_hi, diff_db, keep) in plots.items():
        fig, ax = plt.subplots(1, 3, figsize=(11, 3))
        ax[0].hist(db_all - np.median(db_all), bins=120, color="#555555")
        ax[0].axvline(thr - np.median(db_all), color="#C44E52", lw=1, label="split between levels")
        ax[0].set_xlabel("window power vs median (dB)")
        ax[0].set_ylabel("windows")
        ax[0].legend(fontsize=7, frameon=False)
        ax[1].plot(f, 10 * np.log10(P_hi), color="k", lw=1, label="high level")
        ax[1].plot(f, 10 * np.log10(P_lo), color="#4C72B0", lw=1, label="low level")
        ax[1].set_xlabel("frequency offset (MHz)")
        ax[1].set_ylabel("power density (dB)")
        ax[1].legend(fontsize=7, frameon=False)
        ax[2].plot(f[keep], diff_db[keep], color="#C44E52", lw=1)
        ax[2].axhline(np.median(diff_db[keep]), color="#999999", lw=0.8, ls="--")
        ax[2].set_xlabel("frequency offset (MHz)")
        ax[2].set_ylabel("high minus low (dB)")
        ax[2].set_title("flat = gain change; a bump = an extra signal", fontsize=7.5)
        fig.suptitle(f"{name}: the two noise levels", fontsize=9, x=0.01, ha="left")
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, f"two_levels_{name}.png"), dpi=150)
        plt.close(fig)

    L = ["# Two-level switching in the quiet noise", "",
         f"Unseen quiet time (after the first {a.skip_ms:g} ms), no packet cut; windows of {a.win_ms:g} ms. "
         "Windows far above the high level (packets) and next to a switch are left out of the spectra.", "",
         "| Recording | Two clear levels? | Step | Time at the low level | Low lasts (median / 90%) | "
         "High lasts (median / 90%) | Switches per ms | What it is |",
         "|---|---|---|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.recording} | {'yes' if r.two_levels_clear else 'no'} | {r.level_step_db:.2f} dB | "
                 f"{r.share_low_pct:g}% | {r.low_stay_ms_median} / {r.low_stay_ms_p90} ms | "
                 f"{r.high_stay_ms_median} / {r.high_stay_ms_p90} ms | {r.switches_per_ms} | {r.verdict} |")
    extra_cols = [c for c in d.columns if c.startswith("extra_share_")]
    if extra_cols:
        L += ["", "Where the extra power of the high level sits (share of it per band), and the high-minus-low "
              "difference across frequency (0 Hz left out):", "",
              "| Recording | High - low, mean | spread over frequency | extra peaks at | " + " | ".join(c[12:] for c in extra_cols)
              + " | Q/I low / high | 0 Hz offset low / high |",
              "|---|---|---|---|" + "---|" * len(extra_cols) + "---|---|"]
        for r in d.to_dict("records"):
            if "diff_db_mean" not in r or pd.isna(r.get("diff_db_mean")):
                continue
            L.append(f"| {r['recording']} | {r['diff_db_mean']:+.2f} dB | {r['diff_db_spread_over_freq']:.2f} dB | "
                     f"{r['extra_peak_mhz']:+.1f} MHz | "
                     + " | ".join(f"{r[c]:.2f}" for c in extra_cols)
                     + f" | {r['q_over_i_low']} / {r['q_over_i_high']} | {r['dc_db_low']} / {r['dc_db_high']} dB |")
    L += ["", "## How to read it", "",
          "- **Gain change:** the high-minus-low difference is about the same at every frequency (spread "
          "under 0.5 dB). The receiver simply got louder; the noise shape did not change.",
          "- **Extra signal:** the difference is much larger in some band. Something in that band switches on "
          "and off; its spectrum is the high level minus the low level.",
          "- **For a two-level model:** the step, the share of time at the low level and how long each level "
          "lasts are what the model needs to copy.",
          "", "Pictures: two_levels_<recording>.png (level histogram, the two spectra, their difference)."]
    with open(os.path.join(a.out, "two_levels.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See '{os.path.join(a.out, 'two_levels.md')}' and the two_levels_*.png pictures.")


if __name__ == "__main__":
    main()

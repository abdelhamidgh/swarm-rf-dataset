"""
spectrogram_quiet.py

Looks at what is going on in a recording's "quiet" time. For each recording it:

  1. draws a spectrogram (frequency against time) of 40 ms around its longest quiet
     stretch, with the burst detector's decision (drone active / quiet) above it
  2. finds the frequency bands that the drone's own strong bursts occupy, and the bands
     that are occupied during the quiet time (more than 6 dB above the noise floor,
     at least 1 MHz wide, so the 0 Hz spike and narrow lines are not counted)
  3. says whether the quiet-time signal sits in the same band as the drone's bursts
     (then it is most likely the drone's own link, missed by the burst detector)
  4. measures how the quiet-time signal switches: share of time on, how long it stays
     on and off, and whether it repeats at a regular period

Run from the src folder:
    python ../scripts/spectrogram_quiet.py
    python ../scripts/spectrogram_quiet.py --only INS_0010_03
Results: noise_validation/quiet_spectrograms.md and quiet_spectrogram_<recording>.png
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
NFFT = 256


def avg_psd(chunks, fs):
    """Welch PSD (dB, fftshift order) averaged over chunks, weighted by length."""
    import scipy.signal as sig
    acc, w = None, 0
    for x in chunks:
        if len(x) < 4 * NFFT:
            continue
        _, p = sig.welch(x, fs=fs, nperseg=NFFT, noverlap=0, return_onesided=False, detrend=False)
        acc = p * len(x) if acc is None else acc + p * len(x)
        w += len(x)
    return None if acc is None else 10 * np.log10(np.fft.fftshift(acc / w) + 1e-30)


def occupied(psd_db, f_mhz, floor_db, min_width_mhz=1.0, above_db=6.0):
    """Frequency ranges (MHz) where psd_db is more than `above_db` over floor_db (both per
    frequency bin) and at least `min_width_mhz` wide."""
    on = psd_db > floor_db + above_db
    on[np.abs(f_mhz) < 0.5] = False                        # the 0 Hz spike is not a band
    on[np.abs(f_mhz) > 27.0] = False                       # the band edges, where the receiver filter cuts off
    out, k = [], 0
    while k < len(on):
        if on[k]:
            j = k
            while j + 1 < len(on) and on[j + 1]:
                j += 1
            if f_mhz[j] - f_mhz[k] + (f_mhz[1] - f_mhz[0]) >= min_width_mhz:
                out.append((round(float(f_mhz[k]), 1), round(float(f_mhz[j]), 1)))
            k = j + 1
        else:
            k += 1
    return out


def overlap(a, b):
    """Total width (MHz) where two lists of ranges overlap."""
    return sum(max(0.0, min(x1, y1) - max(x0, y0)) for x0, x1 in a for y0, y1 in b)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Spectrograms and occupied bands of the quiet time.")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--only", nargs="*", default=DEFAULT, help="recording names (give none for all)")
    ap.add_argument("--view-ms", type=float, default=40.0, help="length of the spectrogram picture")
    a = ap.parse_args(argv)

    import scipy.signal as sig
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 8})

    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for name, (_, r) in zip(recording_model_names(cat), cat.iterrows()):
        if a.only and name not in a.only:
            continue
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        segs = quiet_segments(mask, fs)
        if not segs:
            print(f"  {name}: no quiet time, skipped")
            continue
        f_mhz = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)) / 1e6

        # bands: the drone's strong bursts vs the quiet time
        act = np.flatnonzero(mask)
        burst_chunks, k, total = [], 0, 0
        edges = np.flatnonzero(np.diff(mask.astype(np.int8))) + 1
        bounds = np.r_[0, edges, len(mask)]
        for s, e in zip(bounds[:-1], bounds[1:]):
            if mask[s] and e - s >= 4 * NFFT:
                burst_chunks.append(np.asarray(iq[s:e]))
                total += e - s
                if total > 0.2 * fs:
                    break
        quiet_chunks = [np.asarray(iq[s:e]) for s, e in segs]
        P_burst = avg_psd(burst_chunks, fs)
        P_quiet = avg_psd(quiet_chunks, fs)
        # the floor: the quietest frames of the quiet time (lowest 20% of frame powers)
        frames = []
        for s, e in segs:
            x = np.asarray(iq[s:e])
            n = len(x) // NFFT
            if n:
                frames.append(x[:n * NFFT].reshape(n, NFFT))
        frames = np.concatenate(frames)
        fp = np.mean(np.abs(frames) ** 2, axis=1)
        low = frames[fp <= np.percentile(fp, 20)]
        busy = frames[(fp >= np.percentile(fp, 70)) & (fp <= np.percentile(fp, 99))]   # loud, but not packets
        P_floor = avg_psd([low.reshape(-1)], fs)                 # same method, frame by frame
        P_busy = avg_psd([busy.reshape(-1)], fs)
        bands_burst = occupied(P_burst, f_mhz, P_floor) if P_burst is not None else []
        # a band that is clearly stronger in the loud quiet moments than in the quietest ones
        bands_quiet = occupied(P_busy, f_mhz, P_floor, above_db=3.0)
        mid = (np.abs(f_mhz) > 0.5) & (np.abs(f_mhz) < 27.0)
        diff = P_busy - P_floor
        level_only = bool(np.std(diff[mid]) < 1.0)              # louder by the same amount everywhere
        if level_only:
            bands_quiet = []

        # switching of the quiet-time signal: power in its band, frame by frame
        on_share = on_ms = off_ms = period_ms = np.nan
        if bands_quiet:
            sel = np.zeros(NFFT, bool)
            for b0, b1 in bands_quiet:
                sel |= (f_mhz >= b0) & (f_mhz <= b1)
            spec = np.abs(np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)) ** 2
            band_db = 10 * np.log10(spec[:, sel].mean(axis=1) + 1e-30)
            # smooth over 8 frames (34 us) and split at the middle of the two modes
            band_db = np.convolve(band_db, np.ones(8) / 8, mode="same")
            thr = (np.percentile(band_db, 10) + np.percentile(band_db, 90)) / 2
            on = band_db > thr
            on_share = float(on.mean())
            fr_ms = NFFT / fs * 1e3
            ch = np.flatnonzero(np.diff(on.astype(np.int8))) + 1
            lens = np.diff(np.r_[0, ch, len(on)])
            states = on[np.r_[0, ch]]
            inner = slice(1, -1)
            on_ms = float(np.median(lens[inner][states[inner]]) * fr_ms) if np.any(states[inner]) else np.nan
            off_ms = float(np.median(lens[inner][~states[inner]]) * fr_ms) if np.any(~states[inner]) else np.nan
            z = on.astype(float) - on.mean()
            # regular period: the highest autocorrelation peak between 0.2 and 20 ms
            nlag = min(len(z) - 1, int(20 / fr_ms))
            acf = np.correlate(z[: min(len(z), 200000)], z[: min(len(z), 200000)], mode="full")
            acf = acf[len(acf) // 2:][: nlag + 1]
            acf = acf / (acf[0] + 1e-30)
            lo = int(0.2 / fr_ms)
            if nlag > lo + 2:
                k = lo + int(np.argmax(acf[lo:]))
                period_ms = float(k * fr_ms) if acf[k] > 0.3 else np.nan

        same = overlap(bands_quiet, bands_burst)
        width_q = sum(b1 - b0 for b0, b1 in bands_quiet)
        if level_only and np.median(diff[mid]) > 2.0:
            verdict = (f"the whole band gets louder and quieter by about {np.median(diff[mid]):.1f} dB "
                       "(a gain change, no extra signal)")
        elif not bands_quiet:
            verdict = "quiet time is quiet (no band above the floor)"
        elif width_q and same / width_q > 0.6:
            verdict = "a signal in the SAME band as the drone's bursts (most likely the drone's own link, missed by the burst detector)"
        else:
            verdict = "a signal in a DIFFERENT band from the drone's bursts (another device, or another channel of the drone)"
        row = {"recording": name, "drone": r["drone_model"],
               "burst_bands_mhz": "; ".join(f"{b0:+.1f} to {b1:+.1f}" for b0, b1 in bands_burst) or "-",
               "quiet_bands_mhz": "; ".join(f"{b0:+.1f} to {b1:+.1f}" for b0, b1 in bands_quiet) or "-",
               "quiet_signal_on_pct": round(100 * on_share, 1) if on_share == on_share else np.nan,
               "on_ms_median": round(on_ms, 2) if on_ms == on_ms else np.nan,
               "off_ms_median": round(off_ms, 2) if off_ms == off_ms else np.nan,
               "repeats_every_ms": round(period_ms, 2) if period_ms == period_ms else np.nan,
               "verdict": verdict}
        rows.append(row)
        print(f"  {name}: {verdict}; quiet bands {row['quiet_bands_mhz']}; burst bands {row['burst_bands_mhz']}")

        # picture: spectrogram around the longest quiet stretch
        s, e = max(segs, key=lambda t: t[1] - t[0])
        half = int(a.view_ms * 1e-3 * fs)
        v0 = max(0, s - half // 4)
        v1 = min(len(iq), v0 + half)
        x = np.asarray(iq[v0:v1])
        f, t, S = sig.spectrogram(x, fs=fs, nperseg=NFFT, noverlap=0, return_onesided=False, mode="psd")
        S = np.fft.fftshift(S, axes=0)
        step = max(1, S.shape[1] // 1200)
        S = S[:, : S.shape[1] // step * step].reshape(S.shape[0], -1, step).mean(axis=2)
        db = 10 * np.log10(S + 1e-30)
        fig = plt.figure(figsize=(10, 5.2))
        gs = fig.add_gridspec(3, 2, height_ratios=[0.25, 3, 0.0], width_ratios=[3, 1.1], hspace=0.08, wspace=0.25)
        ax0 = fig.add_subplot(gs[0, 0])
        ax0.plot(np.arange(v1 - v0) / fs * 1e3, mask[v0:v1].astype(int), color="#C44E52", lw=1)
        ax0.set_yticks([0, 1])
        ax0.set_yticklabels(["quiet", "active"])
        ax0.set_xlim(0, (v1 - v0) / fs * 1e3)
        ax0.set_xticks([])
        ax0.set_title(f"{name}: what the burst detector says (top) and the spectrogram (below)", fontsize=9, loc="left")
        ax1 = fig.add_subplot(gs[1, 0])
        lo_db, hi_db = np.percentile(db, 5), np.percentile(db, 99.5)
        ax1.imshow(db, aspect="auto", origin="lower", cmap="magma", vmin=lo_db, vmax=hi_db,
                   extent=[0, (v1 - v0) / fs * 1e3, f_mhz[0], f_mhz[-1]])
        ax1.set_xlabel("time (ms)")
        ax1.set_ylabel("frequency offset (MHz)")
        ax2 = fig.add_subplot(gs[1, 1])
        if P_burst is not None:
            ax2.plot(P_burst, f_mhz, color="#C44E52", lw=1, label="drone bursts")
        ax2.plot(P_quiet, f_mhz, color="k", lw=1, label="quiet time")
        ax2.plot(P_busy, f_mhz, color="#999999", lw=0.8, label="loudest quiet moments")
        ax2.plot(P_floor, f_mhz, color="#4C72B0", lw=1, label="noise floor")
        ax2.set_ylim(f_mhz[0], f_mhz[-1])
        ax2.set_xlabel("power density (dB)")
        ax2.set_yticklabels([])
        ax2.legend(fontsize=7, frameon=False, loc="lower right")
        fig.savefig(os.path.join(a.out, f"quiet_spectrogram_{name}.png"), dpi=140, bbox_inches="tight")
        plt.close(fig)
        del iq, mask

    if not rows:
        raise SystemExit("Nothing measured.")
    d = pd.DataFrame(rows)
    L = ["# What is in the quiet time?", "",
         "Bands at least 1 MHz wide (the 0 Hz spike and the outer band edges are not counted). 'Burst bands': "
         "more than 6 dB above the noise floor in the drone's own strong bursts. 'Quiet bands': more than 3 dB "
         "stronger in the loudest quiet moments than in the quietest ones (the noise floor), so something "
         "switches on there during the time the burst detector calls quiet.", "",
         "| Recording | Drone burst bands (MHz) | Quiet-time bands (MHz) | Signal on | On lasts | Off lasts | Repeats every | What it is |",
         "|---|---|---|---|---|---|---|---|"]
    for r in d.itertuples():
        L.append(f"| {r.recording} | {r.burst_bands_mhz} | {r.quiet_bands_mhz} | {r.quiet_signal_on_pct}% | "
                 f"{r.on_ms_median} ms | {r.off_ms_median} ms | {r.repeats_every_ms} ms | {r.verdict} |")
    L += ["", "Pictures: quiet_spectrogram_<recording>.png. Left: frequency against time around the longest "
          "quiet stretch (bright = strong), with the burst detector's decision above. Right: the average spectrum "
          "of the drone's bursts (red), of the quiet time (black) and of the quietest moments (blue, the noise floor)."]
    with open(os.path.join(a.out, "quiet_spectrograms.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See '{os.path.join(a.out, 'quiet_spectrograms.md')}' and the quiet_spectrogram_*.png pictures.")


if __name__ == "__main__":
    main()

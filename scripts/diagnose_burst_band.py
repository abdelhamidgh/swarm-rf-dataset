"""
diagnose_burst_band.py

Review question on the band-signal PR: Level 0 keeps each drone's samples where its
activity mask is on (overlay.overlap_overlay) and zeroes the gaps, and Level 1 now fills
the gaps with clean fitted noise. If a band signal (on the DJI drones most likely the video
link) is also on during the drone's bursts, the generated examples show a band that
appears exactly when a burst starts and vanishes when it ends, which a real receiver never
sees: a possible shortcut for a model, and a hint at the drone type.

For each recording this script:
  (a) measures how often the band is present in the real recording, in quiet time and in
      burst time, and around burst starts (from 1 ms before to 1 ms after);
  (b) builds a Level 1 example the way the dataset does (overlap_overlay with this drone
      alone, then noise.add_noise with the fitted model at this recording's clean noise
      level) and measures the same there;
  (c) draws spectrograms of a few milliseconds around a burst: real recording vs Level 1;
  (e) control: a burst on or near a band edge hides the edge contrast, so "band present"
      undercounts during bursts. A synthetic band that is on ALL the time, of the same width
      as the real one and with the same typical edge contrast, is added to the real recording at a free place in the
      spectrum (its mirror image when that is free); how often IT is found during bursts is
      the detection rate there, and the real band's share is corrected by it.
  (d) measures how much the noise floor (the median over the band, the band signal left out)
      jumps during bursts. Level 0 keeps the recording's own noise inside the bursts and
      Level 1 adds fitted noise on top, so in Level 1 the floor rises during every burst; the
      jump depends on how strong the added noise is against the recorded noise, i.e. on the
      SNR (--snr; default: the recording's own clean noise level, the worst case).

"Band present" in a 0.06 ms window = the band's two edges both stand out: the bins just
inside each edge are more than --edge-db above the bins just outside it. A video link is a
flat block with sharp edges at fixed frequencies; a hopping burst rarely has edges exactly
there.

Run from the src folder:
    python ../scripts/diagnose_burst_band.py --models noise_model_v3 --out noise_validation_v3 --skip-ms 600
(default recordings INS_0010_03 and MA1_0010_01; --only for others).
Results: burst_band.md, burst_band.csv, burst_band_<recording>.png in the --out folder.
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, os.getcwd())

from swarmrf.config import Config                                              # noqa: E402
from swarmrf.io import load_conditioned, read_catalog                          # noqa: E402
from swarmrf.noise import add_noise                                            # noqa: E402
from swarmrf.noise_model import (FittedNoise, model_file_name, quiet_segments,  # noqa: E402
                                 recording_model_names, clean_like_fit, remove_band_signals)
from swarmrf.overlay import overlap_overlay                                    # noqa: E402

NFFT, NBINS = 256, 64


def window_spectra(x, fs, win):
    """Spectrum (NBINS bins, fftshift order) of each `win`-sample window of x, in chunks."""
    nw = len(x) // win
    fpw = max(1, win // NFFT)
    per = NFFT // NBINS
    hann = np.hanning(NFFT)
    out = np.empty((nw, NBINS))
    for a in range(0, nw, 2000):
        b = min(nw, a + 2000)
        seg = x[a * win:b * win].reshape(b - a, win)[:, :fpw * NFFT].reshape(b - a, fpw, NFFT)
        p = np.abs(np.fft.fft(seg * hann, axis=2)) ** 2
        out[a:b] = np.fft.fftshift(p.mean(axis=1), axes=1).reshape(b - a, NBINS, per).mean(axis=2) + 1e-30
    return out


def window_spectra_plus(x, fs, win, add):
    """window_spectra of x + add(start_sample, n) without building the sum in memory;
    `add` is called on consecutive ranges, in order."""
    nw = len(x) // win
    fpw = max(1, win // NFFT)
    per = NFFT // NBINS
    hann = np.hanning(NFFT)
    out = np.empty((nw, NBINS))
    for a in range(0, nw, 2000):
        b = min(nw, a + 2000)
        seg = np.asarray(x[a * win:b * win], dtype=np.complex64) + add(a * win, (b - a) * win)
        seg = seg.reshape(b - a, win)[:, :fpw * NFFT].reshape(b - a, fpw, NFFT)
        p = np.abs(np.fft.fft(seg * hann, axis=2)) ** 2
        out[a:b] = np.fft.fftshift(p.mean(axis=1), axes=1).reshape(b - a, NBINS, per).mean(axis=2) + 1e-30
    return out


def control_band(f, inside, fs, avoid_margin_mhz=2.0, edge_mhz=25.0):
    """(lo, hi) MHz for a control band of the real band's width at a free place: its mirror
    image if free, else the free place closest to it. None if there is no room."""
    idx = np.flatnonzero(inside)
    lo, hi = f[idx[0]], f[idx[-1]]
    w = hi - lo
    taken = (lo - avoid_margin_mhz, hi + avoid_margin_mhz)
    def free(c):
        a, b = c - w / 2, c + w / 2
        return a > -edge_mhz and b < edge_mhz and (b < taken[0] or a > taken[1]) and (b < -1.0 or a > 1.0)
    want = -(lo + hi) / 2
    for c in sorted(np.arange(-edge_mhz, edge_mhz, 0.25), key=lambda c: abs(c - want)):
        if free(c):
            return c - w / 2, c + w / 2
    return None


def band_maker(fs, lo_mhz, hi_mhz, power, seed):
    """add(start, n) for presence checks: a flat band from lo to hi MHz with total `power`,
    made in order with a running filter (no full-length array)."""
    from scipy.signal import firwin, lfilter
    h = firwin(257, (hi_mhz - lo_mhz) / 2 * 1e6, fs=fs)
    h = h / np.sqrt(np.sum(h ** 2))                           # unit-power output for unit-power input
    c = (lo_mhz + hi_mhz) / 2 * 1e6
    rng = np.random.default_rng(seed)
    state = {"zi": np.zeros(len(h) - 1, dtype=np.complex128)}
    amp = np.sqrt(power)
    def add(start, n):
        w = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
        y, state["zi"] = lfilter(h, 1, w, zi=state["zi"])
        return (amp * y * np.exp(2j * np.pi * c / fs * (start + np.arange(n)))).astype(np.complex64)
    return add


def band_bins(band_mhz, fs):
    lo, hi = [float(v) for v in band_mhz.split(" to ")]
    f = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)).reshape(NBINS, NFFT // NBINS).mean(axis=1) / 1e6
    inside = (f >= lo) & (f <= hi)
    idx = np.flatnonzero(inside)
    return f, inside, idx[0], idx[-1]


def presence(P, first, last, edge_db):
    """Per window: the smaller of the two edge contrasts (dB) and whether both exceed edge_db.
    Edge contrast = mean of the 2 bins just inside the edge minus the 2 just outside."""
    d = 10 * np.log10(P)
    n = P.shape[1]
    def contrast(i_in, i_out):
        i_in = [i for i in i_in if 0 <= i < n]
        i_out = [i for i in i_out if 0 <= i < n]
        if not i_in or not i_out:
            return np.full(P.shape[0], np.nan)
        return d[:, i_in].mean(axis=1) - d[:, i_out].mean(axis=1)
    lo = contrast([first, first + 1], [first - 2, first - 1])
    hi = contrast([last - 1, last], [last + 1, last + 2])
    c = np.fmin(lo, hi)
    return c, c > edge_db


def around_starts(flag, mask_w, before, after):
    """Mean of `flag` from `before` windows before to `after` windows after each burst start."""
    starts = np.flatnonzero(np.diff(mask_w.astype(np.int8)) == 1) + 1
    starts = starts[(starts >= before) & (starts + after < len(flag))]
    if len(starts) == 0:
        return None
    return np.mean([flag[s - before:s + after] for s in starts], axis=0), len(starts)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Does the band signal show up only with the bursts in Level 1?")
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--models", default="noise_model")
    ap.add_argument("--out", default="noise_validation")
    ap.add_argument("--skip-ms", type=float, default=400.0, help="quiet time the fit read (for the noise level)")
    ap.add_argument("--only", nargs="*", default=["INS_0010_03", "MA1_0010_01"])
    ap.add_argument("--edge-db", type=float, default=3.0)
    ap.add_argument("--snr", type=float, nargs="*", default=[20.0, 10.0, 0.0],
                    help="dataset SNRs (dB, message over added noise) for the floor jump; the band check "
                         "and the pictures use the recording's own clean noise level")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)

    cfg = Config()
    rng = np.random.default_rng(a.seed)
    cat = read_catalog(a.catalog).reset_index(drop=True)
    os.makedirs(a.out, exist_ok=True)
    rows, curves, pics = [], {}, {}
    for name, (_, r) in zip(recording_model_names(cat), cat.iterrows()):
        if a.only and name not in a.only:
            continue
        mpath = os.path.join(a.models, model_file_name(name))
        if not os.path.exists(mpath):
            print(f"  {name}: no model, skipped")
            continue
        model = FittedNoise.load(mpath)
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        win = max(1, int(round(0.06e-3 * fs)))
        quiet = [np.array(iq[s:e], dtype=np.complex64) for s, e in quiet_segments(mask, fs)]
        info = model.info or {}
        _, bst = remove_band_signals(quiet, fs, above_db=float(info.get("band_db", 3.0)))
        if not bst["band_mhz"]:
            print(f"  {name}: no band signal found in its quiet time, nothing to check")
            rows.append({"recording": name, "band_mhz": "", "note": "no band signal in the quiet time"})
            continue
        clean, _, _, _ = clean_like_fit(quiet, fs, model)
        noise_power = float(np.mean(np.abs(np.concatenate(clean)) ** 2)) if clean else float(np.mean(np.abs(np.concatenate(quiet)) ** 2))
        del quiet, clean
        f, inside, first, last = band_bins(bst["band_mhz"], fs)

        # (a) the real recording
        nw = len(iq) // win
        mask_w = np.asarray(mask[:nw * win]).reshape(nw, win).mean(axis=1) > 0.5
        P_real = window_spectra(np.asarray(iq), fs, win)
        c_real, on_real = presence(P_real, first, last, a.edge_db)

        # (e) control: a synthetic always-on band of the same width and strength elsewhere
        ctrl = control_band(f, inside, fs)
        ctrl_row = {}
        if ctrl is not None:
            c_in = (f >= ctrl[0]) & (f <= ctrl[1])
            c_idx = np.flatnonzero(c_in)
            off_q = ~mask_w & ~on_real                               # quiet windows without the band
            ref = off_q if off_q.sum() >= 20 else ~mask_w
            on_q = ~mask_w & on_real
            target = float(np.median(c_real[on_q])) if on_q.sum() >= 20 else 6.0   # the real band's edge contrast
            noise_slice = float(P_real[ref][:, c_in].mean())
            unit = window_spectra_plus(np.zeros(min(len(iq), 200 * win), np.complex64), fs, win,
                                       band_maker(fs, ctrl[0], ctrl[1], 1.0, a.seed + 1))[:, c_in].mean()
            # the strength that gives the control the same typical edge contrast in quiet time,
            # found on a stretch of the recording (bisection on the level)
            n_try = min(nw, 6000)
            quiet_try = ~mask_w[:n_try]
            def contrast_at(log_p):
                P = window_spectra_plus(np.asarray(iq[:n_try * win]), fs, win,
                                        band_maker(fs, ctrl[0], ctrl[1], 10 ** log_p, a.seed + 3))
                return float(np.nanmedian(presence(P, c_idx[0], c_idx[-1], a.edge_db)[0][quiet_try]))
            lo_p = np.log10(noise_slice / unit * 0.05)
            hi_p = np.log10(noise_slice / unit * 50)
            for _ in range(12):
                mid = (lo_p + hi_p) / 2
                lo_p, hi_p = (mid, hi_p) if contrast_at(mid) < target else (lo_p, mid)
            power = 10 ** ((lo_p + hi_p) / 2)
            excess = 10 * np.log10(1 + power * unit / noise_slice)
            add = band_maker(fs, ctrl[0], ctrl[1], power, a.seed + 2)
            P_ctrl = window_spectra_plus(np.asarray(iq), fs, win, add)
            _, on_ctrl = presence(P_ctrl, c_idx[0], c_idx[-1], a.edge_db)
            rate_q, rate_b = float(on_ctrl[~mask_w].mean()), float(on_ctrl[mask_w].mean())
            reliable = rate_q >= 0.9                                 # the control must be found in quiet time
            ctrl_row = {"control_band_mhz": f"{ctrl[0]:+.1f} to {ctrl[1]:+.1f}",
                        "control_excess_db": round(float(excess), 1),
                        "control_edge_db_target": round(target, 1),
                        "control_found_quiet_pct": round(100 * rate_q, 1),
                        "control_found_bursts_pct": round(100 * rate_b, 1),
                        "control_reliable": reliable,
                        "real_band_on_quiet_corrected_pct": (round(100 * min(1.0, on_real[~mask_w].mean() / max(rate_q, 1e-9)), 1)
                                                             if reliable else np.nan),
                        "real_band_on_bursts_corrected_pct": (round(100 * min(1.0, on_real[mask_w].mean() / max(rate_b, 1e-9)), 1)
                                                              if reliable else np.nan)}
            del P_ctrl

        # (b) a Level 1 example the way the dataset builds it: this drone alone through
        # overlap_overlay (gaps zeroed), then fitted noise at this recording's clean level
        empty = np.zeros_like(np.asarray(iq))
        lvl0, _, _ = overlap_overlay(np.asarray(iq), mask, {"fs_hz": fs, "fc_hz": meta.get("fc_hz", 0), "drone": name},
                                     empty, np.zeros(len(iq), bool), {"fs_hz": fs, "fc_hz": meta.get("fc_hz", 0), "drone": "none"}, cfg)
        snr_db = 10 * np.log10(cfg.msg_power / noise_power)
        lvl1 = add_noise(lvl0, snr_db, rng, ref_power=cfg.msg_power, model=model)
        P_l1 = window_spectra(lvl1, fs, win)
        c_l1, on_l1 = presence(P_l1, first, last, a.edge_db)
        use = (np.abs(f) > 0.6) & (np.abs(f) <= 27) & ~inside
        floor_db = lambda P: np.median(10 * np.log10(P[:, use]), axis=1)
        jump = lambda P: float(np.median(floor_db(P)[mask_w]) - np.median(floor_db(P)[~mask_w]))
        jumps = {"own level": jump(P_l1)}
        for snr in a.snr:
            jumps[f"{snr:+g} dB"] = jump(window_spectra(add_noise(lvl0, snr, rng, ref_power=cfg.msg_power, model=model), fs, win))
        del lvl0, empty

        row = {"recording": name, "band_mhz": bst["band_mhz"],
               "real_band_on_quiet_pct": round(100 * float(on_real[~mask_w].mean()), 1),
               "real_band_on_bursts_pct": round(100 * float(on_real[mask_w].mean()), 1),
               "level1_band_on_quiet_pct": round(100 * float(on_l1[~mask_w].mean()), 1),
               "level1_band_on_bursts_pct": round(100 * float(on_l1[mask_w].mean()), 1),
               "real_edge_db_quiet": round(float(np.nanmedian(c_real[~mask_w])), 1),
               "real_edge_db_bursts": round(float(np.nanmedian(c_real[mask_w])), 1),
               "level1_edge_db_quiet": round(float(np.nanmedian(c_l1[~mask_w])), 1),
               "level1_edge_db_bursts": round(float(np.nanmedian(c_l1[mask_w])), 1),
               "burst_time_pct": round(100 * float(mask_w.mean()), 1), **ctrl_row,
               "real_floor_jump_db": round(jump(P_real), 2),
               "clean_noise_db_vs_message": round(10 * np.log10(noise_power / cfg.msg_power), 1),
               **{f"level1_floor_jump_db_{k.replace(' ', '_')}": round(v, 2) for k, v in jumps.items()}}
        before = after = int(round(1.0e-3 * fs / win))
        cr, ns = around_starts(on_real.astype(float), mask_w, before, after) or (None, 0)
        cl, _ = around_starts(on_l1.astype(float), mask_w, before, after) or (None, 0)
        row["burst_starts"] = ns
        if cr is not None:
            row["real_on_before_start_pct"] = round(100 * float(cr[:before].mean()), 1)
            row["real_on_after_start_pct"] = round(100 * float(cr[before:].mean()), 1)
            row["level1_on_before_start_pct"] = round(100 * float(cl[:before].mean()), 1)
            row["level1_on_after_start_pct"] = round(100 * float(cl[before:].mean()), 1)
            curves[name] = (np.arange(-before, after) * win / fs * 1e3, cr, cl)
        rows.append(row)
        # (c) a picture around the first burst with quiet time on both sides
        starts = np.flatnonzero(np.diff(mask_w.astype(np.int8)) == 1) + 1
        s0 = next((s for s in starts if s > 40 and not mask_w[s - 40:s].any()), starts[0] if len(starts) else 0)
        lo_w, hi_w = max(0, s0 - 40), min(nw, s0 + 80)
        pics[name] = (f, 10 * np.log10(P_real[lo_w:hi_w]), 10 * np.log10(P_l1[lo_w:hi_w]), mask_w[lo_w:hi_w],
                      win / fs * 1e3, bst["band_mhz"])
        print(f"  {name}: band {bst['band_mhz']} MHz present - real: quiet {row['real_band_on_quiet_pct']}%, "
              f"bursts {row['real_band_on_bursts_pct']}%; Level 1: quiet {row['level1_band_on_quiet_pct']}%, "
              f"bursts {row['level1_band_on_bursts_pct']}%")
        del iq, mask, P_real, P_l1, lvl1

    if not rows:
        raise SystemExit("no recording checked")
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.out, "burst_band.csv"), index=False)
    for name in pics:
        _plot(name, pics[name], curves.get(name), os.path.join(a.out, f"burst_band_{name}.png"))
    _report(df, a, os.path.join(a.out, "burst_band.md"))
    print(f"\nDone. See '{os.path.basename(os.path.normpath(a.out))}/burst_band.md'.")


def _plot(name, pic, curve, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    f, s_real, s_l1, m, wms, band = pic
    t = np.arange(len(m)) * wms
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.2), gridspec_kw={"width_ratios": [1, 1, 0.9]})
    vmin, vmax = np.percentile(s_real, 5), np.percentile(s_real, 99.5)
    for k, (s, title) in enumerate(((s_real, "real recording"), (s_l1, "Level 1 example (gaps: fitted noise)"))):
        ax[k].imshow(s.T, aspect="auto", origin="lower", extent=[t[0], t[-1] + wms, f[0], f[-1]],
                     vmin=vmin, vmax=vmax, cmap="viridis")
        ax[k].plot(t, np.where(m, f[-1] * 0.97, np.nan), color="w", lw=3)
        lo, hi = [float(v) for v in band.split(" to ")]
        for y in (lo, hi):
            ax[k].axhline(y, color="w", ls=":", lw=0.8)
        ax[k].set_title(f"{name}: {title}", fontsize=10)
        ax[k].set_xlabel("time (ms); white bar = burst (mask on)")
        ax[k].set_ylabel("frequency offset (MHz)")
    if curve is not None:
        tt, cr, cl = curve
        ax[2].plot(tt, 100 * cr, label="real recording")
        ax[2].plot(tt, 100 * cl, label="Level 1 example")
        ax[2].axvline(0, color="0.5", ls="--", lw=0.8)
        ax[2].set_xlabel("time from burst start (ms)")
        ax[2].set_ylabel("windows with the band present (%)")
        ax[2].set_ylim(0, 100)
        ax[2].legend(fontsize=8)
        ax[2].set_title("band around burst starts (all bursts)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def _report(df, a, path):
    g = lambda r, k: "-" if k not in r or pd.isna(r[k]) else f"{r[k]:g}"
    L = ["# Does the band signal appear only with the bursts in Level 1 examples?", "",
         "Band present in a 0.06 ms window = both band edges more than "
         f"{a.edge_db:g} dB above the bins just outside them. Level 1 example = the drone's recording through "
         "overlap_overlay (gaps zeroed, as in the dataset) plus fitted noise (noise.add_noise) at the recording's "
         "clean noise level.", "",
         "| recording | band (MHz) | real: band on, quiet / bursts (%) | Level 1: band on, quiet / bursts (%) | "
         "real: 1 ms before / after burst starts (%) | Level 1: before / after (%) | burst starts |",
         "|---|---|---|---|---|---|---|"]
    jcols = [c for c in df.columns if c.startswith("level1_floor_jump_db_")]
    for _, r in df.iterrows():
        if not r.get("band_mhz"):
            L.append(f"| {r['recording']} | - | {r.get('note', '')} | | | | |")
            continue
        L.append(f"| {r['recording']} | {r['band_mhz']} | {g(r, 'real_band_on_quiet_pct')} / {g(r, 'real_band_on_bursts_pct')} | "
                 f"{g(r, 'level1_band_on_quiet_pct')} / {g(r, 'level1_band_on_bursts_pct')} | "
                 f"{g(r, 'real_on_before_start_pct')} / {g(r, 'real_on_after_start_pct')} | "
                 f"{g(r, 'level1_on_before_start_pct')} / {g(r, 'level1_on_after_start_pct')} | {g(r, 'burst_starts')} |")
    if "control_band_mhz" in df:
        L += ["", "## Control: a synthetic band on all the time", "",
              "A burst on or near a band edge hides the edge contrast, so 'band present' undercounts during bursts. "
              "A synthetic band that is on ALL the time, of the same width and strength as the real one, is added to "
              "the real recording at a free place, with its strength set so that its typical edge contrast in quiet "
              "time matches the real band's; how often it is found is the detection rate, and the real band's share "
              "is divided by it (capped at 100%). When even quiet time finds the control in under 90% of windows (narrow "
              "bands, or bands near the edge of the spectrum), the edge test cannot see such a band and no correction is "
              "given.", "",
              "| recording | control band (MHz) | its strength (dB above the noise) | control found: quiet / bursts (%) | "
              "real band on, corrected: quiet / bursts (%) |", "|---|---|---|---|---|"]
        for _, r in df.iterrows():
            if r.get("band_mhz") and isinstance(r.get("control_band_mhz"), str):
                L.append(f"| {r['recording']} | {r['control_band_mhz']} | {g(r, 'control_excess_db')} | "
                         f"{g(r, 'control_found_quiet_pct')} / {g(r, 'control_found_bursts_pct')} | "
                         + (f"{g(r, 'real_band_on_quiet_corrected_pct')} / {g(r, 'real_band_on_bursts_corrected_pct')} |"
                            if r.get("control_reliable", True) else "control not found reliably in quiet time (under 90%): no correction |"))
    L += ["", "## Noise floor during bursts", "",
          "How much the noise floor (median over the band, the band signal left out) is higher in burst windows "
          "than in quiet windows, in dB. Real recording: should be about 0. Level 1: the recording's own noise "
          "stays inside the bursts and fitted noise is added everywhere, so the floor rises during bursts; the "
          "rise depends on the added noise against the recorded noise (SNR = message over added noise).", "",
          "| recording | clean noise vs message (dB) | real | " + " | ".join("Level 1, " + c.replace("level1_floor_jump_db_", "").replace("_", " ") for c in jcols) + " |",
          "|---|---|---|" + "---|" * len(jcols)]
    for _, r in df.iterrows():
        if r.get("band_mhz"):
            L.append(f"| {r['recording']} | {g(r, 'clean_noise_db_vs_message')} | {g(r, 'real_floor_jump_db')} | "
                     + " | ".join(g(r, c) for c in jcols) + " |")
    L += ["", "How to read it:",
          "- Real recording, band about as often on in bursts as in quiet time: the band runs on through the "
          "bursts (it is not part of them).",
          "- Level 1 example, band on in bursts but near 0% in quiet time, and a jump at the burst start: the "
          "band appears and vanishes with the bursts, which a real receiver does not see. That is the possible "
          "shortcut.",
          "- Floor jump in Level 1 well above 0 at the SNRs the dataset uses: the burst windows carry the "
          "recorded noise on top of the added noise, a second clue that appears exactly with the bursts.",
          "- Pictures burst_band_<recording>.png: real vs Level 1 spectrogram around one burst (dotted lines = "
          "band edges), and the band's presence around all burst starts."]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()

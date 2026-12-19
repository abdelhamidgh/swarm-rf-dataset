#!/usr/bin/env python3
"""Check measure_receiver_flaws on the real recordings (Member 1, Phase A step A0). Read-only
on the data: it reads the catalog and the conditioned .npz files and writes a small report.

  A. known truth on REAL data: a known extra I/Q imbalance (q_gain 1.03, 2.0 deg) is put on
     top of each recording; the flaw measured afterwards must be the measured flaw with the
     extra one stacked on it (exactly: rho' = (K1a rho + K2a) / (conj(K1a) + conj(K2a) rho)).
     Pass rule: q_gain within 0.005 and iq_phase within 0.2 deg of that, for both methods.
  B. all recordings: the flaws from the bursts (the team's keys: the signal path our messages
     imitate) and from the noise, their 95% intervals, whether they agree, the image rejection
     per band of frequency, the band edge, and the Level 1 noise model's q_gain / iq_phase.
  C. two recordings of the same drone (start of V3).
  D. held-out check of the frequency range (the reviewer's test, PR #36): the bursts are split
     at random into two halves (200 times, seed 2026); the mirror measured on one half over a
     range (0.6-2.2, 0.6-3, 0.6-5, 0.6-27 MHz) is compared with the near-centre mirror
     (0.6-2.2 MHz, where our messages sit) of the other half. Error = RMS over the splits of
     |rho_measured - rho_target| (complex: strength and direction), divided by the RMS size of
     the target (100% = no better than assuming no mirror). Pieces as the reviewer: bursts of
     >= 2048 samples, 256-sample Hann pieces, the clip rule, no DC removal, no noise
     correction; and the same with the noise correction of measure_receiver_flaws (0.6-5 MHz).
     Recordings whose near-centre values are not measurable are left out (listed).
     Expected (rule written before running): 0.6-3 and 0.6-5 MHz clearly better than 0.6-27
     MHz; the reviewer found median shares of about 27 / 26 / 26 / 82%.

Usage (from the src folder, like run_all.py):
    python ../scripts/check_flaws.py --catalog corpus_catalog.csv --out flaws_check
    (add --noise-model noise_model_v7 to compare with the Level 1 noise model)
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.io import load_conditioned, read_catalog                  # noqa: E402
from swarmrf.noise_model import recording_model_names                 # noqa: E402
from swarmrf.realism import testsignals as ts                         # noqa: E402
from swarmrf.realism.measure import (FLOOR_WIN_US, NFFT, _clean_windows,  # noqa: E402
                                     _group_sums, _rho_of, burst_pieces, find_band,
                                     imbalance_from_rho, measure_receiver_flaws)

EXTRA = (1.03, 2.0)   # the known extra flaw of part A: q_gain, iq_phase_deg
SPLITS, SPLIT_SEED = 200, 2026          # part D
TARGET_MHZ = (0.6, 2.2)                 # part D: where our messages sit
RANGES_MHZ = ((0.6, 2.2), (0.6, 3.0), (0.6, 5.0), (0.6, 27.0))
MIN_BURST = 2048                        # part D: bursts of at least this many samples


def rho_of(q_gain, iq_phase_deg):
    b = q_gain * np.exp(-1j * np.radians(iq_phase_deg))
    return (1 - b) / (1 + b)


def stacked(rho0, q_gain, iq_phase_deg):
    """The mirror ratio after an extra I/Q imbalance on top of one with mirror ratio rho0."""
    k1 = (1 + q_gain * np.exp(1j * np.radians(iq_phase_deg))) / 2
    k2 = (1 - q_gain * np.exp(-1j * np.radians(iq_phase_deg))) / 2
    return (k1 * rho0 + k2) / (np.conj(k1) + np.conj(k2) * rho0)


def held_out(iq, mask, fs, band_mask, checked_mask):
    """Part D for one recording: per range, the RMS error and the RMS target size, without and
    (0.6-5 MHz) with the noise correction. Returns a dict, or None with too few bursts."""
    st, gr, _ = burst_pieces(iq, mask, MIN_BURST)
    bs = _group_sums(iq, st, gr, fs) if len(st) else None
    if bs is None or len(bs[2]) < 4:
        return None
    w = max(NFFT, int(round(FLOOR_WIN_US * 1e-6 * fs)))
    nst, nrun = _clean_windows(len(iq), mask, fs, band_mask, checked_mask, w)
    ns = _group_sums(iq, np.asarray(nst, int), np.asarray(nrun, int), fs) if len(nst) >= 100 else None
    noise = (ns[0].sum(0), ns[1].sum(0), ns[2].sum()) if ns is not None else None
    f = bs[3]
    sel = lambda lo, hi: (f >= lo - 1e-9) & (f <= hi)                 # noqa: E731
    target_sel = sel(*TARGET_MHZ)
    sels = [sel(*r) for r in RANGES_MHZ]
    G = len(bs[2])
    rng = np.random.default_rng(SPLIT_SEED)
    W = np.zeros((SPLITS, G))
    for i in range(SPLITS):
        W[i, rng.permutation(G)[:G // 2]] = 1
    halves = []
    for Wh in (W, 1 - W):
        halves.append((Wh @ bs[0], Wh @ bs[1], Wh @ bs[2]))
    (na, da, ca), (nb, db, cb) = halves
    out = {}
    for corr in (False, True):
        nz = noise if corr else None
        if corr and nz is None:
            continue
        target = _rho_of(nb, db, cb, nz, [target_sel])[0][0]
        meas = _rho_of(na, da, ca, nz, sels if not corr else [sels[2]])[0]
        for r, m in zip(RANGES_MHZ if not corr else [RANGES_MHZ[2]], meas):
            key = f"{r[0]}-{r[1]:g} MHz" + (" corrected" if corr else "")
            ok = np.isfinite(m) & np.isfinite(target)
            out[key] = (float(np.sqrt(np.mean(np.abs(m[ok] - target[ok]) ** 2))),
                        float(np.sqrt(np.mean(np.abs(target[ok]) ** 2))))
    return out


def md_table(df):
    """A markdown table (no extra package needed)."""
    def cell(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return ""
        return f"{v:.4g}" if isinstance(v, float) else str(v)
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        out.append("| " + " | ".join(cell(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="corpus_catalog.csv")
    ap.add_argument("--out", default="flaws_check")
    ap.add_argument("--noise-model", default="", help="folder of a Level 1 noise fit (e.g. noise_model_v7)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    catalog = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(catalog)

    rows, known, freq_rows, held = [], [], [], []
    for name, (_, r) in zip(names, catalog.iterrows()):
        iq, mask, meta = load_conditioned(r["conditioned_npz_path"])
        fs = float(meta["fs_hz"])
        fb = find_band(iq, mask, fs)
        args = (fb["band_on_mask"], fb["band_checked_mask"])
        f = measure_receiver_flaws(iq, mask, fs, *args)
        f2 = measure_receiver_flaws(ts.apply_iq_imbalance(iq, *EXTRA), mask, fs, *args)
        ho = held_out(iq, mask, fs, *args)
        del iq, mask, fb
        if ho is not None:
            hrow = {"recording": name, "measurable": f["flaws_near_centre_measurable"],
                    "bootstrap_error_est": f["near_centre_error_est"]}
            for k, (err, size) in ho.items():
                hrow[k] = round(err / size, 4) if size > 0 else None
                hrow[k + " err"], hrow[k + " size"] = err, size
            held.append(hrow)
        row = {"recording": name, "source": f["flaws_source"],
               "measurable": f["flaws_near_centre_measurable"],
               "not_measurable_reason": f["flaws_not_measurable_reason"],
               "q_gain": f["q_gain"], "q_gain_ci": f["q_gain_ci"],
               "iq_phase_deg": f["iq_phase_deg"], "iq_phase_deg_ci": f["iq_phase_deg_ci"],
               "image_rejection_db": f["image_rejection_db"],
               "q_gain_wide": f["q_gain_wide"], "iq_phase_deg_wide": f["iq_phase_deg_wide"],
               "image_rejection_db_wide": f["image_rejection_db_wide"],
               "error_est": f["near_centre_error_est"],
               "noise_share": f["near_centre_noise_share"],
               "noise_correction": f["noise_correction_share"],
               "q_gain_noise": f["q_gain_noise"], "q_gain_noise_ci": f["q_gain_noise_ci"],
               "iq_phase_deg_noise": f["iq_phase_deg_noise"],
               "iq_phase_deg_noise_ci": f["iq_phase_deg_noise_ci"],
               "image_rejection_db_noise": f["image_rejection_db_noise"],
               "methods_agree": f["methods_agree"], "filter_edge_db": f["filter_edge_db"],
               "burst_ms_used": f["burst_ms_used"], "noise_ms_used": f["noise_ms_used"],
               "clipped_share": f["clipped_share"]}
        if a.noise_model:
            path = os.path.join(a.noise_model, f"{name}.json")
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    m = json.load(fh)
                row["noise_model_q_gain"] = round(m["q_gain"], 5)
                row["noise_model_iq_phase_deg"] = round(float(np.degrees(m["iq_phase"])), 3)
        rows.append(row)
        for tag, label in (("", "bursts"), ("_wide", "bursts, wide"), ("_noise", "noise")):
            if f["q_gain" + tag] != f["q_gain" + tag]:
                continue
            pg, pp, _ = imbalance_from_rho(stacked(rho_of(f["q_gain" + tag], f["iq_phase_deg" + tag]), *EXTRA))
            dg, dp = f2["q_gain" + tag] - pg, f2["iq_phase_deg" + tag] - pp
            known.append({"recording": name, "method": label, "predicted_q_gain": round(pg, 5),
                          "measured_q_gain": f2["q_gain" + tag], "predicted_iq_phase_deg": round(pp, 3),
                          "measured_iq_phase_deg": f2["iq_phase_deg" + tag],
                          "result": "PASS" if abs(dg) <= 0.005 and abs(dp) <= 0.2 else "FAIL"})
        for b in f["image_rejection_by_freq"]:
            freq_rows.append({"recording": name, **b})
        print(f"{name}: near centre q_gain {f['q_gain']} phase {f['iq_phase_deg']} deg, image {f['image_rejection_db']} dB"
              f" ({'measured' if f['flaws_near_centre_measurable'] else 'NOT measurable: ' + str(f['flaws_not_measurable_reason'])}) | "
              f"wide {f['q_gain_wide']} / {f['iq_phase_deg_wide']} deg / {f['image_rejection_db_wide']} dB | "
              f"noise {f['q_gain_noise']} / {f['iq_phase_deg_noise']} deg / {f['image_rejection_db_noise']} dB | "
              f"agree {f['methods_agree']} | edge {f['filter_edge_db']} dB | known extra: "
              + ", ".join(k["result"] for k in known if k["recording"] == name))

    table, known, freq = pd.DataFrame(rows), pd.DataFrame(known), pd.DataFrame(freq_rows)
    table.to_csv(os.path.join(a.out, "flaws_check.csv"), index=False)
    known.to_csv(os.path.join(a.out, "flaws_check_known_truth.csv"), index=False)
    freq.to_csv(os.path.join(a.out, "flaws_by_freq.csv"), index=False)
    pairs = []
    table["drone"] = table["recording"].str[:3]
    for drone, g in table.groupby("drone"):
        if len(g) != 2:
            continue
        r1, r2 = g.iloc[0], g.iloc[1]
        pairs.append({"drone": drone, "recordings": f"{r1['recording']} vs {r2['recording']}",
                      "q_gain_diff": round(r2["q_gain"] - r1["q_gain"], 5),
                      "iq_phase_diff_deg": round(r2["iq_phase_deg"] - r1["iq_phase_deg"], 3),
                      "image_rejection_diff_db": round(r2["image_rejection_db"] - r1["image_rejection_db"], 2),
                      "filter_edge_diff_db": round(r2["filter_edge_db"] - r1["filter_edge_db"], 2)})
    pairs = pd.DataFrame(pairs)

    held = pd.DataFrame(held)
    summary, left_out = [], []
    if len(held):
        left_out = list(held.loc[~held["measurable"].astype(bool), "recording"])
        use = held[held["measurable"].astype(bool)]
        cols = [c for c in held.columns if c.endswith("MHz") or c.endswith("corrected")]
        for c in cols:
            summary.append({"measured on": c,
                            "median of each recording's share": round(float(use[c].median()), 3),
                            "median error / median mirror size":
                                round(float(use[c + " err"].median() / use[c + " size"].median()), 3)})
        held.to_csv(os.path.join(a.out, "flaws_held_out.csv"), index=False)
    summary = pd.DataFrame(summary)

    show = table.drop(columns="drone").copy()
    for c in [c for c in show.columns if c.endswith("_ci")]:
        show[c] = show[c].apply(lambda v: f"{v[0]:.4g} to {v[1]:.4g}" if isinstance(v, list) else "")
    lines = ["# measure_receiver_flaws check (Phase A, step A0)", "",
             "I/Q imbalance convention: I stays, Q becomes q_gain * (Q cos(phi) + I sin(phi)), "
             "phi = iq_phase_deg; image_rejection_db = how much weaker the mirror image is. Measured "
             "from the mirror correlation (sum Y(f) Y(-f) / sum (|Y(f)|^2 + |Y(-f)|^2)) on the real "
             "bursts (the team's keys) and, separately, on the clean noise. methods_agree: the two "
             "95% intervals of q_gain and of iq_phase overlap; they do not when part of the noise "
             "enters after the I/Q split. filter_edge_db: the noise's drop at 20-25 MHz vs 1-14 MHz.", "",
             f"## A. Known truth on real data: an extra flaw (q_gain {EXTRA[0]}, {EXTRA[1]} deg) on top", "",
             "Pass rule (fixed before running): q_gain within 0.005 and iq_phase within 0.2 deg of "
             "the measured flaw with the extra one stacked on it (exact).", "", md_table(known), "",
             "## B. All recordings", "", md_table(show), "",
             "Image rejection per band of frequency (dB; each band about a ninth of the data, with "
             "its own 95% interval): flaws_by_freq.csv.", "",
             "## C. Same drone, two recordings (start of V3)", "",
             md_table(pairs) if len(pairs) else "(no pairs)", "",
             "## D. Held-out check of the frequency range (the reviewer's test)", "",
             f"{SPLITS} random half-splits of the bursts (seed {SPLIT_SEED}); target: the near-centre "
             f"mirror ({TARGET_MHZ[0]}-{TARGET_MHZ[1]} MHz) of the held-out half. Share = RMS error / RMS "
             "target size (100% = no better than assuming no mirror). Reference (reviewer): about "
             "27 / 26 / 26 / 82% (median shares). bootstrap_error_est: measure_receiver_flaws' own "
             "expected error on the whole recording (the held-out errors are on half the data and "
             "include the target's own noise, so expect them larger).", "",
             md_table(summary) if len(summary) else "(no recordings)", "",
             "Left out (near centre not measurable): " + (", ".join(left_out) if left_out else "none"), "",
             md_table(held[[c for c in held.columns if not c.endswith(" err") and not c.endswith(" size")]])
             if len(held) else "", ""]
    with open(os.path.join(a.out, "flaws_check.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\nReport written: {os.path.join(a.out, 'flaws_check.md')}")


if __name__ == "__main__":
    main()

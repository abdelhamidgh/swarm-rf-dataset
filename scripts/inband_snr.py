#!/usr/bin/env python3
"""In-band SNR per recording (Member 1; team decision P1, Phase A).

The pipeline's SNR (`snr_mode: floor`, `msg_snr_db`) is over the receiver noise of the whole
60 MHz: message power = floor_power x 10^(msg_snr_db / 10). Our messages only fill
+-(fs / sps) x (1 + rrc_beta) / 2 around the centre (+-2.025 MHz with the defaults), so the noise
a receiver of the message sees is the part of the floor inside that band. This script works it
out per recording from its measurement file (configs/realism/measured, A0), with no recording:

  noise share in the band  from filter_shape_db / filter_shape_mhz (the noise spectrum's own
                           shape in 64 steps, measured by measure_floor; the DC offset is not in
                           it, its step is filled in from the neighbours)
  extra dB (noise only)    10 log10(floor_power / (floor_power_no_dc x share)): the in-band SNR
                           over the receiver noise is msg_snr_db + this (the P1 meaning)
  extra dB (noise + DC)    10 log10(floor_power / (floor_power_no_dc x share + DC power)): the DC
                           offset is a constant tone at the centre, inside every message's band
                           (like the SINR of A2, reported next to it); DC power = floor_power -
                           floor_power_no_dc

For flat noise the extra dB is 10 log10(60 / 4.05) = +11.71. The message's own power is all
inside its band (the RRC pulse's bandwidth) and is set after the receiver flaws (A5's order),
so it is exactly the configured value. A frequency shift moves the band by at most
freq_shift_ppm x fc (20 ppm: +-48.8 kHz); the change this makes is reported.

  python ../scripts/inband_snr.py            (from src) writes docs/validation/inband_snr.md
No pass rule: a reported number, validated by rerunning this script (Phase B plan, section 4).
"""
import argparse
import glob
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism.overlap import message_half_width_mhz             # noqa: E402

SHIFT_PPM = 20.0      # a typical transmitter offset (Phase A, A3): the band moves by this much


def noise_share_in_band(shape_db, shape_mhz, lo_mhz, hi_mhz):
    """Share of the noise power between lo_mhz and hi_mhz. shape_db: the noise spectrum in equal
    steps centred at shape_mhz (any reference level); each step counts as flat across its width."""
    p = 10 ** (np.asarray(shape_db, float) / 10)
    c = np.asarray(shape_mhz, float)
    if len(p) != len(c) or len(c) < 2:
        raise ValueError("shape_db and shape_mhz must have the same length (>= 2)")
    d = np.diff(c)
    step = float(np.median(d))
    if np.max(np.abs(d - step)) > 1e-3 * step + 1e-3:
        raise ValueError("shape_mhz must be equally spaced")
    lo_e, hi_e = c - step / 2, c + step / 2
    if lo_mhz < lo_e[0] - 1e-9 or hi_mhz > hi_e[-1] + 1e-9 or hi_mhz <= lo_mhz:
        raise ValueError("the band must lie inside the measured span")
    ov = np.clip(np.minimum(hi_e, hi_mhz) - np.maximum(lo_e, lo_mhz), 0.0, None)
    return float(np.sum(p * ov) / np.sum(p * step))


def inband(meas, half_mhz, centre_mhz=0.0):
    """The in-band numbers of one measurement file, for a message band centre +- half_mhz."""
    fp, fnd = float(meas["floor_power"]), float(meas["floor_power_no_dc"])
    dc = max(fp - fnd, 0.0)
    share = noise_share_in_band(meas["filter_shape_db"], meas["filter_shape_mhz"],
                                centre_mhz - half_mhz, centre_mhz + half_mhz)
    return {"share": share,
            "extra_db_noise": float(10 * np.log10(fp / (fnd * share))),
            "extra_db_with_dc": float(10 * np.log10(fp / (fnd * share + dc))),
            "dc_share_of_floor": dc / fp}


def flat_extra_db(meas, half_mhz):
    """The extra dB if the noise were flat over the measured span (no DC)."""
    c = np.asarray(meas["filter_shape_mhz"], float)
    span = float(np.median(np.diff(c))) * len(c)
    return float(10 * np.log10(span / (2 * half_mhz)))


def run(folder, cfg=None, snr_db=None):
    cfg = cfg or Config()
    snr_db = float(cfg.msg_snr_db if snr_db is None else snr_db)
    rows, skipped = [], []
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        if "floor_power" not in m:
            continue
        name = m.get("recording", os.path.splitext(os.path.basename(path))[0])
        if not m.get("filter_shape_db") or not m.get("floor_power_no_dc"):
            skipped.append(name)
            continue
        fs = float(m["fs_hz"])
        half = message_half_width_mhz(cfg, fs)
        r = inband(m, half)
        shift = SHIFT_PPM * 1e-6 * cfg.fc_hz / 1e6
        moved = [inband(m, half, s)["extra_db_noise"] for s in (-shift, shift)]
        r.update({"recording": name, "half_mhz": half, "flat_extra_db": flat_extra_db(m, half),
                  "snr_db": snr_db, "inband_snr_noise": snr_db + r["extra_db_noise"],
                  "inband_snr_with_dc": snr_db + r["extra_db_with_dc"],
                  "shift_change_db": max(abs(v - r["extra_db_noise"]) for v in moved),
                  "code_version": m.get("code_version")})
        rows.append(r)
    return rows, skipped


def report(rows, skipped, snr_db):
    half = rows[0]["half_mhz"] if rows else float("nan")
    flat = rows[0]["flat_extra_db"] if rows else float("nan")
    lines = [
        "# In-band SNR per recording (Member 1)", "",
        "Team decision P1 (19 Dec): the pipeline's SNR is over the receiver noise of the full 60 MHz. This table "
        f"gives the SNR inside the message's own band (centre +-{half:.3f} MHz), from each recording's measurement "
        "file (A0). Made by `scripts/inband_snr.py`; rerun it to reproduce. No pass rule (a reported number).", "",
        f"- **Extra dB (noise only):** in-band SNR over the receiver noise = msg_snr_db + this. Flat noise would give "
        f"+{flat:.2f} dB; the receiver's filter makes the noise uneven, so each recording differs.",
        "- **Extra dB (noise + DC):** the DC offset is a constant tone at the centre, inside every message's band; "
        "counted like interference (as A2's SINR).",
        f"- **Shift:** the largest change of the noise-only value when the band moves by {SHIFT_PPM:g} ppm of the "
        "centre frequency (a typical transmitter offset).", "",
        f"| Recording | Noise share in band | Extra dB (noise only) | Extra dB (noise + DC) | DC share of the floor | "
        f"In-band SNR at {snr_db:g} dB (noise only / with DC) | Shift change (dB) |",
        "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['recording']} | {r['share']:.4f} | {r['extra_db_noise']:+.2f} | {r['extra_db_with_dc']:+.2f} | "
                     f"{r['dc_share_of_floor']:.1%} | {r['inband_snr_noise']:.2f} / {r['inband_snr_with_dc']:.2f} | "
                     f"{r['shift_change_db']:.3f} |")
    if rows:
        e = [r["extra_db_noise"] for r in rows]
        w = [r["extra_db_with_dc"] for r in rows]
        lines += ["", f"Range over {len(rows)} recordings: noise only {min(e):+.2f} to {max(e):+.2f} dB; "
                  f"with the DC tone {min(w):+.2f} to {max(w):+.2f} dB."]
    if skipped:
        lines += ["", f"Left out (no noise shape in the file): {', '.join(skipped)}."]
    versions = sorted({str(r["code_version"]) for r in rows})
    lines += ["", f"Measurement files: code version {', '.join(versions)}. The message's power is all inside its "
              "band and is set after the receiver flaws (A5's order), so it is exactly the configured value. Each "
              "noise-shape step (about 0.94 MHz) counts as flat across its width.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--measured", default=os.path.join("..", "configs", "realism", "measured"))
    ap.add_argument("--snr-db", type=float, default=None, help="msg_snr_db (default: the config's)")
    ap.add_argument("--out", default=os.path.join("..", "docs", "validation", "inband_snr.md"))
    a = ap.parse_args(argv)
    cfg = Config()
    snr = float(cfg.msg_snr_db if a.snr_db is None else a.snr_db)
    rows, skipped = run(a.measured, cfg, snr)
    if not rows:
        raise SystemExit("no measurement file with a noise shape found")
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(report(rows, skipped, snr))
    for r in rows:
        print(f"{r['recording']}: +{r['extra_db_noise']:.2f} dB (noise only), +{r['extra_db_with_dc']:.2f} dB (with DC)")
    print(f"Written: {os.path.basename(a.out)} ({len(rows)} recordings)")
    return rows


if __name__ == "__main__":
    main()

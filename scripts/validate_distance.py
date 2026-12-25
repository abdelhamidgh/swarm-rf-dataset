"""B1 distance: end-to-end check V1d (+ its "off must fail" control) of docs/validation/B1_distance.md.

    python scripts/validate_distance.py --catalog CATALOG.csv --measurements FOLDER \
        [--model free_space] [--draws 40] [--snr 20] [--seed 11] [--out FILE.json] [--practice]

For every recording on its own, and for `--draws` independent drone layouts (one ScenarioChannel
each, so every layout puts the two drones at new distances), messages are put into the real
quiet gaps with the distance layer on. Each message's SNR is then measured blind from the data
with A2's measurement (scripts/validate_loudness.blind_snr, held-out half, band-off gaps) and
compared with what B1 says it must be:
    expected SNR = msg_snr_db - (PL(d, h) - PL(ref))     d, h from the channel's drone position
V1d passes if median |error| <= 0.5 dB and >= 95% of messages are within +-1.0 dB.
Control (must FAIL): the same messages built with distance_model off, compared with the same
expected SNRs.
Also reported: the path-loss exponent fitted to the MEASURED SNR vs log10(d) (must equal the
model's exponent; it is the number compared with AERPAW in V2/V3).
Exit code 0 only when V1d passes and the control fails.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from swarmrf.config import Config  # noqa: E402
from swarmrf.io import load_conditioned, read_catalog  # noqa: E402
from swarmrf.noise_model import recording_model_names  # noqa: E402
from swarmrf.overlay import find_joint_gaps  # noqa: E402
from swarmrf.realism import MessageChain  # noqa: E402
from swarmrf.realism.params import load_measurements  # noqa: E402
from swarmrf.scenario import ScenarioChannel, pathloss  # noqa: E402
from swarmrf.scenario.geometry import distance, receiver_position  # noqa: E402
from swarmrf.synthesis import synthesize_and_insert  # noqa: E402
from validate_loudness import band_masks, blind_snr, held_out_floor  # noqa: E402

MEDIAN_TOL_DB = 0.5
TOL_DB = 1.0
MIN_SHARE = 0.95


def run_layout(iq, mask, fs, floor, floor_hiss, band, cfg_on, cfg_build, seed, draw, with_src=False):
    """One drone layout: insert with cfg_build, return (measured SNR, expected SNR under cfg_on, d)
    (and the sender and the logged B2 shadowing of each message when with_src)."""
    gaps = find_joint_gaps(mask, mask, fs, cfg_build.min_gap_ms)
    # the SAME layout for the real run and the control: positions come from cfg_on's channel
    layout = ScenarioChannel(cfg_on, fs, rng=np.random.default_rng([seed, draw, 4]))
    channel = ScenarioChannel(cfg_build, fs, rng=np.random.default_rng([seed, draw, 4]))
    chain = MessageChain(cfg_build, fs, rng=np.random.default_rng([seed, draw, 2]),
                         floor_power=floor, channel=channel)
    after, log = synthesize_and_insert(iq.astype(np.complex64), gaps, cfg_build,
                                       np.random.default_rng([seed, draw]), fs, chain=chain)
    half = len(iq) // 2
    sent = [r for r in log if r["inserted"] and r["pkt_start"] >= half]
    sent = [r for r in sent if not band[gaps[r["gap_id"]]["start_sample"]:gaps[r["gap_id"]]["end_sample"]].any()]
    gap_of = {i: (g["start_sample"], g["end_sample"]) for i, g in enumerate(gaps)}
    snr, _ = blind_snr(after, sent, gap_of, fs, floor_hiss)
    rx = receiver_position(cfg_on)
    exp, dist = [], []
    for r in sent:
        pos = layout.position(r["src_id"])
        d = distance(pos, rx)
        exp.append(cfg_on.msg_snr_db + pathloss.snr_offset_db(d, cfg_on, h_tx_m=float(pos[2])))
        dist.append(d)
    ok = np.isfinite(snr)
    if with_src:
        return (snr[ok], np.array(exp)[ok], np.array(dist)[ok], np.array([r["src_id"] for r in sent])[ok],
                np.array([float(r.get("shadow_db", 0.0)) for r in sent])[ok])
    return snr[ok], np.array(exp)[ok], np.array(dist)[ok]


def rule(meas, exp):
    err = meas - exp
    share = float(np.mean(np.abs(err) <= TOL_DB)) if len(err) else 0.0
    med = float(np.median(np.abs(err))) if len(err) else None
    return {"n": int(len(err)), "median_abs_error_db": med, "share_within_1db": share,
            "p05_error_db": float(np.percentile(err, 5)) if len(err) else None,
            "p95_error_db": float(np.percentile(err, 95)) if len(err) else None,
            "pass": bool(len(err) > 0 and med <= MEDIAN_TOL_DB and share >= MIN_SHARE)}


def fitted_exponent(meas, dist):
    """n from SNR = a - 10 n log10(d), least squares."""
    if len(dist) < 3 or np.ptp(dist) == 0:
        return None
    return float(-np.polyfit(10 * np.log10(dist), meas, 1)[0])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--measurements", required=True)
    ap.add_argument("--model", default="free_space", choices=[m for m in pathloss.PATHLOSS_MODELS if m != "off"])
    ap.add_argument("--draws", type=int, default=40)
    ap.add_argument("--snr", type=float, default=20.0)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "B1_distance_evidence.json"))
    ap.add_argument("--practice", action="store_true", help="label the run as a practice run")
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(cat)
    res = {"v1d": {}, "control_off": {}, "fitted_exponent": {}}
    all_on, all_off, all_exp, all_d = [], [], [], []
    for k, row in cat.iterrows():
        iq, mask, meta = load_conditioned(row["conditioned_npz_path"])
        mask = np.asarray(mask, bool)
        fs = int(meta.get("fs_hz", row["fs_hz"]))
        m = load_measurements(a.measurements, names[k])
        if m.get("dummy") and not a.practice:
            sys.exit("dummy measurement files: this can only be a --practice run")
        band, checked = band_masks(iq, mask, fs)
        floor_hiss = held_out_floor(iq, mask, fs, band, checked, "second")
        base = dict(fs_hz=fs, snr_mode="floor", msg_snr_db=a.snr, insert_prob=1.0, receiver_flaws_dir="x")
        cfg_on = Config(**base, distance_model=a.model)
        cfg_off = Config(**base)
        on, off, ex, ds = [], [], [], []
        for draw in range(a.draws):
            s_on, e_on, d_on = run_layout(iq, mask, fs, float(m["floor_first_half"]), floor_hiss, band,
                                          cfg_on, cfg_on, a.seed, draw)
            s_off, e_off, _ = run_layout(iq, mask, fs, float(m["floor_first_half"]), floor_hiss, band,
                                         cfg_on, cfg_off, a.seed, draw)
            n = min(len(s_on), len(s_off))
            on.append(s_on[:n]); off.append(s_off[:n]); ex.append(e_on[:n]); ds.append(d_on[:n])
        on, off, ex, ds = map(np.concatenate, (on, off, ex, ds))
        res["v1d"][names[k]] = {**rule(on, ex), "distance_m_range": [float(ds.min()), float(ds.max())]}
        res["control_off"][names[k]] = rule(off, ex)
        res["fitted_exponent"][names[k]] = fitted_exponent(on, ds)
        all_on.append(on); all_off.append(off); all_exp.append(ex); all_d.append(ds)
    on, off, ex, ds = map(np.concatenate, (all_on, all_off, all_exp, all_d))
    res["fitted_exponent"]["all"] = fitted_exponent(on, ds)
    res["fitted_exponent"]["control_off_all"] = fitted_exponent(off, ds)
    model_n = fitted_exponent(np.array([a.snr + pathloss.snr_offset_db(d, Config(distance_model=a.model))
                                        for d in np.geomspace(ds.min(), ds.max(), 200)]),
                              np.geomspace(ds.min(), ds.max(), 200))
    res["fitted_exponent"]["model_formula"] = model_n
    verdict = {"V1d": all(v["pass"] for v in res["v1d"].values()),
               "control_off_fails": all(not v["pass"] for v in res["control_off"].values())}
    commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--", "src", "scripts"],
                                capture_output=True, text=True).stdout.strip())
    out = {"step": "B1 distance", "practice": a.practice, "model": a.model, "draws": a.draws,
           "msg_snr_db": a.snr, "seed": a.seed, "commit": commit, "code_dirty": dirty,
           "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "recordings": list(names), "results": res, "verdict": verdict}
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps({"verdict": verdict, "fitted_exponent": res["fitted_exponent"],
                      "v1d": res["v1d"], "control_off": {k: v["pass"] for k, v in res["control_off"].items()}},
                     indent=1))
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

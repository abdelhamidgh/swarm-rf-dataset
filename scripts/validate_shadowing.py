"""B2 shadowing: end-to-end check V1e (+ its "off must fail" control) of docs/validation/B2_shadowing.md.

    python scripts/validate_shadowing.py --catalog CATALOG.csv --measurements FOLDER \
        [--sigma 4] [--draws 100] [--snr 20] [--seed 21] [--out FILE.json] [--practice]

For every recording and `--draws` drone layouts (new layouts for every recording), messages are inserted with B1 free_space + B2
(fixed sigma). Each message's SNR is measured blind (A2 measurement, as in validate_distance.py)
and B1's expected SNR is subtracted; what is left is the shadowing (+ measurement error). One
value per link (median over its messages, tau = 0 means one shadowing value per link per pair).
V1e passes if the std of the per-link values is within +-15% of sigma and its 95% bootstrap interval
contains sigma, and (revised rule V1e', section 3b) measured - expected - the drawn value of the link
(from the insertion log) has median |.| <= 0.5 dB, >= 95% of links within +-1 dB, and the mean of the
measured values is within +-0.3 dB of the mean of the drawn values. Control: shadow_sigma_db 0 (std < 1 dB,
must FAIL V1e). Exit code 0 only when V1e passes and the control fails.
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
from swarmrf.realism.params import load_measurements  # noqa: E402
from validate_distance import run_layout  # noqa: E402
from validate_loudness import band_masks, held_out_floor  # noqa: E402

STD_TOL = 0.15
OFF_MAX_STD_DB = 1.0


def per_link(meas, exp, src, shadow):
    """Per (layout, sender): (median of measured - B1 expected, the drawn shadowing of the link)."""
    res = meas - exp
    return [(float(np.median(res[src == s])), float(np.median(shadow[src == s]))) for s in np.unique(src)]


def rule_vs_drawn(pairs):
    """V1e' (revised rule, section 3b): measured - expected - drawn, per link."""
    v = np.array([m - d for m, d in pairs])
    med, share = float(np.median(np.abs(v))), float(np.mean(np.abs(v) <= 1.0))
    mean_diff = float(np.mean([m for m, _ in pairs]) - np.mean([d for _, d in pairs]))
    return {"n_links": int(len(v)), "median_abs_db": med, "share_within_1db": share,
            "mean_measured_minus_mean_drawn_db": mean_diff,
            "pass": bool(med <= 0.5 and share >= 0.95 and abs(mean_diff) <= 0.3)}


def boot_std_ci(v, n_boot=4000, seed=0):
    rng = np.random.default_rng(seed)
    v = np.asarray(v)
    stds = [np.std(rng.choice(v, len(v)), ddof=1) for _ in range(n_boot)]
    return [float(np.percentile(stds, 2.5)), float(np.percentile(stds, 97.5))]


def rule(vals, sigma):
    v = np.asarray(vals)
    std, ci = float(np.std(v, ddof=1)), boot_std_ci(v)
    ok = abs(std / sigma - 1) <= STD_TOL and ci[0] <= sigma <= ci[1]    # mean: see rule_vs_drawn
    return {"n_links": int(len(v)), "std_db": std, "std_ci95": ci, "mean_db": float(v.mean()), "pass": bool(ok)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--measurements", required=True)
    ap.add_argument("--sigma", type=float, default=4.0)
    ap.add_argument("--draws", type=int, default=100)
    ap.add_argument("--snr", type=float, default=20.0)
    ap.add_argument("--seed", type=int, default=21)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "B2_shadowing_evidence.json"))
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args(argv)

    cat = read_catalog(a.catalog).reset_index(drop=True)
    names = recording_model_names(cat)
    on_all, off_all, per_rec = [], [], {}
    for k, row in cat.iterrows():
        iq, mask, meta = load_conditioned(row["conditioned_npz_path"])
        mask = np.asarray(mask, bool)
        fs = int(meta.get("fs_hz", row["fs_hz"]))
        m = load_measurements(a.measurements, names[k])
        if m.get("dummy") and not a.practice:
            sys.exit("dummy measurement files: this can only be a --practice run")
        band, checked = band_masks(iq, mask, fs)
        hiss = held_out_floor(iq, mask, fs, band, checked, "second")
        base = dict(fs_hz=fs, snr_mode="floor", msg_snr_db=a.snr, insert_prob=1.0, receiver_flaws_dir="x",
                    distance_model="free_space")
        cfg_b1 = Config(**base)
        cfg_b2 = Config(**base, shadow_sigma_db=a.sigma)
        on, off = [], []
        for draw in range(a.draws):
            for cfg_build, acc in ((cfg_b2, on), (cfg_b1, off)):
                meas, exp, _, src, shadow = run_layout(iq, mask, fs, float(m["floor_first_half"]), hiss, band,
                                                       cfg_b1, cfg_build, a.seed * 100 + k, draw, with_src=True)
                acc.extend(per_link(meas, exp, src, shadow))
        per_rec[names[k]] = {"on": rule([x for x, _ in on], a.sigma), "vs_drawn": rule_vs_drawn(on),
                             "off_std_db": float(np.std([x for x, _ in off], ddof=1))}
        on_all += on
        off_all += off
    res = {"per_recording": per_rec, "v1e_std": rule([x for x, _ in on_all], a.sigma),
           "v1e_vs_drawn": rule_vs_drawn(on_all), "control_off": rule([x for x, _ in off_all], a.sigma)}
    res["control_off"]["below_1db"] = res["control_off"]["std_db"] < OFF_MAX_STD_DB
    verdict = {"V1e_std": res["v1e_std"]["pass"], "V1e_vs_drawn": res["v1e_vs_drawn"]["pass"],
               "control_off_fails": (not res["control_off"]["pass"]) and res["control_off"]["below_1db"]}
    commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--", "src", "scripts"],
                                capture_output=True, text=True).stdout.strip())
    out = {"step": "B2 shadowing", "practice": a.practice, "sigma_db": a.sigma, "draws": a.draws,
           "msg_snr_db": a.snr, "seed": a.seed, "commit": commit, "code_dirty": dirty,
           "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "recordings": list(names), "results": res, "verdict": verdict}
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps({"verdict": verdict, "v1e_std": res["v1e_std"], "v1e_vs_drawn": res["v1e_vs_drawn"],
                      "control_off": res["control_off"]}, indent=1))
    return 0 if all(verdict.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

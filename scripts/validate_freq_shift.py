"""A3 frequency shift: run the checks of docs/validation/A3_freq_shift.md (V1a, V1b, V1c, V4).

    python scripts/validate_freq_shift.py --recordings FOLDER --work FOLDER

--recordings  folder searched (with subfolders) for the DroneDetect .dat files listed in RECORDINGS
--work        scratch folder for the conditioned recordings (about 1 GB each; safe to delete)

The pass rules live in the gate report and were committed before this script was written. The
numbers go to docs/validation/A3_freq_shift_evidence.json. Exit code 0 only when every check passes.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time

import numpy as np
from scipy.stats import kstest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from swarmrf import assembly  # noqa: E402
from swarmrf.conditioning import condition_file  # noqa: E402
from swarmrf.config import Config  # noqa: E402
from swarmrf.io import save_conditioned, write_catalog  # noqa: E402
from swarmrf.protocol.messages import MsgType, make_random_message  # noqa: E402
from swarmrf.realism import chain as chain_module  # noqa: E402
from swarmrf.realism.transmit import apply_freq_shift  # noqa: E402
from swarmrf.synthesis import _qpsk_shape  # noqa: E402

PPM = 20.0
MAX_HZ = PPM * 1e-6 * Config().fc_hz          # 48,750 Hz
FS = float(Config().fs_hz)
RECORDINGS = {"AIR_0001_00": "DJI_Air_2S", "INS_0001_00": "DJI_Inspire_2",
              "MA1_0001_00": "DJI_Mavic_Pro", "MAV_0001_00": "DJI_Mavic_2",
              "PHA_0001_00": "DJI_Phantom_4", "MA1_0010_00": "DJI_Mavic_Pro",
              "MA1_0010_01": "DJI_Mavic_Pro", "MAV_0010_00": "DJI_Mavic_2",
              "MAV_0010_01": "DJI_Mavic_2"}
BUILDS = [(7, "simulated"), (8, "per_gap")]   # (seed, traffic_mode)
MIN_DRAWS = 20


def message(msg_type, seed):
    cfg = Config()
    bits = make_random_message(msg_type, random.Random(seed), 1, 2, 0).build_on_air_bits()
    return _qpsk_shape(np.array([int(b) for b in bits]), cfg.sps, cfg.rrc_beta).astype(np.complex64)


def blind_shift(y, fs=FS, max_hz=60e3):
    """The shift of a QPSK message, measured without knowing its bits or the true shift."""
    y = np.asarray(y, dtype=np.complex128)
    nfft = 16 * 2 ** int(np.ceil(np.log2(len(y))))
    spec = np.abs(np.fft.fft(y ** 4, nfft))
    freq = np.fft.fftfreq(nfft, 1 / fs)
    allowed = np.flatnonzero(np.abs(freq) <= 4 * max_hz)
    k = int(allowed[np.argmax(spec[allowed])])
    a, b, c = spec[k - 1], spec[k], spec[(k + 1) % nfft]
    return (freq[k] + 0.5 * (a - c) / (a - 2 * b + c) * fs / nfft) / 4


# --- V1a ---------------------------------------------------------------------------------
def v1a():
    rng = np.random.default_rng(2026)
    shifts = [s * v for v in (100.0, 1000.0, 24375.0, 48750.0) for s in (1, -1)]
    shifts += list(rng.uniform(-MAX_HZ, MAX_HZ, 1000))
    signals = {"tone": np.exp(2j * np.pi * 1e5 * np.arange(12_000) / FS).astype(np.complex64)}
    signals.update({mt.value: message(mt, 2026) for mt in MsgType})
    worst = {"error_hz": 0.0, "error_percent": 0.0, "phase_rad": 0.0, "power_change": 0.0,
             "amplitude": 0.0}
    shape_ok = all(apply_freq_shift(x, FS, 0, 0.0) is x for x in signals.values())
    for x in signals.values():
        keep = np.abs(x) > 0.3 * np.sqrt(np.mean(np.abs(x) ** 2))
        t = np.flatnonzero(keep) / FS
        for shift in shifts:
            phase = rng.uniform(0, 2 * np.pi)
            y = apply_freq_shift(x, FS, shift, phase)
            slope, start = np.polyfit(t, np.unwrap(np.angle(y[keep] * np.conj(x[keep]))), 1)
            err = abs(slope / (2 * np.pi) - shift)
            px, py = (np.mean(np.abs(v.astype(np.complex128)) ** 2) for v in (x, y))
            now = {"error_hz": err, "error_percent": 100 * err / abs(shift),
                   "phase_rad": abs(np.angle(np.exp(1j * (start - phase)))),
                   "power_change": abs(py / px - 1), "amplitude": np.max(np.abs(np.abs(y) - np.abs(x)))}
            worst = {k: max(worst[k], float(now[k])) for k in worst}
            shape_ok &= len(y) == len(x) and y.dtype == np.complex64
    ok = (worst["error_hz"] < 1 and worst["error_percent"] < 1 and worst["phase_rad"] < 1e-3
          and worst["power_change"] < 1e-5 and worst["amplitude"] < 1e-6 and shape_ok)
    return {"pass": bool(ok), "cases": len(shifts) * len(signals), "worst": worst,
            "length_dtype_and_off_ok": bool(shape_ok)}


# --- V1b ---------------------------------------------------------------------------------
def v1b(n=500):
    rng = np.random.default_rng(2026)
    types, rows = list(MsgType), {}
    for snr_db in (0, 10, 20, 30):
        errors = []
        for _ in range(n):
            x = message(types[rng.integers(len(types))], int(rng.integers(1_000_000)))
            shift = rng.uniform(-MAX_HZ, MAX_HZ)
            y = apply_freq_shift(x, FS, shift, rng.uniform(0, 2 * np.pi))
            sigma = np.sqrt(np.mean(np.abs(x) ** 2) * 10 ** (-snr_db / 10) / 2)
            y = y + sigma * (rng.standard_normal(len(y)) + 1j * rng.standard_normal(len(y)))
            errors.append(abs(blind_shift(y) - shift))
        rows[str(snr_db)] = {"median_hz": float(np.median(errors)),
                             "p95_hz": float(np.percentile(errors, 95)),
                             "max_hz": float(np.max(errors))}
    return {"pass": bool(all(rows[s]["p95_hz"] <= 100 for s in ("10", "20", "30"))),
            "messages_per_snr": n, "snr_db": rows}


# --- V1c ---------------------------------------------------------------------------------
def prepare(rec_dir, work):
    """Condition every recording once (Stage 1) and write the catalog."""
    found = {os.path.splitext(f)[0]: os.path.join(d, f)
             for d, _, files in os.walk(rec_dir) for f in files if f.endswith(".dat")}
    missing = [r for r in RECORDINGS if r not in found]
    if missing:
        raise SystemExit(f"recordings not found in --recordings: {missing}")
    os.makedirs(work, exist_ok=True)
    cfg, rows = Config(), []
    for name, drone in RECORDINGS.items():
        out = os.path.join(work, f"{name}_conditioned.npz")
        iq, mask, meta = condition_file(found[name], cfg, drone)
        if not os.path.isfile(out):
            save_conditioned(out, iq, mask, meta)
        rows.append({"drone_model": drone, "condition": "clean", "source_file": name + ".dat",
                     "conditioned_npz_path": out, "fs_hz": cfg.fs_hz, "fc_hz": cfg.fc_hz,
                     "duration_s": len(iq) / cfg.fs_hz, "activity_fraction": float(mask.mean())})
        print(f"  conditioned {name}", flush=True)
    path = os.path.join(work, "catalog.csv")
    write_catalog(path, rows)
    return path


def build(catalog, work, seed, traffic, ppm=PPM):
    """The real assembly.run_batch. Only its last step (cutting the stream into example files)
    is replaced: it measures every message in the finished stream instead of saving ~GBs."""
    rows = []

    def measure_instead_of_saving(iq, insertions, m1, m2, fs, drones, ex_s, iq_dir, pair_id,
                                  cfg, **_):
        for r in insertions:
            if r["inserted"]:
                s, e = r["pkt_start"], r["pkt_end"]
                rows.append({"build": seed, "pair": pair_id, "src": int(r["src_id"]),
                             "logged_hz": float(r["freq_shift_hz"]),
                             "touches_burst": bool(m1[s:e].any() or m2[s:e].any()),
                             "measured_hz": float(blind_shift(iq[s:e], fs))})
        return [{"id": pair_id}]

    cfg = Config(freq_shift_ppm=ppm, background_mode="both_real", traffic_mode=traffic, seed=seed)
    original = assembly.cut_and_label_pair
    assembly.cut_and_label_pair = measure_instead_of_saving
    try:
        assembly.run_batch(catalog, cfg, os.path.join(work, "unused_iq"))
    finally:
        assembly.cut_and_label_pair = original
    return rows


def judge(rows):
    """The V1c rules, the same for the real step and for every broken version."""
    used = [r for r in rows if not r["touches_burst"]]
    err = np.array([abs(r["measured_hz"] - r["logged_hz"]) for r in used])
    groups = {}
    for r in used:
        groups.setdefault((r["build"], r["pair"], r["src"]), []).append(r)
    draws = [float(np.median([r["measured_hz"] for r in g])) for g in groups.values()]
    ppm = np.array(draws) / (Config().fc_hz * 1e-6)
    ks = kstest(ppm, "uniform", args=(-PPM, 2 * PPM))
    within = float(np.mean(err <= 200))
    constant = all(len({r["logged_hz"] for r in g}) == 1 for g in groups.values())
    rules = {"1_within_200_hz": within >= 0.99, "2_one_offset_per_sender": constant,
             "3_spread_is_uniform": bool(ks.pvalue > 0.01) if len(draws) >= MIN_DRAWS else None}
    # None = cannot be judged (too few offset draws for rule 3), never counted as a pass
    verdict = False if False in rules.values() else None if None in rules.values() else True
    return {"pass": verdict, "rules": rules,
            "messages": len(rows), "excluded_touching_a_burst": len(rows) - len(used),
            "share_within_200_hz": within, "median_error_hz": float(np.median(err)),
            "p95_error_hz": float(np.percentile(err, 95)), "max_error_hz": float(err.max()),
            "offset_draws": len(draws), "offset_ppm_min_max": [float(ppm.min()), float(ppm.max())],
            "ks_statistic": float(ks.statistic), "ks_p": float(ks.pvalue)}


def per_group(rows, key):
    out = {}
    for r in rows:
        if not r["touches_burst"]:
            out.setdefault(str(r[key]), []).append(abs(r["measured_hz"] - r["logged_hz"]))
    return {k: {"messages": len(v), "share_within_200_hz": float(np.mean(np.array(v) <= 200)),
                "median_error_hz": float(np.median(v)), "max_error_hz": float(np.max(v))}
            for k, v in out.items()}


# --- V4: broken versions (patched here only, never in src) --------------------------------
def v4(catalog, work):
    Chain, real_apply = chain_module.MessageChain, chain_module.apply_freq_shift
    real_shift = Chain.shift_hz
    seed, traffic = BUILDS[0]

    def wrong_frequency(self, src):
        if src not in self._shift:
            self._shift[src] = float(self.rng.uniform(-PPM, PPM) * 1e-6 * self.cfg.fs_hz)
        return self._shift[src]

    def new_every_message(self, src):
        return float(self.rng.uniform(-PPM, PPM) * 1e-6 * self.cfg.fc_hz)

    broken = {"a_step_off": dict(ppm=0.0),
              "b_sign_flipped": dict(apply=lambda m, fs, s, p=0.0: real_apply(m, fs, -s, p)),
              "c_ppm_times_sample_rate": dict(shift=wrong_frequency),
              "d_new_offset_every_message": dict(shift=new_every_message)}
    out = {}
    for name, b in broken.items():
        print(f"V4 {name}", flush=True)
        try:
            chain_module.apply_freq_shift = b.get("apply", real_apply)
            Chain.shift_hz = b.get("shift", real_shift)
            out[name] = judge(build(catalog, work, seed, traffic, ppm=b.get("ppm", PPM)))
        finally:
            chain_module.apply_freq_shift, Chain.shift_hz = real_apply, real_shift
        out[name]["caught"] = out[name]["pass"] is False
    return {"pass": all(r["caught"] for r in out.values()), "versions": out}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A3_freq_shift_evidence.json"))
    a = ap.parse_args()
    t0 = time.time()
    res = {"step": "A3 frequency shift", "commit_of_src": git("rev-parse", "HEAD"),
           "src_modified": bool(git("status", "--porcelain", "--", "src")),
           "config": {"freq_shift_ppm": PPM, "background_mode": "both_real",
                      "builds_seed_and_traffic": BUILDS, "v1a_v1b_seed": 2026},
           "recordings": list(RECORDINGS)}
    res["V1a"] = v1a()
    print("V1a", res["V1a"], flush=True)
    res["V1b"] = v1b()
    print("V1b", res["V1b"], flush=True)
    catalog = prepare(a.recordings, a.work)
    per_build = {f"seed {s} ({t})": build(catalog, a.work, s, t) for s, t in BUILDS}
    rows = [r for b in per_build.values() for r in b]
    res["V1c"] = judge(rows)
    res["V1c"]["per_build"] = {k: judge(b) for k, b in per_build.items()}
    res["V1c"]["per_pair"] = per_group(rows, "pair")
    print("V1c", {k: v for k, v in res["V1c"].items() if k not in ("per_build", "per_pair")}, flush=True)
    res["V4"] = v4(catalog, a.work)
    res["all_pass"] = all(res[k]["pass"] is True for k in ("V1a", "V1b", "V1c", "V4"))
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=2)
        f.write("\n")
    print(f"ALL PASS: {res['all_pass']}   ({time.time() - t0:.0f} s)")
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

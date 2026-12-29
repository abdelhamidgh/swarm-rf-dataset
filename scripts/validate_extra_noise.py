#!/usr/bin/env python3
"""B5 extra noise: the frozen validation run (rules: docs/validation/B5_extra_noise.md, section 1).

  python scripts/validate_extra_noise.py --recordings FOLDER --work FOLDER [--jobs 2]

--recordings  folder searched (with subfolders) for the 12 DroneDetect CLEAN .dat files
--work        a NEW folder for conditioned recordings and builds (about 20 GB); deleted at the end
--jobs        recordings / pairs handled at once (about 8 GB of memory each)
Writes docs/validation/B5_extra_noise_evidence.json. Exit code 0 only when every rule passes.
"""
import argparse
import gc
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "--src" in sys.argv:                                 # the "code before this branch" build (B5-j)
    sys.path.insert(0, sys.argv[sys.argv.index("--src") + 1])
else:
    sys.path.insert(0, os.path.join(ROOT, "src"))

SEED = 20261222
BASE = "f2079cc"                                        # phaseB before this branch
FS = 60e6
TOL_DB = 0.05
SHAPE_TOL_DB = 0.3
TV_MAX = 0.01
STEPS = tuple(range(0, 11))                             # B5-h; B5-a uses 1, 3, 6, 10
RISES = (1, 3, 6, 10)
PAIR_RISE = 3.0
MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
CONVERTER = os.path.join(ROOT, "configs", "realism", "converter")
RECORDINGS = {"AIR_0010_00": "DJI_Air_2S", "AIR_0010_01": "DJI_Air_2S",
              "DIS_0010_00": "Parrot_Disco", "DIS_0010_01": "Parrot_Disco",
              "INS_0010_02": "DJI_Inspire_2", "INS_0010_03": "DJI_Inspire_2",
              "MIN_0010_00": "DJI_Mavic_Mini", "MIN_0010_01": "DJI_Mavic_Mini",
              "MA1_0010_00": "DJI_Mavic_Pro", "MA1_0010_01": "DJI_Mavic_Pro",
              "MAV_0010_00": "DJI_Mavic_2", "MAV_0010_01": "DJI_Mavic_2"}
PAIRS = [("AIR_0010_00", "DIS_0010_00"), ("DIS_0010_01", "INS_0010_02"),
         ("INS_0010_03", "MA1_0010_00"), ("MA1_0010_01", "MAV_0010_00"),
         ("MAV_0010_01", "MIN_0010_00"), ("MIN_0010_01", "AIR_0010_01")]
WHITE_MUST_FAIL = ("DIS_0010_00", "AIR_0010_01")
BURSTS = (("MIN_0010_00", 40.0), ("MIN_0010_01", 40.0), ("MAV_0010_00", 25.0), ("MAV_0010_01", 25.0))


def db(a, b):
    return float(10 * np.log10(a / b))


def seeded(*key):
    """One random stream per check: the frozen seed plus a fixed key."""
    return np.random.default_rng([SEED] + [int.from_bytes(hashlib.sha256(str(k).encode()).digest()[:4], "big")
                                           for k in key])


# --- B5-c: the rise the code table predicts -----------------------------------------------------
def predicted_rise_db(conv, rise_db, dc=0.0):
    """The rise of the floor after rounding, from recording A's code table alone: its noise power
    after the table with the added noise / without it, I and Q added. `dc` = the power of the
    constant offset (normalized units); noise does not change it, it is part of floor_power."""
    from swarmrf.realism.converter import _rounded_moments
    u2 = (float(conv.scale) * float(conv.std)) ** 2

    def power(added):                                   # added: noise power per channel, codes^2
        return sum(_rounded_moments(c, c.noise_mean, float(np.sqrt(c.noise_sd ** 2 + added)))[1]
                   for c in conv.ch.values()) / u2 + dc
    p0 = power(0.0)
    return db(power(p0 * (10 ** (rise_db / 10) - 1) * u2 / 2), p0)


# --- B5-b: the shape of the added noise ---------------------------------------------------------
def shape_error_db(x, meas, fs=FS):
    """Spectrum of x minus the measured noise shape in 1 MHz bins (dB), both at the same total power."""
    from scipy.signal import welch
    f, p = welch(x, fs, nperseg=1200, return_onesided=False, detrend=False)     # 50 kHz bins
    f = f / 1e6
    want = 10 ** (np.interp(f, meas["filter_shape_mhz"], meas["filter_shape_db"]) / 10)
    b = np.clip(np.floor(f + 30).astype(int), 0, 59)
    got, want = np.bincount(b, p / p.sum()), np.bincount(b, want / want.sum())
    return 10 * np.log10(got / want)


# --- B5-i: rounding inside bursts ---------------------------------------------------------------
def burst_distance(conv, sd, rise_db, rng, n=2_000_000):
    """{fill: {channel: total variation distance}} between our codes and those of a receiver that saw
    the same smooth burst (normal, spread `sd` codes) with the same extra noise."""
    from swarmrf.realism.converter import round_whole
    u = float(conv.scale) * float(conv.std)
    floor = sum(c.noise_sd ** 2 for c in conv.ch.values())
    amp = np.sqrt(floor * (10 ** (rise_db / 10) - 1) / 2)
    smooth = [c.noise_mean + sd * rng.standard_normal(n) for c in conv.ch.values()]
    noise = [amp * rng.standard_normal(n) for _ in range(2)]
    before = conv.from_codes(*[c.code_of(s) for c, s in zip(conv.ch.values(), smooth)])
    truth = [c.code_of(s + w) for c, s, w in zip(conv.ch.values(), smooth, noise)]
    after = (before + ((noise[0] + 1j * noise[1]) / u)).astype(np.complex64)
    out = {}
    for fill in ("local", "quiet"):
        got = conv.to_codes(round_whole(after, before, conv, rng, fill=fill))
        out[fill] = {}
        for c, g, t in zip("iq", got, truth):
            g = np.round(g).astype(np.int64)
            lo = min(g.min(), t.min())
            m = int(max(g.max(), t.max()) - lo) + 1
            out[fill][c] = float(0.5 * np.abs(np.bincount(g - lo, minlength=m)
                                              - np.bincount(t - lo, minlength=m)).sum() / n)
    return out


# --- one recording: B5-a, b, c, g, h ------------------------------------------------------------
def check_recording(name, path, steps=STEPS):
    from swarmrf.conditioning import activity_mask, normalize
    from swarmrf.config import Config
    from swarmrf.io import read_iq_dat
    from swarmrf.realism.converter import load_converter
    from swarmrf.realism.measure import find_band, floor_details
    from swarmrf.realism.params import load_measurements
    from swarmrf.realism.receiver import quantize
    from swarmrf.scenario.extra_noise import raise_floor
    t0, cfg = time.time(), Config()
    meas, conv = load_measurements(MEASURED, name), load_converter(CONVERTER, name)
    iq = normalize(read_iq_dat(path))
    mask = activity_mask(iq, FS, cfg.activity_win_ms, cfg.activity_k)
    bands = find_band(iq, mask, FS)

    def floor(x):                                       # Member 1's floor, on the clean windows of `iq`
        return floor_details(x, mask, bands["band_on_mask"], FS, bands["band_checked_mask"])
    base = floor(iq)
    dc = base["floor_power"] - base["floor_power_no_dc"]
    row = {"recording": name, "clean_samples": int(base["floor_clean_ms"] * FS / 1e3),
           "floor_file": meas["floor_power"], "floor_measured": base["floor_power"], "a": {}, "c": {}}
    for rise in steps:
        noisy = raise_floor(iq, float(rise), meas["floor_power"], "fitted", seeded("a", name, rise),
                            model=meas, fs=FS)
        row["a"][rise] = db(floor(noisy)["floor_power"], base["floor_power"])
        if rise in RISES:
            r = quantize(noisy, 12, conv, before=iq, rng=seeded("c", name, rise), whole=True)
            row["c"][rise] = {"measured_db": db(floor(r)["floor_power"], base["floor_power"]),
                              "predicted_db": predicted_rise_db(conv, rise, dc)}
            del r
        del noisy
        gc.collect()
    quiet = np.zeros(20_000_000, np.complex64)
    row["b"] = {t: float(np.max(np.abs(shape_error_db(
        raise_floor(quiet, 3.0, 1.0, t, seeded("b", name, t), model=meas, fs=FS), meas))))
        for t in ("fitted", "awgn")}
    row["seconds"] = round(time.time() - t0)
    print(f"  {name}: a {[round(v - k, 3) for k, v in row['a'].items()]} "
          f"c {[round(v['measured_db'] - v['predicted_db'], 3) for v in row['c'].values()]} "
          f"b {row['b']} ({row['seconds']} s)", flush=True)
    return row


# --- one pair: B5-d, e, f, j --------------------------------------------------------------------
def pair_config(a, rise):
    """Every Phase A step on, B5 at `rise`. Receiver flaws are left out only when recording A has none
    measured (AIR_0010_00: its measurement file says "mostly noise near the centre"; A4 stops on it)."""
    from swarmrf.config import Config
    from swarmrf.realism.params import load_measurements
    flaws = load_measurements(MEASURED, a)["q_gain"] is not None
    kw = {"extra_noise_db": rise, "extra_noise_type": "fitted"} if rise else {}
    return Config(background_mode="one_real", snr_mode="floor", msg_snr_db=20.0, freq_shift_ppm=20.0,
                  receiver_flaws_dir=MEASURED, apply_receiver_flaws=flaws,
                  adc_bits=12, adc_converter_dir=CONVERTER, seed=SEED, **kw)


def build(a, b, paths, rise, iq_dir, old_way=False):
    """The pair through the real pipeline (assembly.run_batch): (labels, insertion log).
    old_way: only the message samples are rounded, the noise elsewhere is not (B5-f)."""
    from swarmrf import assembly
    from swarmrf.io import write_catalog
    cat = iq_dir + "_catalog.csv"
    write_catalog(cat, [{"drone_model": RECORDINGS[r], "condition": "clean", "source_file": r + ".dat",
                         "conditioned_npz_path": paths[r], "fs_hz": FS, "fc_hz": 2.4375e9,
                         "duration_s": 2.0, "activity_fraction": 0.0} for r in (a, b)])
    keep = {k: getattr(assembly, k) for k in ("assign_recording_splits", "raise_floor", "quantize")}
    assembly.assign_recording_splits = lambda ids, *_, **__: ({i: "train" for i in ids}, "")
    if old_way:
        seen = {}

        def raise_floor(iq, *args, **kw):
            seen["clean"] = iq
            return keep["raise_floor"](iq, *args, **kw)

        def quantize(iq, *args, before=None, **kw):
            msg = seen["clean"] != before
            out = np.array(iq)
            out[msg] = keep["quantize"](iq, *args, before=before, **kw)[msg]
            return out
        assembly.raise_floor, assembly.quantize = raise_floor, quantize
    try:
        labels, ins, _ = assembly.run_batch(cat, pair_config(a, rise), iq_dir)
    finally:
        for k, v in keep.items():
            setattr(assembly, k, v)
    return labels, ins


def on_codes(labels, iq_dir, conv):
    """Share of samples on the converter's codes, swarm and no-swarm examples."""
    from swarmrf.realism.converter import GRID_TOL
    n = {True: [0, 0], False: [0, 0]}
    for ex, swarm in zip(labels["id"], labels["interdrone_present"]):
        ci, cq = conv.to_codes(np.load(os.path.join(iq_dir, ex + ".npy")))
        ok = (np.abs(ci - np.round(ci)) <= GRID_TOL) & (np.abs(cq - np.round(cq)) <= GRID_TOL)
        n[bool(swarm)][0] += int(ok.sum())
        n[bool(swarm)][1] += len(ok)
    if not n[True][1] or not n[False][1]:
        raise RuntimeError("a pair needs both swarm and no-swarm examples")
    return {"swarm": n[True][0] / n[True][1], "no_swarm": n[False][0] / n[False][1],
            "swarm_examples": int(labels["interdrone_present"].sum()), "examples": int(len(labels))}


def codes_ok(s):
    return (min(s["swarm"], s["no_swarm"]) >= 0.999 and abs(s["swarm"] - s["no_swarm"]) < 0.001)


def digest(labels, ins, iq_dir):
    h = hashlib.sha256(labels.to_csv(index=False).encode() + ins.to_csv(index=False).encode())
    for ex in labels["id"]:
        with open(os.path.join(iq_dir, ex + ".npy"), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


def check_pair(a, b, paths, work, old_src=None):
    from swarmrf.realism.converter import load_converter
    t0, conv = time.time(), load_converter(CONVERTER, a)
    row, d = {"pair": f"{a}__{b}"}, os.path.join(work, f"{a}__{b}_")
    l0, i0 = build(a, b, paths, 0.0, d + "off")
    if old_src:                                         # the same build with the code before this branch
        row["off_sha256"] = digest(l0, i0, d + "off")
        out = subprocess.run([sys.executable, os.path.abspath(__file__), "--src", old_src, "--hash-pair", a, b,
                              "--recordings", "-", "--work", work], capture_output=True, text=True)
        if out.returncode:
            raise RuntimeError(out.stderr[-2000:])
        row["before_branch_sha256"] = out.stdout.strip().splitlines()[-1]
    shutil.rmtree(d + "off")
    l1, i1 = build(a, b, paths, PAIR_RISE, d + "on")
    row["e"] = on_codes(l1, d + "on", conv)
    shutil.rmtree(d + "on")
    l2, _ = build(a, b, paths, PAIR_RISE, d + "old", old_way=True)
    row["f"] = on_codes(l2, d + "old", conv)
    shutil.rmtree(d + "old")
    row["messages"] = int(i0["inserted"].sum())
    row["d_same_snr"] = bool(row["messages"] > 0 and i0["msg_snr_db"].equals(i1["msg_snr_db"])
                             and l0["msg_snr_db"].equals(l1["msg_snr_db"]))
    row["j_same_messages"] = bool(i0.equals(i1) and l0.equals(l1))
    row["seconds"] = round(time.time() - t0)
    print(f"  {row}", flush=True)
    return row


def condition(name, path, work):
    from swarmrf.conditioning import condition_file
    from swarmrf.config import Config
    from swarmrf.io import save_conditioned
    out = os.path.join(work, f"{name}_conditioned.npz")
    save_conditioned(out, *condition_file(path, Config(), RECORDINGS[name]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "B5_extra_noise_evidence.json"))
    ap.add_argument("--src", help=argparse.SUPPRESS)
    ap.add_argument("--hash-pair", nargs=2, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.hash_pair:
        a, b = args.hash_pair
        d = os.path.join(args.work, "before_branch")
        paths = {r: os.path.join(args.work, f"{r}_conditioned.npz") for r in (a, b)}
        print(digest(*build(a, b, paths, 0.0, d), d))
        shutil.rmtree(d)
        return 0

    from concurrent.futures import ProcessPoolExecutor
    from swarmrf.realism.converter import load_converter
    found = {os.path.splitext(f)[0]: os.path.join(d, f)
             for d, _, files in os.walk(args.recordings) for f in files if f.endswith(".dat")}
    missing = [r for r in RECORDINGS if r not in found]
    if missing:
        raise SystemExit(f"recordings not found: {missing}")
    if os.path.exists(args.work):
        raise SystemExit("--work must be a new folder")
    os.makedirs(args.work)

    def git(*a, **kw):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=True, **kw).stdout
    ev = {"commit": git("rev-parse", "--short", "HEAD", text=True).strip(),
          "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no", text=True).strip()),
          "seed": SEED, "base": BASE}
    try:
        tar = os.path.join(args.work, "old.tar")
        git("archive", "-o", tar, BASE, "src")
        old = os.path.join(args.work, "old")
        shutil.unpack_archive(tar, old)
        bursts = []
        for name, sd in BURSTS:
            for rise in (1, 3):
                bursts.append({"table": name, "spread_codes": sd, "rise_db": rise,
                               **burst_distance(load_converter(CONVERTER, name), sd, rise, seeded("i", name, rise))})
                print("  B5-i", bursts[-1], flush=True)
        with ProcessPoolExecutor(args.jobs, max_tasks_per_child=1) as ex:
            paths = dict(zip(RECORDINGS, [f.result() for f in
                                          [ex.submit(condition, r, found[r], args.work) for r in RECORDINGS]]))
            pairs = [f.result() for f in [ex.submit(check_pair, a, b, paths, args.work,
                                                    os.path.join(old, "src") if k == 0 else None)
                                          for k, (a, b) in enumerate(PAIRS)]]
            recs = [f.result() for f in [ex.submit(check_recording, r, found[r]) for r in RECORDINGS]]
    finally:
        shutil.rmtree(args.work, ignore_errors=True)
    ev.update(recordings=recs, pairs=pairs, bursts=bursts)

    def rise_ok(r, steps):
        return all(abs(r["a"][s] - s) <= TOL_DB for s in steps)
    ev["rules"] = {
        "B5-a": all(rise_ok(r, RISES) and r["clean_samples"] >= 1_000_000 for r in recs),
        "B5-b": (all(r["b"]["fitted"] <= SHAPE_TOL_DB for r in recs)
                 and all(r["b"]["awgn"] > SHAPE_TOL_DB for r in recs if r["recording"] in WHITE_MUST_FAIL)),
        "B5-c": all(abs(v["measured_db"] - v["predicted_db"]) <= TOL_DB for r in recs for v in r["c"].values()),
        "B5-d": all(p["d_same_snr"] for p in pairs),
        "B5-e": all(codes_ok(p["e"]) for p in pairs),
        "B5-f": not any(codes_ok(p["f"]) for p in pairs),
        "B5-g": all(abs(r["a"][0] - 3.0) > TOL_DB for r in recs),
        "B5-h (steps)": all(rise_ok(r, STEPS) for r in recs),
        "B5-i": (all(max(b["local"].values()) <= TV_MAX for b in bursts)
                 and all(b["quiet"]["i"] > TV_MAX for b in bursts)),
        "B5-j": (pairs[0]["off_sha256"] == pairs[0]["before_branch_sha256"]
                 and all(p["j_same_messages"] for p in pairs))}
    ev["verdict"] = "PASS" if all(ev["rules"].values()) else "FAIL"
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(ev, fh, indent=1)
        fh.write("\n")
    print({k: "PASS" if v else "FAIL" for k, v in ev["rules"].items()})
    print("verdict:", ev["verdict"], "| commit", ev["commit"], "| uncommitted:", ev["uncommitted_changes"])
    return 0 if ev["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

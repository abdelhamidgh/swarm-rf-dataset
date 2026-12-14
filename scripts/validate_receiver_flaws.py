"""A4 receiver flaws: run the V1 checks of docs/validation/A4_receiver_flaws.md.

    python scripts/validate_receiver_flaws.py --recordings FOLDER --work FOLDER
    python scripts/validate_receiver_flaws.py --recordings FOLDER --work FOLDER --practice

--recordings  folder searched (with subfolders) for the DroneDetect .dat files listed in RECORDINGS
--work        where to make a new temporary folder for the conditioned recordings (about 1 GB
              each). It is made fresh for every run and deleted at the end.
--practice    a small trial run: other random numbers, fewer cases, a few pairs, and no evidence
              file. It shows that the script works; its result never counts.

Without --practice it is the official run: it needs committed code, and the numbers go to
docs/validation/A4_receiver_flaws_evidence.json. The pass rules live in the gate report and are
committed before the run. Exit code 0 only when every check passes.
"""
import argparse
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
import scipy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from swarmrf import assembly  # noqa: E402
from swarmrf.conditioning import condition_file  # noqa: E402
from swarmrf.config import Config  # noqa: E402
from swarmrf.io import read_catalog, save_conditioned, write_catalog  # noqa: E402
from swarmrf.noise_model import model_file_name, recording_model_names  # noqa: E402
from swarmrf.protocol.messages import MsgType, make_random_message  # noqa: E402
from swarmrf.realism import chain as chain_module  # noqa: E402
from swarmrf.realism import receiver as receiver_module  # noqa: E402
from swarmrf.realism.receiver import apply_receiver_flaws  # noqa: E402
from swarmrf.realism.transmit import apply_freq_shift  # noqa: E402
from swarmrf.synthesis import _qpsk_shape  # noqa: E402

# the pass limits (gate report, section 1)
MAX_GAIN, MAX_PHASE_DEG = 0.001, 0.05       # mirror (V1a, V1e)
MAX_FILTER_DB, MAX_LOUDNESS_DB = 0.1, 0.2   # V1b, V1c

FS = float(Config().fs_hz)
PPM = 20.0
MAX_HZ = PPM * 1e-6 * Config().fc_hz
# the team's 12 recordings: two per drone model
RECORDINGS = {"AIR_0010_00": "DJI_Air_2S", "AIR_0010_01": "DJI_Air_2S",
              "DIS_0010_00": "Parrot_Disco", "DIS_0010_01": "Parrot_Disco",
              "INS_0010_02": "DJI_Inspire_2", "INS_0010_03": "DJI_Inspire_2",
              "MIN_0010_00": "DJI_Mavic_Mini", "MIN_0010_01": "DJI_Mavic_Mini",
              "MA1_0010_00": "DJI_Mavic_Pro", "MA1_0010_01": "DJI_Mavic_Pro",
              "MAV_0010_00": "DJI_Mavic_2", "MAV_0010_01": "DJI_Mavic_2"}
MHZ = np.linspace(-29.5, 29.5, 64)
SHAPES = {                                  # made-up filters: dB at each of the 64 frequencies
    "off": None,                            # no filter (a dummy file may leave it out)
    "flat": np.zeros(64),
    "steep": np.interp(np.abs(MHZ), [0, 5, 10, 14, 20, 25, 30], [-1.7, -1.1, 0.4, 1.6, -19, -22, -23]),
    "lopsided": np.interp(MHZ, [-30, 0, 30], [-12, -1, 3])}
TONES_MHZ = (0, 2, -2, 5, -5, 10, -10, 20, -20, 25, -25)
N_BOOT = 2000


def settings(practice):
    """Random seeds and sizes. A practice run never uses the official run's random numbers."""
    if practice:
        return {"seed": 91, "build_seed": 92, "value_pairs": 40, "broken_pairs": 10, "max_pairs": 3}
    return {"seed": 2027, "build_seed": 12, "value_pairs": 1000, "broken_pairs": 100, "max_pairs": 0}


def flaws_of(q_gain, phase_deg, shape):
    out = {"q_gain": float(q_gain), "iq_phase_deg": float(phase_deg)}
    if SHAPES[shape] is None:
        return {**out, "dummy": True}
    return {**out, "filter_shape_mhz": MHZ.tolist(), "filter_shape_db": SHAPES[shape].tolist()}


def message(msg_type, rng):
    """A clean message with a frequency shift and a start phase, as step A3 leaves it."""
    cfg = Config()
    bits = make_random_message(msg_type, random.Random(int(rng.integers(2 ** 31))), 1, 2, 0).build_on_air_bits()
    x = _qpsk_shape(np.array([int(b) for b in bits]), cfg.sps, cfg.rrc_beta).astype(np.complex64)
    return apply_freq_shift(x, FS, rng.uniform(-MAX_HZ, MAX_HZ), rng.uniform(0, 2 * np.pi))


# --- measuring the flaws back (nothing here uses the code under test) -----------------------
def own_filter(x, shape):
    """A separate copy of the filter, centre at 0 dB, with more zeros after the message."""
    if SHAPES[shape] is None:
        return np.asarray(x, dtype=np.complex128)
    n = len(x)
    f = np.fft.fftfreq(4 * n, 1 / FS) / 1e6
    db = np.interp(f, MHZ, SHAPES[shape]) - np.interp(0, MHZ, SHAPES[shape])
    return np.fft.ifft(np.fft.fft(np.asarray(x, dtype=np.complex128), 4 * n) * np.exp(db * np.log(10) / 20))[:n]


def measured_mirror(x, y, shape):
    """(q_gain, iq_phase_deg) of y against its clean copy x: least squares of y on the filtered x
    and the filtered conj(x). Their ratio is the mirror, and the two values follow from it."""
    a, b = own_filter(x, shape), own_filter(np.conj(x), shape)
    A = np.array([[np.vdot(a, a), np.vdot(a, b)], [np.vdot(b, a), np.vdot(b, b)]])
    k1, k2 = np.linalg.solve(A, np.array([np.vdot(a, y), np.vdot(b, y)]))
    rho = k2 / np.conj(k1)
    r = (1 - rho) / (1 + rho)
    return float(abs(r)), float(-np.degrees(np.angle(r)))


def change_db(y, x):
    power = [np.mean(np.abs(np.asarray(v, dtype=np.complex128)) ** 2) for v in (y, x)]
    return float(10 * np.log10(power[0] / power[1]))


# --- V1a, V1b, V1c, V1d: synthetic ----------------------------------------------------------
def v1a(n, seed, apply=apply_receiver_flaws):
    rng = np.random.default_rng(seed)
    gain_err, phase_err = [], []
    for _ in range(n):
        g, p = rng.uniform(0.98, 1.02), rng.uniform(-2, 2)
        for mt in MsgType:
            x = message(mt, rng)
            for shape in ("off", "flat", "steep"):
                got_g, got_p = measured_mirror(x, apply(x, flaws_of(g, p, shape), FS), shape)
                gain_err.append(abs(got_g - g))
                phase_err.append(abs(got_p - p))
    gain_err, phase_err = np.array(gain_err), np.array(phase_err)
    good = (gain_err < MAX_GAIN) & (phase_err < MAX_PHASE_DEG)
    return {"pass": bool(good.all()), "cases": len(good), "share_within_limits": float(good.mean()),
            "worst_q_gain_error": float(gain_err.max()), "worst_phase_error_deg": float(phase_err.max())}


def v1b(apply=apply_receiver_flaws):
    rows = {}
    for shape in ("flat", "steep", "lopsided"):
        for f in TONES_MHZ:
            tone = np.exp(2j * np.pi * f * 1e6 * np.arange(12_000) / FS)
            y = apply(tone, flaws_of(1.0, 0.0, shape), FS)
            want = float(np.interp(f, MHZ, SHAPES[shape]) - np.interp(0, MHZ, SHAPES[shape]))
            got = change_db(y[3000:9000], tone[3000:9000])
            rows[f"{shape} {f:+d} MHz"] = {"want_db": want, "got_db": got, "error_db": abs(got - want)}
    worst = max(r["error_db"] for r in rows.values())
    return {"pass": bool(worst < MAX_FILTER_DB), "tones": len(rows), "worst_error_db": worst, "rows": rows}


def v1c(n, seed, apply=apply_receiver_flaws):
    rng, change = np.random.default_rng(seed + 1), []
    for _ in range(n):
        g, p = rng.uniform(0.99, 1.01), rng.uniform(0, 1.5)
        for mt in MsgType:
            x = message(mt, rng)
            change += [change_db(apply(x, flaws_of(g, p, shape), FS), x) for shape in ("off", "flat", "steep")]
    change = np.array(change)
    return {"pass": bool(np.abs(change).max() < MAX_LOUDNESS_DB), "cases": len(change),
            "change_db_min_max": [float(change.min()), float(change.max())]}


def v1d(seed):
    x = message(MsgType.TASK_ASSIGN, np.random.default_rng(seed + 2))
    good = flaws_of(0.995, 1.0, "steep")

    def stops(change, remove=()):
        bad = {k: v for k, v in {**good, **change}.items() if k not in remove}
        try:
            apply_receiver_flaws(x, bad, FS)
        except ValueError:
            return True
        return False

    nan, rules = float("nan"), {}
    rules["1_off_returns_the_same_object"] = apply_receiver_flaws(x, None, FS) is x
    rules["2_bad_mirror_values_stop"] = (
        all(stops({}, (k,)) and all(stops({k: v}) for v in (None, nan, float("inf"), "1.0"))
            for k in ("q_gain", "iq_phase_deg")) and stops({"q_gain": 0.0}) and stops({"q_gain": -1.0}))
    rules["3_bad_filter_shapes_stop"] = (
        stops({}, ("filter_shape_db",)) and stops({}, ("filter_shape_mhz",))
        and stops({}, ("filter_shape_db", "filter_shape_mhz"))
        and all(stops(c) for c in ({"filter_shape_db": None}, {"filter_shape_db": [0.0]},
                                   {"filter_shape_db": [nan] * 64}, {"filter_shape_mhz": MHZ[::-1].tolist()},
                                   {"filter_shape_mhz": (MHZ + 100).tolist()})))
    dummy = apply_receiver_flaws(x, flaws_of(1.0, 0.0, "off"), FS)
    rules["3_a_dummy_file_may_leave_the_shape_out"] = bool(np.allclose(dummy, x, atol=1e-6))
    y = apply_receiver_flaws(x, good, FS)
    rules["4_length_and_type_kept"] = len(y) == len(x) and y.dtype == np.complex64
    return {"pass": all(rules.values()), "rules": rules}


# --- V1e: the real pipeline -----------------------------------------------------------------
def prepare(rec_dir, work, seed):
    """Condition every recording (Stage 1), write the catalog, and give every recording its own
    made-up flaws. Returns (catalog path, flaws folder, {recording id: (name, q_gain, phase, shape)})."""
    found = {os.path.splitext(f)[0]: os.path.join(d, f)
             for d, _, files in os.walk(rec_dir) for f in files if f.endswith(".dat")}
    missing = [r for r in RECORDINGS if r not in found]
    if missing:
        raise SystemExit(f"recordings not found in --recordings: {missing}")
    cfg, rows = Config(), []
    for name, drone in RECORDINGS.items():
        out = os.path.join(work, f"{name}_conditioned.npz")
        iq, mask, meta = condition_file(found[name], cfg, drone)
        save_conditioned(out, iq, mask, meta)
        rows.append({"drone_model": drone, "condition": "clean", "source_file": name + ".dat",
                     "conditioned_npz_path": out, "fs_hz": cfg.fs_hz, "fc_hz": cfg.fc_hz,
                     "duration_s": len(iq) / cfg.fs_hz, "activity_fraction": float(mask.mean())})
        print(f"  conditioned {name}", flush=True)
    path = os.path.join(work, "catalog.csv")
    write_catalog(path, rows)

    # 12 different pairs of values, at least 0.005 or 0.25 deg apart, dealt out at random
    values = [(g, p) for g in (0.985, 0.995, 1.005, 1.015) for p in (-1.0, 0.5, 1.5)]
    order = np.random.default_rng(seed).permutation(len(values))
    folder, truth = os.path.join(work, "flaws"), {}
    os.makedirs(folder)
    catalog = read_catalog(path)
    for k, (rec_id, model_name, name) in enumerate(zip(assembly.recording_ids(catalog),
                                                       recording_model_names(catalog), RECORDINGS)):
        (g, p), shape = values[order[k]], ("flat", "steep")[k % 2]
        truth[rec_id] = (name, g, p, shape)
        own = {"floor_power": 1e-3, "band_low_mhz": None, "band_high_mhz": None, "band_on_frac": 0.0,
               "image_rejection_db": 40.0, "filter_edge_db": 0.0, **flaws_of(g, p, shape),
               "note": "made-up values for the A4 validation, not measurements"}
        with open(os.path.join(folder, model_file_name(model_name)), "w", encoding="utf-8") as f:
            json.dump(own, f)
    return path, folder, truth


def build(catalog, folder, work, seed, max_pairs, step_on):
    """The real assembly.run_batch. Only its last step (cutting the stream into example files) is
    replaced: it keeps every message's piece of the finished stream instead. MessageChain.apply is
    wrapped to keep what was sent. Returns {(pair, start): {"stream", "sent", "src"}}."""
    out, sent = {}, []

    def keep_sent(self, pkt, src_id):
        add, info = original_apply(self, pkt, src_id)
        sent.append(add)
        return add, {**info, "sent_index": len(sent) - 1}

    def keep_pieces(iq, insertions, m1, m2, fs, drones, ex_s, iq_dir, pair_id, cfg, **_):
        for r in insertions:
            if r["inserted"]:
                s, e = int(r["pkt_start"]), int(r["pkt_end"])
                out[(pair_id, s)] = {"stream": iq[s:e].copy(), "sent": sent[r["sent_index"]],
                                     "src": int(r["src_id"])}
        sent.clear()
        return [{"id": pair_id}]

    cfg = Config(freq_shift_ppm=PPM, background_mode="both_real", traffic_mode="simulated", seed=seed,
                 receiver_flaws_dir=folder, apply_receiver_flaws=step_on)
    original, original_apply = assembly.cut_and_label_pair, chain_module.MessageChain.apply
    assembly.cut_and_label_pair = keep_pieces
    chain_module.MessageChain.apply = keep_sent
    try:
        assembly.run_batch(catalog, cfg, os.path.join(work, "unused_iq"), max_pairs=max_pairs)
    finally:
        assembly.cut_and_label_pair = original
        chain_module.MessageChain.apply = original_apply
    return out


def judge_pipeline(on, off, truth, seed):
    """Every message in the finished stream against the values of the pair's FIRST recording (A)."""
    same = set(on) == set(off)
    blocks = {}
    for key in sorted(set(on) & set(off)):
        rec_a = key[0].split("__")[0]
        _, g, p, shape = truth[rec_a]
        # the message in the finished stream: what the step changed, on top of what was sent without it
        y = on[key]["stream"].astype(np.complex128) - off[key]["stream"] + off[key]["sent"]
        got_g, got_p = measured_mirror(off[key]["sent"], y, shape)
        blocks.setdefault(rec_a, {}).setdefault((key[0], on[key]["src"]), []).append((abs(got_g - g), abs(got_p - p)))
    rng, rows, every = np.random.default_rng(seed), {}, []
    for rec_a, own in blocks.items():
        own = [np.array(b) for b in own.values()]               # a block = one sender in one pair
        err = np.concatenate(own)
        every.append(err)
        boot = np.array([np.median(np.concatenate([own[i] for i in rng.integers(len(own), size=len(own))]), axis=0)
                         for _ in range(N_BOOT)])
        low, high = np.percentile(boot, [2.5, 97.5], axis=0)
        rows[truth[rec_a][0]] = {
            "messages": len(err), "blocks": len(own),
            "share_within_limits": float(np.mean((err[:, 0] < MAX_GAIN) & (err[:, 1] < MAX_PHASE_DEG))),
            "worst_q_gain_error": float(err[:, 0].max()), "worst_phase_error_deg": float(err[:, 1].max()),
            "median_q_gain_error": float(np.median(err[:, 0])), "median_q_gain_error_95": [float(low[0]), float(high[0])],
            "median_phase_error_deg": float(np.median(err[:, 1])), "median_phase_error_deg_95": [float(low[1]), float(high[1])]}
    if not every:
        return {"pass": None, "messages": 0}                     # nothing to judge is never a pass
    err = np.concatenate(every)
    good = (err[:, 0] < MAX_GAIN) & (err[:, 1] < MAX_PHASE_DEG)
    return {"pass": bool(good.all() and same), "messages": len(err), "same_messages_in_both_builds": same,
            "pairs": len({k[0] for k in on}), "share_within_limits": float(good.mean()),
            "worst_q_gain_error": float(err[:, 0].max()), "worst_phase_error_deg": float(err[:, 1].max()),
            "per_recording_a": rows}


# --- the five broken versions (patched here only, never in src) -------------------------------
def broken_synthetic(s):
    real = apply_receiver_flaws

    def no_mirror(m, flaws, fs):
        return real(m, {**flaws, "q_gain": 1.0, "iq_phase_deg": 0.0}, fs)

    def wrong_sign(m, flaws, fs):
        return real(m, {**flaws, "iq_phase_deg": -flaws["iq_phase_deg"]}, fs)

    def flipped(m, flaws, fs):
        return real(m, {**flaws, "filter_shape_db": flaws["filter_shape_db"][::-1]}, fs)

    def centre_not_zero(m, flaws, fs):
        original = receiver_module._filter_shape
        receiver_module._filter_shape = lambda f: None if f.get("dummy") else (
            np.array(f["filter_shape_mhz"]), np.array(f["filter_shape_db"]))
        try:
            return real(m, flaws, fs)
        finally:
            receiver_module._filter_shape = original

    n, seed = s["broken_pairs"], s["seed"] + 3
    out = {"a_no_mirror": {"V1a": v1a(n, seed, no_mirror)}, "b_wrong_sign": {"V1a": v1a(n, seed, wrong_sign)},
           "d_filter_flipped": {"V1b": v1b(flipped)},
           "e_centre_not_zero": {"V1b": v1b(centre_not_zero), "V1c": v1c(n, seed, centre_not_zero)}}
    for checks in out.values():
        for r in checks.values():
            r.pop("rows", None)
    return out


def build_with_bs_flaws(catalog, folder, work, seed, max_pairs):
    """Broken version (c): the chain gets recording B's values (the file loaded last)."""
    real_load, real_chain, loaded = assembly.load_measurements, assembly.MessageChain, []

    def load(path, name):
        loaded.append(real_load(path, name))
        return loaded[-1]

    def chain(*args, **kw):
        return real_chain(*args, **{**kw, "flaws": loaded[-1]})

    assembly.load_measurements, assembly.MessageChain = load, chain
    try:
        return build(catalog, folder, work, seed, max_pairs, step_on=True)
    finally:
        assembly.load_measurements, assembly.MessageChain = real_load, real_chain


# --- the run ----------------------------------------------------------------------------------
def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def run_all_checks(recordings, work, s):
    res = {"V1a": v1a(s["value_pairs"], s["seed"]), "V1b": v1b(), "V1c": v1c(s["value_pairs"], s["seed"]),
           "V1d": v1d(s["seed"])}
    versions = broken_synthetic(s)
    print("synthetic checks done", flush=True)
    catalog, folder, truth = prepare(recordings, work, s["seed"] + 4)
    args = (catalog, folder, work, s["build_seed"], s["max_pairs"])
    off = build(*args, step_on=False)
    res["V1e"] = judge_pipeline(build(*args, step_on=True), off, truth, s["seed"] + 5)
    res["V1e"]["values_given"] = {v[0]: {"q_gain": v[1], "iq_phase_deg": v[2], "filter": v[3]}
                                  for v in truth.values()}
    wrong = judge_pipeline(build_with_bs_flaws(*args), off, truth, s["seed"] + 5)
    wrong.pop("per_recording_a", None)
    versions["c_recording_b_values"] = {"V1e": wrong}
    for checks in versions.values():
        checks["caught"] = all(r["pass"] is False for r in checks.values())
    res["broken_versions"] = {"pass": all(v["caught"] for v in versions.values()),
                              "versions": dict(sorted(versions.items()))}
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", required=True)
    ap.add_argument("--work", default=tempfile.gettempdir())
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A4_receiver_flaws_evidence.json"))
    ap.add_argument("--practice", action="store_true")
    a = ap.parse_args()
    changed = git("status", "--porcelain", "--", "src", "scripts/validate_receiver_flaws.py",
                  "docs/validation/A4_receiver_flaws.md")
    if changed and not a.practice:
        raise SystemExit(f"the official run needs committed code and pass rules; not committed:\n{changed}")
    t0, s = time.time(), settings(a.practice)
    res = {"step": "A4 receiver flaws", "official": not a.practice, "commit": git("rev-parse", "HEAD"),
           "limits": {"q_gain": MAX_GAIN, "iq_phase_deg": MAX_PHASE_DEG, "filter_db": MAX_FILTER_DB,
                      "loudness_db": MAX_LOUDNESS_DB},
           "settings": {**s, "freq_shift_ppm": PPM, "background_mode": "both_real", "traffic_mode": "simulated"},
           "versions": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__},
           "recordings": list(RECORDINGS)}
    os.makedirs(a.work, exist_ok=True)
    work = tempfile.mkdtemp(prefix="a4_receiver_flaws_", dir=a.work)      # always new, never reused
    try:
        res.update(run_all_checks(a.recordings, work, s))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    checks = ("V1a", "V1b", "V1c", "V1d", "V1e", "broken_versions")
    res["all_pass"] = all(res[k]["pass"] is True for k in checks)
    for k in checks:
        short = {m: v for m, v in res[k].items() if m not in ("rows", "per_recording_a", "values_given", "versions")}
        print(f"{k}: {'PASS' if res[k]['pass'] is True else 'NOT PASSED'}  {short}")
    for name, v in res["broken_versions"]["versions"].items():
        print(f"  {name}: {'caught' if v['caught'] else 'NOT CAUGHT'}")
    if a.practice:
        print(f"PRACTICE RUN, the result does not count. All pass: {res['all_pass']}   ({time.time() - t0:.0f} s)")
    else:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res, f, indent=2)
            f.write("\n")
        print(f"ALL PASS: {res['all_pass']}   ({time.time() - t0:.0f} s)")
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

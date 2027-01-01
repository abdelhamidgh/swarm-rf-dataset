"""A3 frequency shift, rerun with the pipeline as it ships (docs/validation/A3_freq_shift.md, section 6).

    python scripts/validate_freq_shift_shipped.py --recordings FOLDER --work FOLDER [--jobs 3]

--recordings  folder searched (with subfolders) for the 12 DroneDetect .dat files
--work        where to make a new temporary folder for the conditioned recordings (about 1 GB each);
              deleted at the end
--jobs        builds run side by side, each in its own process (every build has its own seed, so the
              numbers do not depend on it); each needs several GB of memory

The settings are those of scripts/build_final.py. The pass rules were committed before the run. The
numbers go to docs/validation/A3_freq_shift_shipped_evidence.json. Exit code 0 only when every rule passes.
"""
import argparse
import concurrent.futures
import dataclasses
import json
import multiprocessing
import os
import platform
import shutil
import sys
import tempfile
import time

import numpy as np
import scipy
from scipy.stats import kstest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_final  # noqa: E402
import validate_freq_shift as december  # noqa: E402
from swarmrf import assembly  # noqa: E402
from swarmrf.config import Config  # noqa: E402
from swarmrf.realism import chain as chain_module  # noqa: E402
from swarmrf.realism.params import load_measurements  # noqa: E402
from swarmrf.realism.receiver import with_borrowed_mirror  # noqa: E402

PPM = 20.0
NEW_SEED, SHIPPED_SEED = 20270101, build_final.SEED
SCENARIOS = ("countryside", "city", "open_field")
MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
CONVERTER = os.path.join(ROOT, "configs", "realism", "converter")
LIMIT_HZ, LIMIT_RAD, SHARE, P_MIN = 200.0, 0.05, 0.99, 0.01
MIN_PER_RECORDING, MIN_RECEIVED, MIN_DRAWS, N_BOOT = 30, 100, 20, 2000


# --- measuring one message ----------------------------------------------------------------
def shift_and_phase(x, y, fs, blocks=32):
    """(shift in Hz, start phase) of y against its clean copy x. Uses no logged value."""
    c = np.asarray(y, dtype=np.complex128) * np.conj(x)      # the data cancels; shift + phase stay
    n, nfft = np.arange(len(c)), 4 * 2 ** int(np.ceil(np.log2(len(c))))
    coarse = np.fft.fftfreq(nfft, 1 / fs)[np.argmax(np.abs(np.fft.fft(c, nfft)))]
    c = c * np.exp(-2j * np.pi * coarse * n / fs)
    centre = np.array([p.mean() for p in np.array_split(n, blocks)])
    sums = np.array([p.sum() for p in np.array_split(c, blocks)])
    slope, start = np.polyfit(centre, np.unwrap(np.angle(sums)), 1, w=np.abs(sums))
    return float(coarse + slope * fs / (2 * np.pi)), float(start)


def config(version="base", seed=NEW_SEED, per_recording=0, ppm=PPM):
    """The final build's settings (build_final.version_config) with another seed, pair limit or ppm."""
    cfg = build_final.version_config(version, MEASURED, CONVERTER, "clean", per_recording)
    return dataclasses.replace(cfg, seed=seed, freq_shift_ppm=ppm)


def build(catalog, cfg):
    """assembly.run_batch, unchanged. MessageChain.apply is wrapped only to keep the clean message it
    was given; the pipeline's own on_pair hook hands over each pair's streams, and every message is
    measured there. No example files are written."""
    rows, clean = [], []
    original_apply = chain_module.MessageChain.apply

    def keep_clean_message(self, pkt, src_id, *args, **kwargs):
        add, info = original_apply(self, pkt, src_id, *args, **kwargs)
        clean.append(pkt)
        return add, {**info, "clean_index": len(clean) - 1}

    def measure(pair_id, parts):
        fs, final, before = parts["fs"], parts["final"], parts["background"]
        for r in parts["insertions"]:
            if not r["inserted"]:
                continue
            s, e = r["pkt_start"], r["pkt_end"]
            x = clean[r["clean_index"]]
            alone = final[s:e].astype(np.complex128) - before[s:e]
            hz, phase = shift_and_phase(x, alone, fs)
            band = r.get("overlaps_band")
            rows.append({"pair": pair_id, "background": parts["name_a"], "src": int(r["src_id"]),
                         "logged_hz": float(r["freq_shift_hz"]),
                         "logged_phase": float(r.get("start_phase_rad", 0.0)),
                         "snr_db": float(r["msg_snr_db"]),
                         "burst": bool(parts["mask_a"][s:e].any() or parts["mask_b"][s:e].any()),
                         "band": None if band is None else bool(band),
                         "alone_hz": hz, "alone_phase": phase,
                         "received_hz": float(december.blind_shift(final[s:e], fs)),
                         "received_phase": shift_and_phase(x, final[s:e], fs)[1]})
        clean.clear()

    chain_module.MessageChain.apply = keep_clean_message
    try:
        assembly.run_batch(catalog, cfg, None, on_pair=measure)
    finally:
        chain_module.MessageChain.apply = original_apply
    return rows


# --- the rules ------------------------------------------------------------------------------
def error_stats(err, limit, unit):
    err = np.asarray(err, float)
    return {"messages": int(err.size), f"share_within_{limit:g}_{unit}": float(np.mean(err <= limit)),
            f"median_{unit}": float(np.median(err)), f"p95_{unit}": float(np.percentile(err, 95)),
            f"max_{unit}": float(err.max())}


def hz_error(rows, key):
    return np.array([abs(r[key] - r["logged_hz"]) for r in rows])


def phase_error(rows, key):
    return december.angle_gap([r[key] for r in rows], [r["logged_phase"] for r in rows])


def s1(rows):
    """Shift of every message alone: overall and for every background recording."""
    share = f"share_within_{LIMIT_HZ:g}_hz"
    out = error_stats(hz_error(rows, "alone_hz"), LIMIT_HZ, "hz")
    per, ok = {}, out[share] >= SHARE
    for name in sorted({r["background"] for r in rows}):
        mine = [r for r in rows if r["background"] == name]
        per[name] = error_stats(hz_error(mine, "alone_hz"), LIMIT_HZ, "hz")
        per[name]["judged"] = len(mine) >= MIN_PER_RECORDING
        ok &= per[name][share] >= SHARE or not per[name]["judged"]
    return {"pass": bool(ok), **out, "per_background_recording": per}


def s2(rows):
    """Shift as received: no drone burst and no band signal on the message."""
    used = [r for r in rows if not r["burst"] and r["band"] is False]
    out = {"excluded": {"burst": sum(r["burst"] for r in rows),
                        "band_on": sum(r["band"] is True for r in rows),
                        "band_unknown": sum(r["band"] is None for r in rows)},
           "december_rule_bursts_only_reported": error_stats(
               hz_error([r for r in rows if not r["burst"]], "received_hz"), LIMIT_HZ, "hz")}
    if len(used) < MIN_RECEIVED:
        return {"pass": None, "messages": len(used), **out}
    st = error_stats(hz_error(used, "received_hz"), LIMIT_HZ, "hz")
    return {"pass": bool(st[f"share_within_{LIMIT_HZ:g}_hz"] >= SHARE), **st, **out}


def s3(rows):
    """Start phase of every message alone: against the log, and its spread."""
    st = error_stats(phase_error(rows, "alone_phase"), LIMIT_RAD, "rad")
    ks = kstest(np.mod([r["alone_phase"] for r in rows], 2 * np.pi), "uniform", args=(0, 2 * np.pi))
    return {"pass": bool(st[f"share_within_{LIMIT_RAD:g}_rad"] >= SHARE and ks.pvalue > P_MIN), **st,
            "ks_statistic": float(ks.statistic), "ks_p": float(ks.pvalue)}


def s4(rows):
    """One logged offset per sender, and the spread of the measured offsets."""
    groups = {}
    for r in rows:
        groups.setdefault((r["pair"], r["src"]), []).append(r)
    one = all(len({r["logged_hz"] for r in g}) == 1 for g in groups.values())
    ppm = np.array([np.median([r["alone_hz"] for r in g]) for g in groups.values()]) / (Config().fc_hz * 1e-6)
    ks = kstest(ppm, "uniform", args=(-PPM, 2 * PPM))
    spread = bool(ks.pvalue > P_MIN) if len(ppm) >= MIN_DRAWS else None
    return {"pass": False if (not one or spread is False) else spread, "one_offset_per_sender": one,
            "spread_is_uniform": spread, "offset_draws": len(ppm),
            "offset_ppm_min_max": [float(ppm.min()), float(ppm.max())],
            "ks_statistic": float(ks.statistic), "ks_p": float(ks.pvalue)}


def reported(rows):
    """Not judged: per background recording, 95% block-bootstrap intervals (one block = one sender in
    one pair) and the mean turn of the start phase next to its prediction from the I/Q imbalance."""
    rng, out = np.random.default_rng(2026), {}
    for name in sorted({r["background"] for r in rows}):
        mine = [r for r in rows if r["background"] == name]
        blocks = {}
        for r, hz, ph in zip(mine, hz_error(mine, "alone_hz"), phase_error(mine, "alone_phase")):
            blocks.setdefault((r["pair"], r["src"]), []).append((hz, ph))
        blocks = [np.array(b) for b in blocks.values()]
        boot = np.array([np.median(np.concatenate([blocks[i] for i in rng.integers(len(blocks), size=len(blocks))]),
                                   axis=0) for _ in range(N_BOOT)])
        low, high = np.percentile(boot, [2.5, 97.5], axis=0)
        m = with_borrowed_mirror(load_measurements(MEASURED, name), name,
                                 lambda n: load_measurements(MEASURED, n))
        g, phi = m["q_gain"], np.radians(m["iq_phase_deg"])
        turn = np.angle(np.mean(np.exp(1j * np.array([r["alone_phase"] - r["logged_phase"] for r in mine]))))
        out[name] = {"messages": len(mine), "blocks": len(blocks),
                     "median_error_hz_95": [float(low[0]), float(high[0])],
                     "median_phase_error_rad_95": [float(low[1]), float(high[1])],
                     "mean_phase_turn_rad": float(turn),
                     "predicted_phase_turn_rad": float(np.arctan2(g * np.sin(phi), 1 + g * np.cos(phi)))}
    clear = [r for r in rows if not r["burst"] and r["band"] is False]
    res = {"per_background_recording": out,
           "snr_db_min_median_max": [float(f([r["snr_db"] for r in rows])) for f in (min, np.median, max)]}
    if clear:
        res["start_phase_as_received"] = error_stats(phase_error(clear, "received_phase"), LIMIT_RAD, "rad")
    return res


def judge_base(rows):
    return {"S1": s1(rows), "S2": s2(rows), "S3": s3(rows), "S4": s4(rows), "reported": reported(rows)}


def judge_scenario(rows):
    one = s4(rows)
    return {"S1": s1(rows),
            "S4_one_offset_only": {"pass": one["one_offset_per_sender"], "spread_reported": one},
            "reported": {"S2": s2(rows), "S3": s3(rows), **reported(rows)}}


# --- V4: broken versions (patched here only, never in src) -----------------------------------
def _wrong_frequency(self, src):
    if src not in self._shift:
        self._shift[src] = float(self._sender_rng(src).uniform(-PPM, PPM) * 1e-6 * self.cfg.fs_hz)
    return self._shift[src]


def _new_every_message(self, src):
    return float(self._sender_rng(src).uniform(-PPM, PPM) * 1e-6 * self.cfg.fc_hz)


REAL_APPLY = chain_module.apply_freq_shift
BROKEN = {"a_step_off": dict(ppm=0.0),
          "b_sign_flipped": dict(apply=lambda m, fs, s, p=0.0: REAL_APPLY(m, fs, -s, p)),
          "c_ppm_times_sample_rate": dict(shift=_wrong_frequency),
          "d_new_offset_every_message": dict(shift=_new_every_message),
          "e_start_phase_always_0": dict(phase=lambda self, src: 0.0, rules=("S3",)),
          "f_start_phase_logged_not_applied": dict(apply=lambda m, fs, s, p=0.0: REAL_APPLY(m, fs, s, 0.0),
                                                   rules=("S3",))}


def build_broken(catalog, name):
    b, Chain = BROKEN[name], chain_module.MessageChain
    real_shift, real_phase = Chain.shift_hz, Chain.start_phase
    try:
        chain_module.apply_freq_shift = b.get("apply", REAL_APPLY)
        Chain.shift_hz = b.get("shift", real_shift)
        Chain.start_phase = b.get("phase", real_phase)
        return build(catalog, config(per_recording=2, ppm=b.get("ppm", PPM)))
    finally:
        chain_module.apply_freq_shift = REAL_APPLY
        Chain.shift_hz, Chain.start_phase = real_shift, real_phase


def judge_v4(rows_of):
    rules, out = {"S1": s1, "S3": s3, "S4": s4}, {}
    for name, rows in rows_of.items():
        use = BROKEN[name].get("rules", ("S1", "S4"))
        out[name] = {k: rules[k](rows) for k in use}
        out[name]["caught"] = any(out[name][k]["pass"] is False for k in use)
    return {"pass": all(r["caught"] for r in out.values()), "versions": out}


# --- the run ----------------------------------------------------------------------------------
def run_build(catalog, name):
    """The rows of one build, by its name."""
    if name == "main":
        return build(catalog, config())
    if name in BROKEN:
        return build_broken(catalog, name)
    return build(catalog, config("base" if name == "shipped" else name, SHIPPED_SEED, 2))


def condition(path, name, work):
    """Stage 1 of one recording; returns its catalog row."""
    from swarmrf.conditioning import condition_file
    from swarmrf.io import save_conditioned
    cfg, drone = Config(), december.RECORDINGS[name]
    out = os.path.join(work, f"{name}_conditioned.npz")
    iq, mask, meta = condition_file(path, cfg, drone)
    save_conditioned(out, iq, mask, meta)
    return {"drone_model": drone, "condition": "clean", "source_file": name + ".dat", "conditioned_npz_path": out,
            "fs_hz": cfg.fs_hz, "fc_hz": cfg.fc_hz, "duration_s": len(iq) / cfg.fs_hz,
            "activity_fraction": float(mask.mean())}


def workers(jobs):
    """A fresh process for every task, so its memory is given back."""
    return concurrent.futures.ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("spawn"),
                                                  max_tasks_per_child=1)


def prepare(folder, work, jobs):
    from swarmrf.io import write_catalog
    found = {os.path.splitext(f)[0]: os.path.join(d, f)
             for d, _, files in os.walk(folder) for f in files if f.endswith(".dat")}
    missing = [r for r in december.RECORDINGS if r not in found]
    if missing:
        raise SystemExit(f"recordings not found in --recordings: {missing}")
    with workers(jobs) as pool:
        rows = list(pool.map(condition, [found[n] for n in december.RECORDINGS], december.RECORDINGS,
                             [work] * len(december.RECORDINGS)))
    path = os.path.join(work, "catalog.csv")
    write_catalog(path, rows)                                  # the order of december.RECORDINGS
    return path


def run_all_checks(catalog, jobs=1):
    names, rows = ["main", "shipped", *SCENARIOS, *BROKEN], {}
    with workers(jobs) as pool:
        tasks = {pool.submit(run_build, catalog, n): n for n in names}
        for t in concurrent.futures.as_completed(tasks):
            rows[tasks[t]] = t.result()
            print(f"  built {tasks[t]}: {len(rows[tasks[t]])} messages", flush=True)
    res, passes = {"builds": {}}, {}
    for name in ("main", "shipped", *SCENARIOS):
        judged = (judge_scenario if name in SCENARIOS else judge_base)(rows[name])
        res["builds"][name] = {"pairs": len({r["pair"] for r in rows[name]}), **judged}
        passes.update({f"{name} {k}": v["pass"] for k, v in judged.items() if k != "reported"})
    res["V4"] = judge_v4({n: rows[n] for n in BROKEN})
    passes["V4"] = res["V4"]["pass"]
    pairs = {r["pair"] for r in rows["b_sign_flipped"]}
    same = [r for r in rows["main"] if r["pair"] in pairs]     # same seed, same pairs, nothing broken
    res["V4"]["pairs"] = len(pairs)
    res["V4"]["real_chain_on_the_same_pairs_reported"] = {"S1": s1(same), "S3": s3(same), "S4": s4(same)}
    res["passes"] = passes
    res["all_pass"] = all(p is True for p in passes.values())
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recordings", required=True)
    ap.add_argument("--work", default=tempfile.gettempdir())
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A3_freq_shift_shipped_evidence.json"))
    a = ap.parse_args()
    t0 = time.time()
    head = {"step": "A3 frequency shift, rerun with the shipped pipeline", "commit": december.git("rev-parse", "HEAD"),
            "uncommitted_changes": bool(december.git("status", "--porcelain", "--untracked-files=no")),
            "seeds": {"main_and_V4": NEW_SEED, "shipped_and_scenarios": SHIPPED_SEED},
            "config": {k: v for k, v in config().to_dict().items() if not k.endswith("_dir")},
            "versions": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__},
            "recordings": list(december.RECORDINGS)}
    os.makedirs(a.work, exist_ok=True)
    work = tempfile.mkdtemp(prefix="a3_shipped_", dir=a.work)
    try:
        catalog = prepare(a.recordings, work, a.jobs)
        print(f"  conditioned {len(december.RECORDINGS)} recordings ({time.time() - t0:.0f} s)", flush=True)
        res = run_all_checks(catalog, a.jobs)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({**head, **res, "seconds": round(time.time() - t0)}, f, indent=1)
        f.write("\n")
    for k, v in res["passes"].items():
        print(f"{k}: {'PASS' if v is True else 'NOT PASSED'}")
    print(f"ALL PASS: {res['all_pass']}   ({time.time() - t0:.0f} s)")
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

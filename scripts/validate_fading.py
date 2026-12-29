#!/usr/bin/env python3
"""B3 fading: the frozen validation run (rules: docs/validation/B3_fading.md, section 1).

  python scripts/validate_fading.py --new-recordings FOLDER --used-recordings FOLDER [--jobs 3]

--new-recordings   folder searched (with subfolders) for the FY .dat files not used in Phase A (B3-f)
--used-recordings  the same for the 12 used ones (only to find identical files)
Member 1's own_burst_levels is read from her commit (M1_COMMIT) with git, so that commit must be
fetched. Writes docs/validation/B3_fading_evidence.json. Exit code 0 only when every rule passes.
"""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import types

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from swarmrf import assembly                                                  # noqa: E402
from swarmrf.config import Config                                            # noqa: E402
from swarmrf.protocol.messages import MsgType, make_random_message           # noqa: E402
from swarmrf.realism import MessageChain                                     # noqa: E402
from swarmrf.scenario import ScenarioChannel                                 # noqa: E402
from swarmrf.scenario.fading import rician_gain                              # noqa: E402
from swarmrf.synthesis import _qpsk_shape                                    # noqa: E402

SEED = 20261221
FS = 60e6
N = 10_000
K_SET = (7.0, 10.0, 15.0, 20.0)
K_PRESETS = {"countryside": 15.0, "city": 10.0}
K_RANGE = (7.0, 20.0)
M1_COMMIT = "09cee73"                                   # PR 50: realism.measure.own_burst_levels
LAG_S = (0.1, 0.3)
MAIN_DB = 6.0
CLIP_SHARE, CLIP_MIN = 0.001, 100
MIN_JUMPS, MIN_RECORDINGS = 200, 8


# --- known truth --------------------------------------------------------------------------------
def gains(k_db, rng, n=N):
    """n gains; k_db None = fading off (gain 1)."""
    return np.ones(n, complex) if k_db is None else np.array([rician_gain(k_db, rng) for _ in range(n)])


def measured_k_db(h):
    """K (dB) from the average and the variance of the power (Greenstein, Michelson, Erceg 1999)."""
    p = np.abs(h) ** 2
    g = np.sqrt(max(p.mean() ** 2 - p.var(), 0.0))      # power of the direct part
    rest = p.mean() - g
    return float("inf") if rest <= 1e-12 else float(10 * np.log10(max(g, 1e-300) / rest))


def shape_p_value(h, k_db):
    """Kolmogorov-Smirnov p-value of |h| against the exact Rician distribution of K."""
    from scipy.stats import kstest, rice
    k = 10 ** (k_db / 10)
    return float(kstest(np.abs(h), rice(b=np.sqrt(2 * k), scale=np.sqrt(0.5 / (k + 1))).cdf).pvalue)


def phase_vector(h):
    return float(np.abs(np.mean(h / np.abs(h))))


# --- the real pipeline --------------------------------------------------------------------------
def power_db(x):
    return float(10 * np.log10(np.mean(np.abs(np.asarray(x, np.complex128)) ** 2)))


def chain_errors(seed, n=2000):
    """|logged fade_db - measured power change| of n messages through the chain at 60 MS/s."""
    msgs = []
    for i, mt in enumerate(MsgType):
        bits = make_random_message(mt, random.Random(seed + i), 1, 2, 0).build_on_air_bits()
        cfg = Config()
        msgs.append(_qpsk_shape(np.array([int(b) for b in bits]), cfg.sps, cfg.rrc_beta).astype(np.complex64))

    def run(**kw):
        cfg = Config(msg_power=2.0, freq_shift_ppm=20.0, **kw)
        chain = MessageChain(cfg, FS, rng=np.random.default_rng([seed, 1]),
                             channel=ScenarioChannel(cfg, FS, rng=np.random.default_rng([seed, 2])))
        for i in range(n):
            x, info = chain.apply(msgs[i % len(msgs)], 1 + i % 2, dst_id=2 - i % 2, start=0)
            yield power_db(x), info.get("fade_db")
    return [abs(on - off - f) for (off, _), (on, f) in zip(run(), run(fading="rician", rician_k_db=10.0))]


def demo_builds(catalog, folder, mode, seed):
    """The same build on silent gaps with fading off and on: [(labels, insertion log, stream), ...]."""
    import make_demo_corpus
    out = []
    keep = assembly.cut_and_label_pair
    for name, kw in (("off", {}), ("on", {"fading": "rician", "rician_k_db": 10.0})):
        streams = {}

        def spy(iq, insertions, m1, m2, fs, drones, ex_len, iq_dir, pair_id, *a, **k):
            streams[pair_id] = np.array(iq)
            return keep(iq, insertions, m1, m2, fs, drones, ex_len, iq_dir, pair_id, *a, **k)
        assembly.cut_and_label_pair = spy
        try:
            cfg = Config(fs_hz=make_demo_corpus.FS, sps=2, seed=seed, traffic_mode=mode, freq_shift_ppm=20.0, **kw)
            labels, ins, _ = assembly.run_batch(catalog, cfg, os.path.join(folder, mode + name))
        finally:
            assembly.cut_and_label_pair = keep
        out.append((labels, ins, streams))
    return out


FADE_COLUMNS = ["fade_db", "msg_snr_db", "msg_power"]


def compare_builds(builds):
    (l0, i0, s0), (l1, i1, s1) = builds
    placed0, placed1 = i0[i0["inserted"].astype(bool)], i1[i1["inserted"].astype(bool)]
    err, alone = [], True
    for (_, a), (_, b) in zip(placed0.iterrows(), placed1.iterrows()):
        sl = slice(int(a["pkt_start"]), int(a["pkt_end"]))
        same = placed0[(placed0["source_pair"] == a["source_pair"]) & (placed0["pkt_start"] < sl.stop)
                       & (placed0["pkt_end"] > sl.start)]
        alone &= len(same) == 1
        err.append(abs(power_db(s1[b["source_pair"]][sl]) - power_db(s0[a["source_pair"]][sl]) - b["fade_db"]))
    same_rest = all(x.drop(columns=FADE_COLUMNS, errors="ignore").equals(y.drop(columns=FADE_COLUMNS, errors="ignore"))
                    for x, y in ((l0, l1), (i0, i1)))
    return {"messages": len(placed0), "worst_error_db": float(max(err)), "no_overlaps": bool(alone),
            "same_messages_and_places": bool(same_rest), "gains_all_new": bool(placed1["fade_db"].is_unique)}


# --- B3-f: real bursts --------------------------------------------------------------------------
def m1_burst_levels():
    """Member 1's own_burst_levels at M1_COMMIT."""
    src = subprocess.run(["git", "show", f"{M1_COMMIT}:src/swarmrf/realism/measure.py"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode("utf-8")
    mod = types.ModuleType("swarmrf.realism._measure_m1")
    mod.__package__ = "swarmrf.realism"
    exec(compile(src, f"measure.py@{M1_COMMIT}", "exec"), mod.__dict__)
    return mod.own_burst_levels


def main_group(level_db):
    level_db = np.asarray(level_db, float)
    return np.abs(level_db - np.median(level_db)) <= MAIN_DB


def lagged_jumps(start_s, level_db, lag=LAG_S):
    """|level difference| (dB) of every pair of main-group bursts whose starts are `lag` apart."""
    ok = main_group(level_db)
    t, v = np.asarray(start_s, float)[ok], np.asarray(level_db, float)[ok]
    i, j = np.triu_indices(len(t), 1)
    d = np.abs(t[j] - t[i])
    sel = (d >= lag[0]) & (d <= lag[1])
    return np.abs(v[j] - v[i])[sel]


def our_jumps(k_db, rng, n=100_000, cut=True):
    """Jumps between independent messages, with the same main-group cut."""
    f = 20 * np.log10(np.abs(gains(k_db, rng, n)))
    ok = main_group(f) if cut else np.ones(n, bool)
    return np.abs(f[::2] - f[1::2])[ok[::2] & ok[1::2]]


def p50_p90(x):
    return [float(v) for v in np.percentile(x, [50, 90])]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def clipped_share(raw, mask):
    """Largest share of the samples inside the drone's activity mask that sit on one extreme code
    (I or Q, lowest or highest), when that code occurs at least CLIP_MIN times."""
    out = 0.0
    for v in (raw.real, raw.imag):
        for e in (v.min(), v.max()):
            at = v == e
            if int(at.sum()) >= CLIP_MIN:
                out = max(out, float(at[mask].mean()))
    return out


def new_recording(path, used):
    """One new recording: its lagged main-group jumps, or why it is left out."""
    from swarmrf.conditioning import activity_mask, normalize
    from swarmrf.io import read_iq_dat
    from swarmrf.realism.measure import find_band, floor_details
    t0, cfg = time.time(), Config()
    row = {"recording": os.path.splitext(os.path.basename(path))[0], "sha256": sha256(path)}
    if row["sha256"] in used:
        return {**row, "left_out": "identical to a recording used in Phase A"}
    raw = read_iq_dat(path)
    iq = normalize(raw)
    mask = np.asarray(activity_mask(iq, FS, cfg.activity_win_ms, cfg.activity_k), bool)
    row["clipped_share"] = clipped_share(raw, mask)
    if row["clipped_share"] >= CLIP_SHARE:
        return {**row, "left_out": "clipped"}
    del raw
    bands = find_band(iq, mask, FS)
    floor = floor_details(iq, mask, bands["band_on_mask"], FS, bands["band_checked_mask"])["floor_power"]
    row["floor_power"] = float(floor)
    if not (np.isfinite(floor) and floor > 0):
        return {**row, "left_out": "no valid floor"}
    b = [x for x in m1_burst_levels()(iq, mask, FS, floor)
         if x["trimmed"] and not x["at_edge"] and x["level_db"] is not None]
    level = [x["level_db"] for x in b]
    jumps = lagged_jumps([x["start_s"] for x in b], level) if b else np.zeros(0)
    row.update(bursts=len(b), main_group=int(main_group(level).sum()) if b else 0, jumps=int(len(jumps)))
    if len(jumps) < MIN_JUMPS:
        return {**row, "left_out": "too few jumps"}
    row["p50_db"], row["p90_db"] = p50_p90(jumps)
    row["seconds"] = round(time.time() - t0)
    return row


def dat_files(folder):
    return sorted(os.path.join(d, f) for d, _, files in os.walk(folder) for f in files if f.endswith(".dat"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new-recordings", required=True)
    ap.add_argument("--used-recordings", required=True)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "B3_fading_evidence.json"))
    a = ap.parse_args(argv)
    import make_demo_corpus
    from concurrent.futures import ProcessPoolExecutor

    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    ev = {"commit": git("rev-parse", "--short", "HEAD"),
          "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")), "seed": SEED}
    rng = [np.random.default_rng(s) for s in np.random.SeedSequence(SEED).spawn(3)]

    rows = []
    for k in K_SET:
        h = gains(k, rng[0])
        rows.append({"k_db": k, "measured_k_db": measured_k_db(h), "ks_p": shape_p_value(h, k),
                     "mean_power": float(np.mean(np.abs(h) ** 2)), "phase_vector": phase_vector(h)})
        print(" ", rows[-1], flush=True)
    off_k = measured_k_db(gains(None, rng[0]))
    ev["known_truth"], ev["off_measured_k_db"] = rows, str(off_k)

    err = chain_errors(SEED)
    ev["chain"] = {"messages": len(err), "worst_error_db": max(err)}
    with tempfile.TemporaryDirectory() as d:
        cat = make_demo_corpus.build(os.path.join(d, "corpus"))
        ev["builds"] = {m: compare_builds(demo_builds(cat, d, m, SEED)) for m in ("per_gap", "simulated")}
    print(" ", ev["chain"], ev["builds"], flush=True)

    used_files, new_files = dat_files(a.used_recordings), dat_files(a.new_recordings)
    if len(used_files) != 12 or not new_files:
        raise SystemExit(f"expected the 12 used recordings, found {len(used_files)}; new: {len(new_files)}")
    with ProcessPoolExecutor(a.jobs, max_tasks_per_child=1) as ex:
        used = set(ex.map(sha256, used_files))
        recs = list(ex.map(new_recording, new_files, [used] * len(new_files)))
    for r in recs:
        print(" ", {k: v for k, v in r.items() if k != "sha256"}, flush=True)
    ok = [r for r in recs if "left_out" not in r]
    ours = {("off" if k is None else f"{k:g}"): {"p50_db": p[0], "p90_db": p[1], "no_cut": q}
            for k, p, q in ((k, p50_p90(our_jumps(k, rng[1])), p50_p90(our_jumps(k, rng[2], cut=False)))
                            for k in (0.0, 3.0, 7.0, 10.0, 15.0, 20.0, 25.0, None))}
    ref = {q: [min(r[q] for r in ok), max(r[q] for r in ok)] for q in ("p50_db", "p90_db")} if ok else None

    def inside(name):
        return all(ref[q][0] <= ours[name][q] <= ref[q][1] for q in ref)
    ev.update(new_recordings=recs, real_range=ref, our_jumps=ours,
              inside_range={n: inside(n) for n in ours} if ref else None)
    ev["rules"] = {
        "B3-a": all(abs(r["measured_k_db"] - r["k_db"]) <= 0.5 for r in rows),
        "B3-a2": all(r["ks_p"] >= 0.001 for r in rows),
        "B3-b": all(0.97 <= r["mean_power"] <= 1.03 for r in rows),
        "B3-c": all(r["phase_vector"] < 0.05 for r in rows),
        "B3-d": (max(err) <= 0.05 and all(b["messages"] > 0 and b["no_overlaps"] and b["worst_error_db"] <= 0.05
                                          for b in ev["builds"].values())),
        "B3-e (planned K)": all(K_RANGE[0] <= k <= K_RANGE[1] for k in K_PRESETS.values()),
        "B3-f": (len(ok) >= MIN_RECORDINGS and all(inside(f"{k:g}") for k in K_PRESETS.values())
                 and not inside("25") and not inside("off")),
        "B3-g": not any(abs(off_k - k) <= 0.5 for k in K_SET),
        "B3-h": all(b["same_messages_and_places"] and b["gains_all_new"] for b in ev["builds"].values())}
    ev["verdict"] = "PASS" if all(ev["rules"].values()) else "FAIL"
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(ev, fh, indent=1)
        fh.write("\n")
    print("real range", ref, "ours", ours, "inside", ev["inside_range"])
    print({k: "PASS" if v else "FAIL" for k, v in ev["rules"].items()})
    print("verdict:", ev["verdict"], "| commit", ev["commit"], "| uncommitted:", ev["uncommitted_changes"])
    return 0 if ev["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

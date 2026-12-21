"""A4 addendum check: AIR_0010_00 borrows its mirror from AIR_0010_01 in code
(docs/validation/A4_receiver_flaws.md, section 6; realism.receiver.with_borrowed_mirror).

The real pipeline (assembly.run_batch) on the team's 12 recordings with the Phase A settings of the
whole-dataset check (PR 49), built ONE PAIR AT A TIME, so a pair that stops does not stop the others.
Run it twice, with the code before the change (a checkout of main) and after it, then judge:

  python scripts/check_mirror_borrow.py build --src <main checkout>/src --recordings <folder of .dat> \
         --work <temp folder> --out before.json
  python scripts/check_mirror_borrow.py build --src src --recordings <same> --work <same> --out after.json
  python scripts/check_mirror_borrow.py judge before.json after.json

Both builds share the conditioned recordings in --work (written by the first build). For every pair
the build keeps: whether it finished (or the error), SHA-256 of the final stream (after the 12-bit
rounding) and of the message list, and the flaw values the message chain was given.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEASURED = os.path.join(ROOT, "configs", "realism", "measured")
CONVERTER = os.path.join(ROOT, "configs", "realism", "converter")
BORROWER, DONOR = "AIR_0010_00", "AIR_0010_01"
# the team's 12 recordings: two per drone model (as in scripts/validate_receiver_flaws.py)
RECORDINGS = {"AIR_0010_00": "DJI_Air_2S", "AIR_0010_01": "DJI_Air_2S",
              "DIS_0010_00": "Parrot_Disco", "DIS_0010_01": "Parrot_Disco",
              "INS_0010_02": "DJI_Inspire_2", "INS_0010_03": "DJI_Inspire_2",
              "MIN_0010_00": "DJI_Mavic_Mini", "MIN_0010_01": "DJI_Mavic_Mini",
              "MA1_0010_00": "DJI_Mavic_Pro", "MA1_0010_01": "DJI_Mavic_Pro",
              "MAV_0010_00": "DJI_Mavic_2", "MAV_0010_01": "DJI_Mavic_2"}
# the Phase A settings of configs/whole_dataset_check.yaml (PR 49); everything else at its default
SETTINGS = {"background_mode": "one_real", "snr_mode": "floor", "msg_snr_db": 20.0, "freq_shift_ppm": 20.0,
            "apply_receiver_flaws": True, "adc_bits": 12}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).stdout.strip()


def prepare(rec_dir, work):
    """Condition every recording once (Stage 1) and write the catalog; reused by the second build."""
    from swarmrf.conditioning import condition_file
    from swarmrf.config import Config
    from swarmrf.io import save_conditioned, write_catalog
    path = os.path.join(work, "catalog.csv")
    if os.path.isfile(path):
        return path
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
    write_catalog(path, rows)
    return path


def build(a):
    src = os.path.abspath(a.src)
    sys.path.insert(0, src)
    from swarmrf import assembly
    from swarmrf.config import Config
    from swarmrf.noise_model import recording_model_names
    from swarmrf.io import read_catalog
    if not os.path.abspath(assembly.__file__).startswith(src):
        raise SystemExit(f"swarmrf was imported from {assembly.__file__}, not from --src {src}")
    os.makedirs(a.work, exist_ok=True)
    catalog_path = a.catalog or prepare(a.recordings, a.work)
    names = dict(zip(assembly.recording_ids(read_catalog(catalog_path)),
                     recording_model_names(read_catalog(catalog_path))))
    cfg = Config(**SETTINGS, receiver_flaws_dir=MEASURED, adc_converter_dir=CONVERTER)

    original_select, original_cut, original_chain, original_seed = \
        assembly.select_pairs, assembly.cut_and_label_pair, assembly.MessageChain, assembly.pair_seed
    state = {"k": 0, "n": None}
    pair = {}

    def one_pair(catalog, allow_same):
        full = original_select(catalog, allow_same)
        state["n"] = len(full)
        return full[state["k"]:state["k"] + 1]

    def keep_hashes(iq, insertions, m1, m2, fs, drones, ex_s, iq_dir, pair_id, cfg, **_):
        pair["stream_sha256"] = sha(np.ascontiguousarray(iq).tobytes())
        pair["messages_sha256"] = sha(json.dumps(insertions, sort_keys=True, default=str).encode())
        pair["n_messages"] = sum(bool(r.get("inserted")) for r in insertions)
        return [{"id": pair_id}]

    def note_pair(pair_id, seed):
        pair["pair_id"] = pair_id
        return original_seed(pair_id, seed)

    class KeepFlaws(original_chain):
        def __init__(self, *args, flaws=None, **kw):
            pair["flaws_given"] = None if flaws is None else {
                "q_gain": flaws.get("q_gain"), "iq_phase_deg": flaws.get("iq_phase_deg"),
                "image_rejection_db": flaws.get("image_rejection_db"), "floor_power": flaws.get("floor_power"),
                "filter_shape_sha256": sha(json.dumps([flaws.get("filter_shape_mhz"),
                                                       flaws.get("filter_shape_db")]).encode()),
                "mirror_borrowed_from": flaws.get("mirror_borrowed_from")}
            super().__init__(*args, flaws=flaws, **kw)

    assembly.select_pairs, assembly.cut_and_label_pair, assembly.MessageChain, assembly.pair_seed = \
        one_pair, keep_hashes, KeepFlaws, note_pair
    pairs = {}
    try:
        while state["n"] is None or state["k"] < state["n"]:
            pair.clear()
            try:
                assembly.run_batch(catalog_path, cfg, os.path.join(a.work, "unused_iq"))
                pair["finished"] = True
            except ValueError as e:                     # a stop of the pipeline (e.g. a null mirror)
                pair["finished"], pair["error"] = False, str(e)
            if state["n"] == 0:
                break
            pair_id = pair.pop("pair_id", None) or f"pair_{state['k']}"
            pairs[pair_id] = dict(pair)
            print(f"  [{state['k'] + 1}/{state['n']}] {pair_id}: "
                  f"{'finished' if pair['finished'] else 'STOPPED: ' + pair['error']}", flush=True)
            state["k"] += 1
    finally:
        assembly.select_pairs, assembly.cut_and_label_pair, assembly.MessageChain, assembly.pair_seed = \
            original_select, original_cut, original_chain, original_seed
    res = {"src": src, "commit": git(src, "rev-parse", "HEAD"),
           "src_uncommitted_changes": bool(git(src, "status", "--porcelain", "--untracked-files=no", "--", ".")),
           "settings": {**SETTINGS, "seed": cfg.seed}, "recordings": names, "pairs": pairs}
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=2)
        f.write("\n")
    print(f"{len(pairs)} pairs -> {a.out}")


def judge(a):
    before, after = (json.load(open(p, encoding="utf-8")) for p in (a.before, a.after))
    donor = json.load(open(os.path.join(MEASURED, DONOR + ".json"), encoding="utf-8"))
    own = json.load(open(os.path.join(MEASURED, BORROWER + ".json"), encoding="utf-8"))
    own_shape = sha(json.dumps([own.get("filter_shape_mhz"), own.get("filter_shape_db")]).encode())
    names = after["recordings"]
    same_pairs = set(before["pairs"]) == set(after["pairs"])
    r3, r4 = {}, {}
    for pid in sorted(set(before["pairs"]) & set(after["pairs"])):
        b, f = before["pairs"][pid], after["pairs"][pid]
        if names[pid.split("__")[0]] == BORROWER:
            g = f.get("flaws_given") or {}
            r4[pid] = {
                "stops_before_naming_q_gain": (not b["finished"]) and "q_gain" in b.get("error", ""),
                "finishes_after": f["finished"],
                "donor_mirror_given": (g.get("q_gain"), g.get("iq_phase_deg")) == (donor["q_gain"],
                                                                                   donor["iq_phase_deg"]),
                "own_floor_and_filter_kept": g.get("floor_power") == own["floor_power"]
                and g.get("filter_shape_sha256") == own_shape,
                "marked_borrowed": g.get("mirror_borrowed_from") == DONOR}
        else:
            r3[pid] = {"finished_both": b["finished"] and f["finished"],
                       "same_stream": b.get("stream_sha256") == f.get("stream_sha256"),
                       "same_messages": b.get("messages_sha256") == f.get("messages_sha256"),
                       "same_flaws_given": b.get("flaws_given") == f.get("flaws_given")}
    res = {"before": {k: before[k] for k in ("commit", "src_uncommitted_changes")},
           "after": {k: after[k] for k in ("commit", "src_uncommitted_changes")},
           "settings": after["settings"], "n_pairs": len(after["pairs"]), "same_pair_list": same_pairs,
           "R3_other_pairs_bit_identical": {"pass": same_pairs and bool(r3) and all(all(v.values()) for v in r3.values()),
                                            "n": len(r3), "pairs": r3},
           "R4_borrower_pairs": {"pass": same_pairs and bool(r4) and all(all(v.values()) for v in r4.values()),
                                 "n": len(r4), "pairs": r4},
           "plausibility_not_a_rule": {
               "borrowed_image_rejection_db": donor["image_rejection_db"],
               "own_noise_image_rejection_db": own.get("image_rejection_db_noise"),
               "own_noise_ci": own.get("image_rejection_db_noise_ci"),
               "own_wide_bursts_image_rejection_db": own.get("image_rejection_db_wide")}}
    res["all_pass"] = res["R3_other_pairs_bit_identical"]["pass"] and res["R4_borrower_pairs"]["pass"]
    for k in ("R3_other_pairs_bit_identical", "R4_borrower_pairs"):
        print(f"{k}: {'PASS' if res[k]['pass'] else 'NOT PASSED'} ({res[k]['n']} pairs)")
        for pid, v in res[k]["pairs"].items():
            if not all(v.values()):
                print(f"   {pid}: {v}")
    print(f"ALL PASS: {res['all_pass']}")
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res, f, indent=2)
            f.write("\n")
    return 0 if res["all_pass"] else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--src", required=True, help="the src folder of the code to build with")
    b.add_argument("--recordings", help="folder holding the 12 .dat files (conditioned into --work)")
    b.add_argument("--catalog", help="instead of --recordings: a catalog of already conditioned recordings")
    b.add_argument("--work", required=True)
    b.add_argument("--out", required=True)
    j = sub.add_parser("judge")
    j.add_argument("before")
    j.add_argument("after")
    j.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "A4_mirror_borrow_evidence.json"))
    a = ap.parse_args()
    return build(a) if a.cmd == "build" else judge(a)


if __name__ == "__main__":
    sys.exit(main())

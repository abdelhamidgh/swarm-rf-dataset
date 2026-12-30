#!/usr/bin/env python3
"""Whole-dataset shortcut checks, v3: on a dataset built by build_final.py (Member 1, validated by Member 4).

v2 (`check_whole_dataset_v2.py`, report `whole_dataset_shortcuts_v2.md`) checked the dataset the pipeline builds
from the 12 recordings with the Phase A settings. v3 runs the SAME checks, with the SAME code and the SAME pass
rules, on a version of the final dataset (FINAL_DATASET_PLAN.md section 7, "Shortcut checks"):

  - the config is the build's own, read from <build>/<version>/metadata.json (written by the pipeline), so it
    cannot differ from the build (Phase B layers, seed, pairs per recording, measurement files included);
  - the catalog is the build's own (<build>/catalog.csv);
  - one rule is added: the examples checked are the examples built. For every pair, the labels the check's
    build gives must equal the pair's rows of <build>/<version>/labels.csv (the pipeline is deterministic:
    the build's audit replays it). If they differ, the run stops before judging anything.

One rule changes, V4a (visible messages are found): it is measured on the same pairs rebuilt with every message at
20 dB and the channel layers off (B1, B2, B3, B4, B8), as in v2, so the control tests the features and not the
scenario. The as-built V4a is still reported. This change was prompted by a practice run on a test build (countryside,
median message SNR 12.5 dB: V4a 0.647, FAIL) and is written down before the official run. Nothing else changes; W2b
keeps v2's rule (v2 FAILED it: messages start after a burst ends; the team's decision on #49 is open).

The extra test sets (<version>_extra_test) are built from their own catalog (catalog_extra_test.csv); it is used for
them.

Two steps, so the rules are fixed before the run (from src):
  python ../scripts/check_whole_dataset_v3.py --write-rules                                  commit the file
  python ../scripts/check_whole_dataset_v3.py --build <build folder> --version countryside --dry-run
  python ../scripts/check_whole_dataset_v3.py --build <build folder> --version countryside --label "..."
--out writes the report (and reads its rules) elsewhere, e.g. for a practice run on a test build.
No folder paths are written into the report or the evidence.
"""
import argparse
import io
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import check_whole_dataset as cw                                         # noqa: E402
import check_whole_dataset_v2 as v2                                      # noqa: E402
from swarmrf.config import Config                                       # noqa: E402
from swarmrf.realism import gates                                       # noqa: E402
from swarmrf.realism.measure import json_ready                          # noqa: E402

STEP = "whole_dataset_shortcuts_v3"
TITLE = "Whole-dataset shortcut checks v3: on the final dataset (Member 1)"
SEED = v2.SEED                  # the checks' own random numbers (classifiers, shuffles, windows), as v2
LABEL_COLS = ["id", "source_pair", "start_sample", "end_sample", "interdrone_present", "num_packets",
              "interdrone_msg_types", "interdrone_links", "msg_snr_db", "distance_m", "shadow_db", "fade_db",
              "rec_a", "rec_b", "split"]

SAME_AS_BUILD = {
    "check": "The examples checked are the examples built",
    "metric": "per pair, the check's own build (same catalog, config and seed as the dataset, read from its "
              "metadata.json) vs the pair's rows of the dataset's labels.csv: " + ", ".join(LABEL_COLS),
    "rule": "identical in every pair, and the same pairs; otherwise the run stops before judging"}
V4A_20 = {
    "check": "V4a visible messages found (20 dB)",
    "metric": "W1's features of the final stream of the same pairs rebuilt with every message at msg_snr_db 20 and the "
              "channel layers off (B1, B2, B3, B4, B8; everything else as built), plain AUC; the as-built V4a is reported",
    "rule": "found: the 95% interval's low end above 0.5 + W1's delta"}
V4A_20_OFF = {"distance_model": "off", "shadow_sigma_db": 0.0, "fading": "off", "echoes": "off", "loss_model": "off",
              "msg_snr_db": 20.0}
RULES = [V4A_20 if r["check"] == "V4a visible messages found" else r for r in v2.RULES] + [SAME_AS_BUILD]


def _norm(v):
    return tuple(_norm(x) for x in v) if isinstance(v, (list, tuple)) else v


def build_config(meta_config):
    """The pipeline Config from the dict a build wrote into metadata.json; stops if it does not round-trip."""
    cfg = Config(**meta_config)
    back = cfg.to_dict()
    bad = [k for k in meta_config if _norm(back.get(k)) != _norm(meta_config[k])]
    if bad or set(back) != set(meta_config):
        raise SystemExit("the build's config does not round-trip through Config: "
                         + ", ".join(sorted(set(bad) | (set(back) ^ set(meta_config)))))
    return cfg


def _as_csv(df):
    """Rows as the build writes them (labels.to_csv) and reads back, so both sides compare alike."""
    return pd.read_csv(io.StringIO(df.to_csv(index=False)))


def same_rows(rows, built, cols=LABEL_COLS):
    """None when `rows` (the check's, one pair) equal `built` (the dataset's rows of that pair), else a reason."""
    mine = _as_csv(pd.DataFrame(rows))
    theirs = _as_csv(built)
    missing = [c for c in cols if c not in mine.columns or c not in theirs.columns]
    if missing:
        return "columns missing: " + ", ".join(missing)
    if len(mine) != len(theirs):
        return f"{len(mine)} examples vs {len(theirs)} in labels.csv"
    a = mine[cols].sort_values("id").reset_index(drop=True).astype(str)
    b = theirs[cols].sort_values("id").reset_index(drop=True).astype(str)
    diff = (a != b)
    if diff.values.any():
        col = diff.any().idxmax()
        i = int(diff[col].values.argmax())
        return f"{col} differs, e.g. example {a.loc[i, 'id']}: {a.loc[i, col]} vs {b.loc[i, col]}"
    return None


class SameAsBuild:
    """Wraps the v2 collector: compares each pair's rows with labels.csv first, then collects its features."""

    def __init__(self, collector, labels):
        self.col, self.labels = collector, labels
        self.pairs, self.problems = [], []

    def __call__(self, pair_id, parts):
        built = self.labels[self.labels["source_pair"] == pair_id]
        why = "not in labels.csv" if built.empty else same_rows(parts["rows"], built)
        self.pairs.append(pair_id)
        if why:
            self.problems.append(f"{pair_id}: {why}")
            raise SystemExit(f"STOP: the examples checked are not the examples built ({pair_id}: {why}); "
                             "nothing judged")
        self.col(pair_id, parts)

    def all_pairs_seen(self):
        missing = sorted(set(self.labels["source_pair"]) - set(self.pairs))
        return missing


def visible_config(meta_config):
    """The build's config with every message at 20 dB and the channel layers off (V4a's control)."""
    return Config(**{**meta_config, **V4A_20_OFF})


class Visible20:
    """W1's features of the final stream, per example, for V4a at 20 dB; the examples must be the dataset's."""

    def __init__(self, cfg, labels):
        self.base, self.labels = cw.Collector(cfg), labels
        self.X, self.y, self.group = [], [], []

    def __call__(self, pair_id, parts):
        built = self.labels[self.labels["source_pair"] == pair_id]
        mine = sorted((str(r["id"]), int(r["start_sample"]), int(r["end_sample"])) for r in parts["rows"])
        theirs = sorted(zip(built["id"].astype(str), built["start_sample"].astype(int), built["end_sample"].astype(int)))
        if mine != theirs:
            raise SystemExit(f"STOP: V4a at 20 dB cut other examples than the dataset in {pair_id}; nothing judged")
        fs = float(parts["fs"])
        floor, fin = self.base._floor(parts["name_a"]), parts["final"]
        for r in parts["rows"]:
            s, e = int(r["start_sample"]), int(r["end_sample"])
            self.X.append(cw.iq_features(fin[s:e], fs, floor))
            self.y.append(bool(r["interdrone_present"]))
            self.group.append(pair_id)


def load_build(build, version):
    """(catalog path, metadata dict, labels, build_summary dict) of one version of a build_final.py output."""
    vdir = os.path.join(build, version)
    catalog = os.path.join(build, "catalog_extra_test.csv" if version.endswith("_extra_test") else "catalog.csv")
    for p in (catalog, os.path.join(vdir, "metadata.json"),
              os.path.join(vdir, "labels.csv")):
        if not os.path.isfile(p):
            raise SystemExit(f"not found in the build folder: {os.path.relpath(p, build)}")
    with open(os.path.join(vdir, "metadata.json"), encoding="utf-8") as f:
        meta = json.load(f)
    summary = {}
    sp = os.path.join(build, "build_summary.json")
    if os.path.isfile(sp):
        with open(sp, encoding="utf-8") as f:
            summary = json.load(f)
    return catalog, meta, pd.read_csv(os.path.join(vdir, "labels.csv")), summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--build", help="output folder of build_final.py")
    ap.add_argument("--version", default="countryside",
                    help="base, countryside, city or open_field, or one of them + _extra_test")
    ap.add_argument("--label", default="", help="what this build is, for the report (e.g. 'test build')")
    ap.add_argument("--dry-run", action="store_true", help="ONE pair: built, compared with labels.csv, not judged")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=None, help="report file (default docs/validation/<step>.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run with --build.")
        return None
    if not a.build:
        raise SystemExit("--build <output folder of build_final.py> is needed")
    if not a.dry_run:
        fp, _ = gates._read_rules_file(gates._report_path(STEP, a.out))
        if fp is None or fp != gates.rules_fingerprint(RULES):
            raise SystemExit("no committed rules for this check (or they differ): run --write-rules, commit "
                             "the file, then run again")
    build = os.path.abspath(a.build)
    catalog, meta, labels, summary = load_build(build, a.version)
    cfg = build_config(meta["config"])
    if cfg.background_mode != "one_real" or not cfg.adc_bits or not cfg.receiver_flaws_dir:
        raise SystemExit("the checks need background_mode one_real, adc_bits and receiver_flaws_dir")
    if cfg.traffic_mode != "simulated":
        raise SystemExit("the checks place messages by time: the build needs traffic_mode simulated")
    from swarmrf.assembly import run_batch
    if a.dry_run:
        col = v2.Collector2(cfg, a.seed, log=lambda m: print(m.split(", W2a")[0]))
        wrap = SameAsBuild(col, labels)
        t0 = time.time()
        run_batch(catalog, cfg, None, max_pairs=1, on_pair=wrap)
        y = np.array(col.y, bool)
        t1 = time.time()
        vis = Visible20(visible_config(meta["config"]), labels)
        run_batch(catalog, visible_config(meta["config"]), None, max_pairs=1, on_pair=vis)
        print(f"Dry run: 1 pair built in {t1 - t0:.0f} s; its {len(y)} examples equal labels.csv; "
              f"{int(y.sum())} hold a message, {len(col.win_y) // 2} matched window pairs. The same pair at 20 dB "
              f"({time.time() - t1:.0f} s): the same examples, {int(np.sum(vis.y))} with a message. Nothing judged.")
        return None
    col = v2.Collector2(cfg, a.seed)
    wrap = SameAsBuild(col, labels)
    t0 = time.time()
    run_batch(catalog, cfg, None, on_pair=wrap)
    missing = wrap.all_pairs_seen()
    if missing:
        raise SystemExit(f"STOP: {len(missing)} pair(s) of labels.csv were not built by the check "
                         f"({', '.join(missing[:3])}); nothing judged")
    print(f"Build and features: {time.time() - t0:.0f} s; all {len(wrap.pairs)} pairs equal labels.csv.")
    t1 = time.time()
    vis20 = Visible20(visible_config(meta["config"]), labels)
    run_batch(catalog, visible_config(meta["config"]), None, on_pair=vis20)
    print(f"V4a at 20 dB: {len(set(vis20.group))} pairs rebuilt, {int(np.sum(vis20.y))} examples with a message "
          f"({time.time() - t1:.0f} s). Judging ...")
    rows, ev = v2.judge(col, a.seed)
    for r in rows:                      # the as-built V4a: reported only (its rule is V4a at 20 dB, below)
        if r["check"] == "V4a visible messages found":
            r.update({"check": "V4a as built", "result": "reported", "expected": "reported", "margin": "",
                      "note": r["note"] + " (reported; the judged control is V4a at 20 dB)"})
    d1 = ev["W1"]["delta"]
    v20 = cw.assess(np.array(vis20.X), np.array(vis20.y, bool), np.array(vis20.group), a.seed, None, 0, cw.N_BOOT)
    ev["V4a_visible_20db"] = v20
    rows.append({"check": V4A_20["check"], "recording": f"{len(set(vis20.group))} pairs", "value": v20["auc"],
                 "interval": v20["interval"], "margin": f"0.5 +- {d1:.3f}",
                 "result": "PASS" if cw.caught(v20, d1) else "FAIL",
                 "note": f"{int(np.sum(vis20.y))} examples with a message at 20 dB, channel layers off"})
    rows.append({"check": SAME_AS_BUILD["check"], "recording": f"{len(wrap.pairs)} pairs",
                 "value": f"{len(labels)} examples identical", "interval": "", "margin": "identical",
                 "result": "PASS", "note": "columns: " + ", ".join(LABEL_COLS)})
    what = a.label or "a build of the final dataset"
    data = (f"{what}: version {a.version} built by build_final.py at commit {summary.get('commit', '?')}"
            f"{' (with uncommitted changes)' if summary.get('uncommitted_changes') else ''}, dataset seed "
            f"{cfg.seed}, {cfg.max_pairs_per_recording} pair(s) per recording, scenario {cfg.scenario or 'none'}. "
            f"The check rebuilt it in memory (assembly.run_batch, same catalog and config, no files written) and "
            f"found every example equal to labels.csv: {ev['n_pairs']} pairs, {ev['n_examples']} examples of "
            f"{cfg.example_ms:g} ms, {ev['n_with_message']} holding a message.")
    w1, gg = ev["W1"], ev["G"]
    effect = (f"W1 {w1['auc']:.3f} quiet-matched, {w1['auc_plain']:.3f} plain; G {gg['g']:+.3f}; gap structure "
              f"alone {ev['gap_structure_alone']['auc']:.3f}; W2b {ev['W2b']['auc']:.3f}; W3 {ev['W3']['auc']:.3f}; "
              f"planted {cw.PLANT_DB} dB {ev['V1_plant']['auc']:.3f} (G {ev['V1_plant_G']['g']:+.3f}); visible "
              f"{ev['V4a_visible']['auc']:.3f} as built, {ev['V4a_visible_20db']['auc']:.3f} at 20 dB; rounding off {ev['V4b_unrounded']['auc']:.3f}; rounding without "
              f"the code table {ev['V4c_plain_round']['auc']:.3f}.")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "effect_sizes": effect, "seed": a.seed,
        "config": f"the build's own (metadata.json of {a.version}; dataset seed {cfg.seed})",
        "measured": [f"version {a.version} of the dataset, exactly as built (checked example by example)"],
        "assumed": ["a gradient-boosted classifier on these features stands for 'a model'; a stronger model "
                    "(e.g. a network on the raw IQ) could find what these features miss"],
        "notes": ("v3 of whole_dataset_shortcuts: v2's checks and code on the final dataset, plus the check that the "
                  "examples are the dataset's. One rule changed: V4a is judged with every message at 20 dB and the "
                  "channel layers off (as v2's data), prompted by a practice run on a test build (countryside, median "
                  "message SNR 12.5 dB, V4a 0.647 FAIL) and written down before this run. W2b failed in v2 (messages start after a burst "
                  "ends, see whole_dataset_w2b_diagnosis.md); the team's decision on #49 is open. Pairs share "
                  "recordings: see the rows grouped by recording A."),
        "fix": "find which feature carries it (as whole_dataset_w1_diagnosis.md) before changing anything"}, a.out)
    ev.update({"version": a.version, "build_commit": summary.get("commit"), "label": what,
               "pairs_equal_labels": len(wrap.pairs)})
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])),
                           os.path.splitext(os.path.basename(res["path"]))[0] + "_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


if __name__ == "__main__":
    main()

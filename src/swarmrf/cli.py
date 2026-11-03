"""swarmrf command-line interface — one entry point for every stage.

    swarmrf condition --dat FILE --drone NAME --out X.npz
    swarmrf overlay    --a A.npz --b B.npz --out combined.npz
    swarmrf build      --catalog corpus_catalog.csv --outdir dataset_final
    swarmrf demo       --outdir demo_out          # build a tiny corpus + run build
"""
import argparse
import json
import os

import numpy as np

from .config import Config
from . import io as sio


def _load_cfg(args):
    cfg = Config.from_yaml(args.config) if getattr(args, "config", None) else Config()
    for k in ("seed", "insert_prob", "example_ms"):
        v = getattr(args, k, None)
        if v is not None:
            setattr(cfg, k, v)
    return cfg


def cmd_condition(args):
    from .conditioning import condition_file
    cfg = _load_cfg(args)
    iq, mask, meta = condition_file(args.dat, cfg, args.drone)
    sio.save_conditioned(args.out, iq, mask, meta)
    print(f"conditioned {args.drone}: talking {100*mask.mean():.1f}% -> {args.out}")


def cmd_overlay(args):
    from .overlay import tdma_overlay
    cfg = _load_cfg(args)
    iq1, m1, meta1 = sio.load_conditioned(args.a)
    iq2, m2, meta2 = sio.load_conditioned(args.b)
    combined, slot_map, gap_list, meta = tdma_overlay(iq1, m1, meta1, iq2, m2, meta2, cfg)
    sio.save_combined(args.out, combined, slot_map, gap_list, meta)
    print(f"overlay: {len(slot_map)} slots, {len(gap_list)} gaps -> {args.out}")


def _run_build(cfg, catalog, outdir, max_pairs=0):
    from .assembly import run_batch
    from .validation import validate, write_data_card
    os.makedirs(outdir, exist_ok=True)
    iq_dir = os.path.join(outdir, "iq")
    labels, insertions, fs = run_batch(catalog, cfg, iq_dir, max_pairs=max_pairs)
    if labels is None:
        print("No examples produced — check the catalog and npz paths.")
        return
    labels.to_csv(os.path.join(outdir, "labels.csv"), index=False)
    insertions.to_csv(os.path.join(outdir, "insertion_log.csv"), index=False)
    with open(os.path.join(outdir, "metadata.json"), "w") as f:
        json.dump({"fs_hz": int(fs), "n_examples": int(len(labels)),
                   "n_source_pairs": int(labels["source_pair"].nunique()),
                   "n_recordings": int(len(set(labels["rec_a"]) | set(labels["rec_b"]))),
                   "split_by": "recording", "config": cfg.to_dict()}, f, indent=2)
    report, acc = validate(labels, iq_dir, fs, outdir, cfg)
    write_data_card(outdir, labels, insertions, fs, cfg)
    np_pairs = labels["source_pair"].nunique()
    print(f"\nDone: {len(labels)} examples from {np_pairs} pair(s) -> {outdir}")
    print("  labels.csv, insertion_log.csv, metadata.json, DATA_CARD.md, validation_report.md")
    n_recs = len(set(labels["rec_a"]) | set(labels["rec_b"]))
    if n_recs < 4:
        print(f"  [NOTE] only {n_recs} recording(s): need >= 4 for a held-out test "
              f"(>= 6 for train/val/test). See validation_report.md.")


def cmd_build(args):
    _run_build(_load_cfg(args), args.catalog, args.outdir, args.max_pairs)


# The demo corpus is 2 MS/s (real data: 60 MS/s). With sps=2 a message lasts
# ~0.6 ms, so it fits in a 2 ms message slot like real messages (~0.2 ms) do.
DEMO_SPS = 2


def cmd_demo(args):
    import runpy
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    demo_script = os.path.join(here, "scripts", "make_demo_corpus.py")
    ns = runpy.run_path(demo_script, run_name="__main__")
    catalog = ns["CATALOG_PATH"]
    print(f"demo corpus at {catalog}; running build ...")
    cfg = _load_cfg(args)
    cfg.fs_hz = ns["FS"]
    cfg.sps = DEMO_SPS
    _run_build(cfg, catalog, args.outdir)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="swarmrf",
                                 description="Simulated multi-drone RF dataset generator")
    ap.add_argument("--config", help="optional YAML overriding configs/default.yaml")
    ap.add_argument("--seed", type=int)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("condition", help="Stage 1: clean one recording")
    c.add_argument("--dat", required=True); c.add_argument("--drone", required=True)
    c.add_argument("--out", required=True); c.set_defaults(func=cmd_condition)

    o = sub.add_parser("overlay", help="Stage 2: TDMA overlay of two conditioned files")
    o.add_argument("--a", required=True); o.add_argument("--b", required=True)
    o.add_argument("--out", required=True); o.set_defaults(func=cmd_overlay)

    b = sub.add_parser("build", help="Stages 4-6: batch build + validate the dataset")
    b.add_argument("--catalog", required=True); b.add_argument("--outdir", required=True)
    b.add_argument("--insert-prob", type=float, dest="insert_prob")
    b.add_argument("--example-ms", type=float, dest="example_ms")
    b.add_argument("--max-pairs", type=int, default=0)
    b.set_defaults(func=cmd_build)

    d = sub.add_parser("demo", help="build a tiny stand-in corpus and run the full build")
    d.add_argument("--outdir", required=True)
    d.set_defaults(func=cmd_demo)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

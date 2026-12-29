"""Audit a built dataset against replayed source recordings and insertion log.

Run without -O (assertions are validation checks). No source data is modified.
"""
import argparse
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import numpy as np
import pandas as pd
from swarmrf.config import Config
from swarmrf.io import load_conditioned, read_catalog
from swarmrf.overlay import overlap_overlay
from swarmrf.synthesis import synthesize_and_insert
from swarmrf.assembly import recording_ids, pair_seed
from swarmrf.assembly import background_mode_of, build_background
from swarmrf.assembly import load_measurements, recording_model_names
from swarmrf.assembly import MessageChain, pair_floor_power
from swarmrf.clean_checks import check_insertions, check_labels, channel_statistics, runs



def audit_advanced(catalog_path, outdir, metadata, cfg):
    """Check deterministic replay of advanced Phase A configurations."""
    from tempfile import TemporaryDirectory
    from swarmrf.assembly import run_batch

    outdir = Path(outdir)
    (outdir / "clean_checks.json").unlink(missing_ok=True)

    if not __debug__:
        raise RuntimeError("Audit requires Python without -O")

    labels = pd.read_csv(outdir / "labels.csv", keep_default_na=False)
    logs = pd.read_csv(outdir / "insertion_log.csv", keep_default_na=False)

    assert len(labels) == metadata["n_examples"], "example count mismatch"
    assert labels.id.is_unique, "duplicate example IDs"
    assert labels.source_pair.nunique() == metadata["n_source_pairs"]
    assert len(labels) > 0, "empty dataset"

    with TemporaryDirectory(prefix="swarmrf_audit_") as tmp:
        replay_dir = Path(tmp)
        expected_labels, expected_logs, fs = run_batch(
            catalog_path, cfg, str(replay_dir),
            max_pairs=metadata["n_source_pairs"])

        assert expected_labels is not None, "empty replay"
        assert fs == metadata["fs_hz"], "sample rate mismatch"

        for name, actual, expected in [
            ("labels", labels, expected_labels),
            ("insertion_log", logs, expected_logs),
        ]:
            csv_path = replay_dir / (name + ".csv")
            expected.to_csv(csv_path, index=False)
            expected = pd.read_csv(csv_path, keep_default_na=False)
            pd.testing.assert_frame_equal(actual, expected)

        expected_files = {str(i) + ".npy" for i in labels.id}
        actual_files = {p.name for p in (outdir / "iq").glob("*.npy")}
        assert actual_files == expected_files, "IQ file set mismatch"

        for name in sorted(expected_files):
            actual = np.load(outdir / "iq" / name, allow_pickle=False)
            expected = np.load(replay_dir / name, allow_pickle=False)
            assert actual.dtype == expected.dtype, "IQ dtype mismatch"
            assert np.isfinite(actual).all(), "non-finite IQ"
            assert np.array_equal(actual, expected), f"saved IQ mismatch: {name}"

    result = {
        "status": "PASS",
        "pairs": metadata["n_source_pairs"],
        "examples": len(labels),
        "scope": "Advanced dataset deterministic replay",
        "limitation": "Replay consistency, not independent physical validation"
    }
    (outdir / "clean_checks.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")
    print(f"PASS: {len(labels)} examples (advanced replay)")
    return result


def audit(catalog_path, outdir):
    outdir = Path(outdir)
    # Never leave an old PASS result behind after a failed rerun.
    (outdir / "clean_checks.json").unlink(missing_ok=True)
    metadata = json.loads((outdir / "metadata.json").read_text(encoding="utf-8"))
    cfg = Config(**metadata["config"])
    if not __debug__:
        raise RuntimeError("Audit requires Python without -O")

    from swarmrf.scenario.channel import channel_active

    if (cfg.adc_bits or cfg.noise_type != "none"
            or cfg.traffic_mode == "simulated"
            or channel_active(cfg)
            or cfg.extra_noise_db
            or cfg.background_condition):
        return audit_advanced(catalog_path, outdir, metadata, cfg)

    labels = pd.read_csv(outdir / "labels.csv", keep_default_na=False)
    logs = pd.read_csv(outdir / "insertion_log.csv", keep_default_na=False)
    catalog = read_catalog(catalog_path).reset_index(drop=True)
    catalog["recording_id"] = recording_ids(catalog)
    assert len(labels) == metadata["n_examples"]
    assert labels.id.is_unique, "duplicate example IDs"
    summaries, seen_pairs, total_inserted = [], set(), 0
    for i,j in itertools.combinations(range(len(catalog)),2):
        ra,rb = catalog.iloc[i],catalog.iloc[j]
        pair = f"{ra.recording_id}__{rb.recording_id}"
        subset = labels[labels.source_pair == pair]
        if subset.empty:
            continue
        seen_pairs.add(pair)
        x,a,ma = load_conditioned(ra.conditioned_npz_path)
        y,b,mb = load_conditioned(rb.conditioned_npz_path)
        # Replay EXACTLY what assembly.run_batch does for one pair (free overlap, no turns).
        before,gaps,meta = overlap_overlay(x,a,ma,y,b,mb,cfg)
        mode = background_mode_of(cfg)
        model_names = recording_model_names(catalog)
        meas_a = meas_b = None

        if cfg.receiver_flaws_dir:
            meas_a = load_measurements(
                cfg.receiver_flaws_dir, model_names[i])
            meas_b = load_measurements(
                cfg.receiver_flaws_dir, model_names[j])

        before = build_background(
            x, y, a, b, mode, zeroed=before,
            floor_x=meas_a and meas_a["floor_power"],
            floor_y=meas_b and meas_b["floor_power"])
        fs = meta["fs_hz"]
        assert fs == metadata["fs_hz"], "saved sample rate mismatch"
        seed = pair_seed(pair, cfg.seed)
        chain = MessageChain(
            cfg, fs,
            rng=np.random.default_rng([seed, 2]),
            floor_power=pair_floor_power(mode, meas_a, meas_b),
            flaws=meas_a)
        after,expected_log = synthesize_and_insert(
            before, gaps, cfg,
            np.random.default_rng(seed), fs, chain=chain)
        aa,bb = np.asarray(a[:len(before)],bool),np.asarray(b[:len(before)],bool)
        # Independent gap check: recompute from the masks with a different routine.
        min_len = int(cfg.min_gap_ms*1e-3*fs)
        assert [(g["start_sample"],g["end_sample"]) for g in gaps] == \
            [(s,e) for s,e in runs(~(aa|bb)) if e-s >= min_len], "gap list differs from masks"
        if mode == "zero":      # Level 0: exact silence outside both drones' bursts
            assert not before[~(aa|bb)].any(), "non-zero samples outside drone activity in clean mode"
        placed = check_insertions(before,after,gaps,expected_log,aa|bb,cfg.msg_power,fs,slot_ms=cfg.slot_ms)
        total_inserted += placed
        actual_log = logs[logs.source_pair == pair].to_dict("records")
        assert len(actual_log) == len(expected_log), "saved log length mismatch"
        for actual,expected in zip(actual_log,expected_log):
            for key,value in expected.items():
                if isinstance(value,float):
                    assert np.isclose(float(actual[key]),value), f"saved log mismatch: {key}"
                elif isinstance(value,int) and not isinstance(value,bool):
                    assert float(actual[key]) == value, f"saved log mismatch: {key}"
                else:
                    assert actual[key] == value, f"saved log mismatch: {key}"
        rows = subset.to_dict("records")
        check_labels(rows,expected_log,[ra.recording_id,rb.recording_id],cfg.min_packet_overlap)
        ex_len = int(cfg.example_ms/1000*fs)
        assert len(rows) == len(before)//ex_len
        for index,row in enumerate(rows):
            s,e = row["start_sample"],row["end_sample"]
            assert (s,e) == (index*ex_len,(index+1)*ex_len)
            stored = np.load(outdir / "iq" / (row["id"]+".npy"))
            assert np.array_equal(stored,after[s:e]), "saved IQ mismatch"
            fa,fb = float(aa[s:e].mean()),float(bb[s:e].mean())
            assert np.isclose(row["drone_a_active_frac"],fa)
            assert np.isclose(row["drone_b_active_frac"],fb)
            names = [name for name,f in [(ra.recording_id,fa),(rb.recording_id,fb)] if f >= cfg.min_active_frac]
            assert row["drones_active"] == (";".join(names) or "none")
            assert row["num_drones_active"] == len(names)
        stats = channel_statistics(aa,bb,fs)
        stats.update(source_pair=pair,eligible_gap_lengths_samples=[g["end_sample"]-g["start_sample"] for g in gaps],
                     inserted_messages=placed,examples=len(rows))
        summaries.append(stats)
    assert seen_pairs == set(labels.source_pair), "unresolved source pair"
    assert len(seen_pairs) == metadata["n_source_pairs"], "pair count mismatch"
    assert set(logs.source_pair) <= seen_pairs, "unexpected log pair"
    assert total_inserted > 0, "no inserted messages: insertion checks would be vacuous"
    result = {"status":"PASS","pairs":len(summaries),"examples":len(labels),
              "inserted_messages":total_inserted,"statistics":summaries,
              "scope":"Member 3 clean-insertion pipeline with free overlap (overlap_overlay) and message-TDMA slots.",
              "activity_reference":"Stage-1 activity masks of each recording (drones overlap freely); not manually annotated ground truth."}
    (outdir / "clean_checks.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(f"PASS: {len(summaries)} pairs, {len(labels)} examples, {total_inserted} inserted messages")
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",required=True)
    parser.add_argument("--outdir",required=True)
    args=parser.parse_args()
    audit(args.catalog,args.outdir)

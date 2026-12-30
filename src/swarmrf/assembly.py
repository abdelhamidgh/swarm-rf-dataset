"""Stage 5 — Batch assembly  (Member 3).

Assign RECORDINGS to train/val/test, build pairs only from two recordings in
the same split, run overlay + synthesis on each pair, cut into fixed-length
labeled examples, and merge into one dataset with source tracking.
"""
import itertools
import os
import zlib
import numpy as np
import pandas as pd

from .io import load_conditioned, read_catalog
from .noise import add_noise
from .noise_model import FittedNoise, model_file_name, recording_model_names
from .overlay import overlap_overlay
from .realism import MessageChain
from .realism.background import build_background
from .realism.overlap import band_sources, label_overlaps, load_band_times
from .realism.params import load_measurements, pair_floor_power
from .realism.converter import load_converter, snap_other_recording
from .realism.receiver import quantize, with_borrowed_mirror
from .scenario import ScenarioChannel
from .scenario.background import select_background
from .scenario.channel import channel_active
from .scenario.extra_noise import raise_floor
from .synthesis import synthesize_and_insert
from .traffic import simulate_traffic
from .protocol.messages import BROADCAST_ID, GCS_ID


def node_name(node_id, drones):
    """Readable name for a node id: the pair's two drones, the GCS, or everyone."""
    if node_id == BROADCAST_ID:
        return "ALL"
    if node_id == GCS_ID:
        return "GCS"
    return drones[node_id - 1]


def pair_seed(pair_id, seed):
    """Per-pair RNG seed that is identical across Python runs (unlike hash())."""
    return zlib.crc32(pair_id.encode("utf-8")) ^ seed


def recording_ids(catalog):
    """Unique id per recording. Repeated drone models get #1, #2, ..."""
    names = list(catalog["drone_model"])
    counts = pd.Series(names).value_counts()
    seen, ids = {}, []
    for n in names:
        if counts[n] > 1:
            seen[n] = seen.get(n, 0) + 1
            ids.append(f"{n}#{seen[n]}")
        else:
            ids.append(n)
    return ids


def _split_sizes(n, fracs):
    """(n_train, n_val, n_test) and a note, by the number of recordings."""
    if n < 4:
        return (n, 0, 0), (f"only {n} recording(s): need >= 4 for a train/test split, "
                           f">= 6 for train/val/test")
    if n < 6:
        n_te = max(2, round(fracs[2] / (fracs[0] + fracs[2]) * n))
        return (n - n_te, 0, n_te), (f"{n} recordings: train/test only "
                                     f"(need >= 6 for a val split)")
    n_va = max(2, round(fracs[1] * n))
    n_te = max(2, round(fracs[2] * n))
    return (n - n_va - n_te, n_va, n_te), None


def _deal(recs, sizes):
    out, k = {}, 0
    for name, size in zip(("train", "val", "test"), sizes):
        for r in recs[k:k + size]:
            out[r] = name
        k += size
    return out


def assign_recording_splits(rec_ids, rng, fracs=(0.6, 0.2, 0.2), model_of=None):
    """Assign whole RECORDINGS to splits so no signal appears in two splits.

    Every non-empty split needs >= 2 recordings (a pair needs two):
      < 4 recordings -> all train (no held-out test possible)
      4-5            -> train / test
      >= 6           -> train / val / test
    model_of: optional {recording_id: drone_model} (the catalog's drone_model
    column). When given, also try to give every split at least two different
    drone models, so each split can form pairs of two different drones (used
    when same-drone pairs are not allowed). Returns (split_by_recording, note_or_None).
    """
    recs = sorted(rec_ids)
    rng.shuffle(recs)
    sizes, note = _split_sizes(len(recs), fracs)
    out = _deal(recs, sizes)
    if model_of is None:
        return out, note
    if len({model_of[r] for r in recs}) < 2:
        extra = "all recordings are one drone model: no different-model pairs possible"
        return out, (note + "; " if note else "") + extra

    def ok(assign):
        for name, size in zip(("train", "val", "test"), sizes):
            if size and len({model_of[r] for r, sp in assign.items() if sp == name}) < 2:
                return False
        return True

    for _ in range(500):
        if ok(out):
            return out, note
        rng.shuffle(recs)
        out = _deal(recs, sizes)
    extra = "could not give every split two different drone models"
    return out, (note + "; " if note else "") + extra


def recording_splits(rec_ids, cfg, model_of=None):
    """(split_by_recording, note): by cfg.split_fracs, or every recording in cfg.all_recordings_split."""
    if cfg.all_recordings_split:
        return {r: cfg.all_recordings_split for r in rec_ids}, None
    return assign_recording_splits(rec_ids, np.random.default_rng(cfg.seed), cfg.split_fracs, model_of=model_of)


def select_pairs(catalog, allow_same_drone_pairs, max_per_recording=0):
    """Row-index pairs (i, j) to overlay: two recordings in the same split and,
    unless allow_same_drone_pairs, of two different drone models.
    Uses the catalog's recording_id, drone_model and split columns.
    max_per_recording > 0: each recording in at most that many pairs, taken in a fixed mixed order
    (so the pairs spread over the recordings instead of all starting with the first one)."""
    pairs = [(i, j) for i, j in itertools.combinations(range(len(catalog)), 2)
             if catalog.at[i, "split"] == catalog.at[j, "split"]
             and (allow_same_drone_pairs
                  or catalog.at[i, "drone_model"] != catalog.at[j, "drone_model"])]
    if max_per_recording <= 0:
        return pairs
    used, out = {}, []
    for i, j in sorted(pairs, key=lambda p: ((p[0] * 7 + p[1] * 13) % 101, p)):
        if used.get(i, 0) < max_per_recording and used.get(j, 0) < max_per_recording:
            out.append((i, j))
            used[i] = used.get(i, 0) + 1
            used[j] = used.get(j, 0) + 1
    return sorted(out)


_MODEL_CACHE = {}


def _load_model_file(path, fs):
    path = os.path.abspath(path)
    if path not in _MODEL_CACHE:
        if not os.path.isfile(path):
            raise FileNotFoundError(f"no noise model file {os.path.basename(path)}; "
                                    f"run scripts/fit_noise_model.py on this catalog first")
        _MODEL_CACHE[path] = FittedNoise.load(path)
    model = _MODEL_CACHE[path]
    if model.fs_hz is not None and abs(model.fs_hz - fs) > 1e-6 * fs:
        raise ValueError(f"the noise model was fitted at {model.fs_hz:,.0f} Hz but the data "
                         f"is {fs:,.0f} Hz; fit it again at this sample rate")
    return model


def load_noise_model(cfg, fs):
    """The model object for add_noise when noise_model_path is ONE file: None for
    white noise (or no noise), a FittedNoise for "fitted". Loaded once per file.
    Refuses a model fitted at another sample rate (its spectrum and wobble would be
    stretched). For a folder of per-recording models use pair_noise_models()."""
    if cfg.noise_type != "fitted":
        return None
    if os.path.isdir(cfg.noise_model_path):
        raise ValueError("noise_model_path is a folder: the models are chosen per pair "
                         "in run_batch (pass noise_models to cut_and_label_pair)")
    return _load_model_file(cfg.noise_model_path, fs)


def pair_noise_models(cfg, fs, name_a, name_b):
    """The noise models for one pair: its two recordings' own models when
    noise_model_path is a folder made by scripts/fit_noise_model.py, else the single
    model (or None) from load_noise_model."""
    if cfg.noise_type != "fitted" or not os.path.isdir(cfg.noise_model_path):
        return [load_noise_model(cfg, fs)]
    return [_load_model_file(os.path.join(cfg.noise_model_path, model_file_name(n)), fs)
            for n in (name_a, name_b)]


def pair_noise_model_names(cfg, name_a=None, name_b=None):
    """The names for the `noise_model` label, in the same order as pair_noise_models:
    the two recordings' names for a folder of models, the file name (without .json)
    for one model file, and "none" when no model is used (no noise or white noise)."""
    if cfg.noise_type != "fitted":
        return ["none"]
    if os.path.isdir(cfg.noise_model_path):
        return [name_a, name_b]
    return [os.path.splitext(os.path.basename(cfg.noise_model_path))[0]]


def background_mode_of(cfg):
    """The background mode in use: background_mode, or both_real for the old
    setting background: recorded."""
    return "both_real" if cfg.background == "recorded" else cfg.background_mode


def _snr_label(counted_packets):
    """`msg_snr_db` label: the SNR of each counted message (';'-joined), 'none' when no
    message is counted, 'unknown' when the noise floor is not known."""
    if not counted_packets:
        return "none"
    vals = [p.get("msg_snr_db") for p in counted_packets]
    if any(v is None or v != v for v in vals):     # None or NaN
        return "unknown"
    return ";".join(f"{v:.1f}" for v in vals)


def _value_label(counted_packets, key):
    """A Phase B per-message value as a label: ';'-joined per counted message, 'none' when no
    message is counted, 'off' when the layer did not give this value."""
    if not counted_packets:
        return "none"
    vals = [p.get(key) for p in counted_packets]
    if all(v is None or v != v for v in vals):
        return "off"
    return ";".join("off" if (v is None or v != v) else f"{v:.1f}" for v in vals)


def _band_label(counted_packets):
    """`overlaps_band` label: True / False, None while the band times are unknown."""
    vals = [p.get("overlaps_band") for p in counted_packets]
    if not vals:
        return False
    if any(v is None for v in vals):
        return None
    return any(vals)


def cut_and_label_pair(iq, insertions, mask1, mask2, fs, drones,
                       example_len_s, iq_dir, pair_id, cfg, noise_models=None,
                       noise_model_names=None):
    """Slice one pair's injected stream into labeled examples in the shared dir.

    Activity comes straight from each drone's real Stage-1 activity mask (the
    recordings overlap freely; there are no turns for them). NOTE: `drones_active` / `drone_*_active_frac` describe each drone's
    link to its CONTROLLER (the real recordings). Drone-to-drone messages are
    described separately by the `interdrone_*` labels (`interdrone_links` says
    which drone sent each one). A packet counts as present only if >= cfg.min_packet_overlap of it is
    inside the example; smaller pieces are flagged as interdrone_partial.

    If cfg.noise_type is not "none", noise is added to each example just before it
    is saved (every sample, at cfg.noise_snr_db against cfg.msg_power). It never
    changes the labels. The noise has its own random stream, so the message
    insertion is the same with noise on or off.
    Each row records it in `noise_type` and `noise_snr_db` (empty when no noise),
    and in `noise_model`: which model made that example's noise (a recording's name,
    a model file's name, or "none" when no model was used).
    """
    N = len(iq)
    ex_len = int(example_len_s * fs)
    act1 = np.asarray(mask1[:N], dtype=bool)
    act2 = np.asarray(mask2[:N], dtype=bool)
    packets = [r for r in insertions if r["inserted"]]
    noise_rng = (None if cfg.noise_type == "none"
                 else np.random.default_rng([pair_seed(pair_id, cfg.seed), 1]))
    # One or two noise models (two = the pair's own recordings; each example draws
    # one of them, so the pair's noise is a mix of both recordings' backgrounds)
    if noise_models is None:
        noise_models = [load_noise_model(cfg, fs)]
    if noise_model_names is None:
        noise_model_names = (pair_noise_model_names(cfg) if len(noise_models) == 1
                             else [f"model_{k}" for k in range(len(noise_models))])
    if len(noise_model_names) != len(noise_models):
        raise ValueError("noise_model_names must name every model in noise_models")
    # Which noise each example carries (Level 1). The SNR is empty when no noise
    # was added, so a Level 0 row never shows an SNR that was not applied.
    noise_cols = {"noise_type": cfg.noise_type,
                  "noise_snr_db": None if cfg.noise_type == "none" else float(cfg.noise_snr_db)}

    rows, idx = [], 0
    for start in range(0, N - ex_len + 1, ex_len):
        end = start + ex_len
        idx += 1
        ex_id = f"{pair_id}_ex{idx:05d}"

        fa = float(act1[start:end].mean())
        fb = float(act2[start:end].mean())
        names = [d for d, f in ((drones[0], fa), (drones[1], fb)) if f >= cfg.min_active_frac]

        counted, links, best_frac, partial = [], [], 0.0, False   # message types / sender->receiver inside
        counted_pkts = []                                           # the counted packets themselves
        for p in packets:
            ov = min(end, p["pkt_end"]) - max(start, p["pkt_start"])
            if ov <= 0:
                continue
            frac = ov / (p["pkt_end"] - p["pkt_start"])
            best_frac = max(best_frac, frac)
            if frac >= cfg.min_packet_overlap:
                counted.append(p.get("msg_type", "UNKNOWN"))
                counted_pkts.append(p)
                if "src_id" in p:                    # drone ids 1/2 -> drone names
                    links.append(f"{node_name(p['src_id'], drones)}->{node_name(p['dst_id'], drones)}")
            else:
                partial = True

        example = iq[start:end]
        k = 0                                     # which of the pair's models this example uses
        if noise_rng is not None:
            if len(noise_models) > 1:
                k = int(noise_rng.integers(len(noise_models)))
            example = add_noise(example, cfg.noise_snr_db, noise_rng, ref_power=cfg.msg_power,
                                model=noise_models[k])
        if iq_dir is not None:                    # None: labels only, no files (e.g. checks)
            np.save(os.path.join(iq_dir, ex_id + ".npy"), example.astype(np.complex64))
        rows.append({"id": ex_id, "source_pair": pair_id,
                     "drone_a": drones[0], "drone_b": drones[1],
                     "start_sample": start, "end_sample": end,
                     "duration_s": example_len_s,
                     "drones_active": ";".join(names) if names else "none",
                     "num_drones_active": len(names),
                     "drone_a_active_frac": fa, "drone_b_active_frac": fb,
                     "interdrone_present": bool(counted),
                     "num_packets": len(counted),
                     "interdrone_msg_types": ";".join(counted) if counted else "none",
                     "interdrone_links": ";".join(links) if links else "none",
                     "interdrone_overlap_frac": best_frac,
                     "interdrone_partial": partial and not counted,
                     "msg_snr_db": _snr_label(counted_pkts),
                     "distance_m": _value_label(counted_pkts, "distance_m"),
                     "shadow_db": _value_label(counted_pkts, "shadow_db"),
                     "fade_db": _value_label(counted_pkts, "fade_db"),
                     "scenario": cfg.scenario or "none",
                     "overlaps_band": _band_label(counted_pkts),
                     **noise_cols,
                     "noise_model": noise_model_names[k] if noise_rng is not None else "none"})
    return rows


def run_batch(catalog_path, cfg, iq_dir, max_pairs=0, on_pair=None):
    """Full Stage 5. Writes example .npy files into iq_dir (None: no files, labels only).
    Returns (labels_df, insertions_df, fs).

    on_pair: optional function, called once per pair after its examples are cut, as
    on_pair(pair_id, parts) with the pair's streams as the pipeline holds them (nothing is
    copied or changed; the output is the same with or without it). parts: "rec_a", "rec_b"
    (recording ids), "name_a", "name_b" (measurement file names), "a", "b" (the two
    recordings, as conditioned), "mask_a", "mask_b" (activity masks), "gap_list", "fs",
    "background" (the stream before our messages), "unrounded" (with our messages, before the
    12-bit rounding), "final" (what the examples are cut from), "insertions", "rows" (this
    pair's labels). Used by scripts/check_whole_dataset.py."""
    if iq_dir is not None:
        os.makedirs(iq_dir, exist_ok=True)
    catalog = read_catalog(catalog_path).reset_index(drop=True)
    # Phase B (B6): one DroneDetect subset as the background ("" = every recording, as before)
    catalog = select_background(catalog, cfg.background_condition).reset_index(drop=True)
    catalog["recording_id"] = recording_ids(catalog)

    model_of = (None if cfg.allow_same_drone_pairs
                else dict(zip(catalog["recording_id"], catalog["drone_model"])))
    split_of, note = recording_splits(catalog["recording_id"], cfg, model_of=model_of)
    if note:
        print(f"  [NOTE] {note}")
    catalog["split"] = catalog["recording_id"].map(split_of)

    model_names = recording_model_names(catalog)
    combos = select_pairs(catalog, cfg.allow_same_drone_pairs, cfg.max_pairs_per_recording)
    if max_pairs > 0:
        combos = combos[:max_pairs]
    print(f"  {len(catalog)} recordings -> {len(combos)} same-split pair(s)")
    if not combos:
        print("  [NOTE] 0 pairs: no two recordings of different drone models share a split "
              "(set allow_same_drone_pairs: true to allow same-model pairs)")

    all_rows, all_ins, fs = [], [], None
    for i, j in combos:
        ra, rb = catalog.iloc[i], catalog.iloc[j]
        pair_id = f"{ra['recording_id']}__{rb['recording_id']}"
        iq1, m1, meta1 = load_conditioned(ra["conditioned_npz_path"])
        iq2, m2, meta2 = load_conditioned(rb["conditioned_npz_path"])
        meta1["drone"], meta2["drone"] = ra["recording_id"], rb["recording_id"]

        # recordings stay as recorded and may overlap (no turns for them)
        combined, gap_list, meta = overlap_overlay(iq1, m1, meta1, iq2, m2, meta2, cfg)
        # Phase A background (realism.background): zero / both_real / one_real.
        # The old setting background: recorded means both_real.
        mode = background_mode_of(cfg)
        meas_a = meas_b = None                  # per-recording measurement files (realism.params)
        if cfg.receiver_flaws_dir:
            meas_a = load_measurements(cfg.receiver_flaws_dir, model_names[i])
            meas_b = load_measurements(cfg.receiver_flaws_dir, model_names[j])
            # a recording without its own near-centre mirror borrows its drone's other run's
            # (realism.receiver.MIRROR_BORROW; every other recording is left as loaded)
            def load(n): return load_measurements(cfg.receiver_flaws_dir, n)
            meas_a = with_borrowed_mirror(meas_a, model_names[i], load)
            meas_b = with_borrowed_mirror(meas_b, model_names[j], load)
        combined = build_background(iq1, iq2, m1, m2, mode, zeroed=combined,
                                    floor_x=meas_a and meas_a["floor_power"],
                                    floor_y=meas_b and meas_b["floor_power"])
        if mode == "one_real" and cfg.adc_bits:
            # B's samples onto A's 12-bit codes, as if A's receiver had recorded them
            # (docs/validation/A6_rounding.md, section 6); quantize's lock then checks them
            combined, _ = snap_other_recording(
                combined, iq1, iq2, m1, m2,
                load_converter(cfg.adc_converter_dir, model_names[i]),
                load_converter(cfg.adc_converter_dir, model_names[j]),
                rng=np.random.default_rng([pair_seed(pair_id, cfg.seed), 4]),
                floor_x=meas_a and meas_a["floor_power"], floor_y=meas_b and meas_b["floor_power"])
        fs = meta["fs_hz"]
        rng = np.random.default_rng(pair_seed(pair_id, cfg.seed))
        # Phase A message chain (realism.chain), with its own random stream so it never
        # changes which messages are sent or where
        floor = pair_floor_power(mode, meas_a, meas_b)
        # Phase B: the scenario channel (distance, shadowing, fading, echoes, packet loss), with
        # its own random stream; None while every layer is off
        channel = (ScenarioChannel(cfg, fs, rng=np.random.default_rng([pair_seed(pair_id, cfg.seed), 4]))
                   if channel_active(cfg) else None)
        chain = MessageChain(cfg, fs, rng=np.random.default_rng([pair_seed(pair_id, cfg.seed), 2]),
                             floor_power=floor, flaws=meas_a, channel=channel)
        if cfg.traffic_mode == "simulated":     # timers, events, ACKs, TDMA/CSMA
            injected, insertions = simulate_traffic(combined, gap_list, cfg, rng, fs, chain=chain)
        else:                                   # one message in some gaps (coin flip)
            injected, insertions = synthesize_and_insert(combined, gap_list, cfg, rng, fs,
                                                         chain=chain)
        # A5: does each message overlap a band signal (e.g. a video link) in time and frequency?
        # (Member 1's band times; unknown without them, False when the gaps are zero)
        label_overlaps(insertions,
                       band_sources(mode, load_band_times(cfg.receiver_flaws_dir, model_names[i]),
                                    load_band_times(cfg.receiver_flaws_dir, model_names[j])),
                       cfg, fs)
        # Phase B (B5): extra noise on the whole signal (0 dB = off), in the shape of A's own noise
        if cfg.extra_noise_db:
            injected = raise_floor(injected, cfg.extra_noise_db, floor, cfg.extra_noise_type,
                                   np.random.default_rng([pair_seed(pair_id, cfg.seed), 5]),
                                   model=meas_a, fs=fs)
        # the receiver's ADC rounds the TOTAL once (adc_bits 0 = off), on recording A's own codes:
        # only where our messages were added (every real sample stays as recorded), or the whole
        # stream when extra noise changed every sample
        unrounded = injected                # the stream before the ADC (handed to on_pair)
        if cfg.adc_bits:
            injected = quantize(injected, cfg.adc_bits,
                                load_converter(cfg.adc_converter_dir, model_names[i]),
                                before=combined,
                                rng=np.random.default_rng([pair_seed(pair_id, cfg.seed), 3]),
                                whole=bool(cfg.extra_noise_db))

        models = pair_noise_models(cfg, fs, model_names[i], model_names[j])
        rows = cut_and_label_pair(injected, insertions, m1, m2, fs,
                                  meta["drones"], cfg.example_ms / 1000.0,
                                  iq_dir, pair_id, cfg, noise_models=models,
                                  noise_model_names=pair_noise_model_names(
                                      cfg, model_names[i], model_names[j]))
        for r in rows:
            r["rec_a"], r["rec_b"], r["split"] = ra["recording_id"], rb["recording_id"], ra["split"]
        if on_pair is not None:
            on_pair(pair_id, {"rec_a": ra["recording_id"], "rec_b": rb["recording_id"],
                              "name_a": model_names[i], "name_b": model_names[j],
                              "a": iq1, "b": iq2, "mask_a": m1, "mask_b": m2, "gap_list": gap_list,
                              "fs": fs, "background": combined, "unrounded": unrounded,
                              "final": injected, "insertions": insertions, "rows": rows})
        all_rows += rows
        for r in insertions:
            r["source_pair"] = pair_id
        all_ins += insertions
        n_ins = sum(1 for r in insertions if r["inserted"])
        print(f"  [{pair_id}] ({ra['split']}) {len(gap_list)} gaps, "
              f"{n_ins} inserted, {len(rows)} examples")

    if not all_rows:
        return None, None, fs
    return pd.DataFrame(all_rows), pd.DataFrame(all_ins), fs

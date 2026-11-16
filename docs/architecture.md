# Architecture

The pipeline is a linear chain of stages. Each stage is one module in
`src/swarmrf/` and consumes a fixed, documented artifact from the previous one.
Timing is in **samples** inside the code, **seconds** in metadata.

```
 raw .dat
    │  Stage 1  conditioning.py        (was Member A / task-1)
    ▼
 (iq, mask, meta)  ── conditioned .npz
    │  Stage 2  overlay.py             (was Member B / task-2)
    ▼
 (combined_iq, gap_list, meta)  ── recordings overlap freely (no turns)
    │  Stage 4  synthesis.py (per_gap) or traffic.py (simulated: timers, ACKs, TDMA/CSMA)
    ▼            uses Stage 3 protocol/  (message types + on-air bits)
 (injected_iq, insertion_log)
    │  Stage 5  assembly.py            (Member 3)
    ▼
 labeled examples (.npy) + labels.csv  (merged across all pairs, split by pair)
    │  Stage 6  validation.py          (Member 3)
    ▼
 validation_report.md + DATA_CARD.md + metadata.json
```

## Data contracts

| Between | Artifact | Contents |
|---|---|---|
| 1 → 2 | conditioned stream | `iq` (complex64), `mask` (bool), `meta {fs_hz, fc_hz, drone, condition, source_file}` |
| 2 → 4 | overlap stream | `combined_iq` (Level 0: exact zeros between bursts), `gap_list [{start_sample, end_sample, duration_s}]` (where NEITHER drone transmits), `meta {fs_hz, fc_hz, drones, overlap_fraction, mode}` |
| 3 → 4 | protocol | `build_on_air_bits()` → preamble + repeated message bits |
| 4 → 5 | injected stream | `injected_iq`, `insertion_log [{gap_id, inserted, skip_reason, slot_index, slot_owner, msg_type, src_id, dst_id, seq_no, pkt_start, pkt_end, msg_power, gap_background_power}]` — messages follow TDMA slots (`slot_ms`, D1/D2 alternating); sender = slot owner |
| 5 → 6 | dataset | `iq/*.npy`, `labels.csv` (`id, source_pair, rec_a, rec_b, split, drones_active, drone_a/b_active_frac, interdrone_present, num_packets, interdrone_msg_types, interdrone_links, interdrone_overlap_frac, interdrone_partial, noise_type, noise_snr_db`) |

## Design rules

- **One source of truth per concern.** The protocol lives only in
  `protocol/messages.py`. All parameters live only in `config.py` /
  `configs/default.yaml`.
- **Split by recording, never randomly.** Recordings are assigned to
  train/val/test first; pairs are built only inside one split, so no signal
  appears in two splits.
- **The pipeline is clean.** Messages are inserted at one fixed power
  (`msg_power`) with no added noise. Noise / SNR is a separate, later stage
  applied on top of the validated clean output.
- **Score with balanced accuracy + ROC AUC**, not plain accuracy (most examples
  contain no message).
- **Everything is seeded** for byte-reproducible output.

## Old → new map

| Old location | New home |
|---|---|
| task-1 / Task1_Real.ipynb | `conditioning.py`, `notebooks/` |
| task-2 / task2.md (overlay in markdown) | `overlay.py` |
| task-1-phase-2 / message_schema.py, PROTOCOL_SPEC.md | `protocol/` |
| task-1-phase-2 / build_corpus.py | `swarmrf condition` + a catalog |
| task-2-phase-2 / modulator_and_injector.py | `synthesis.py` |
| task-3 / 01_member_C_pipeline.py, 02_member_C_batch.py | `assembly.py`, `validation.py` |
| task-3 / 03_make_demo_corpus.py | `scripts/make_demo_corpus.py` |

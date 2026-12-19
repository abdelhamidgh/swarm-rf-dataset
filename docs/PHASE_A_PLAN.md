---
title: "Phase A Team Plan: the solid base in one week"
subtitle: "11–19 December 2026 · real recordings + our messages, every step validated for the paper"
---

# 1. The goal by 19 December

A base dataset where the **real recordings are kept as they are** and **our messages look as if the same
receiver recorded them**. Every step is validated with the same scientific protocol, and the results are
written down so they can go straight into the paper.

**Data:** DroneDetect **CLEAN, flying** recordings (6 drone types, ≥2 runs each; Phantom 4 has no clean flying files). Wi-Fi / Bluetooth recordings are used only in Phase B.

**The chain (what happens to one message):**

message → **frequency shift** → **receiver flaws** → **loudness set from this file's noise** (last, so the SNR is exact) →
**added in a real gap** → **12-bit rounding (once, at the end)**

Background: **one real receiver noise, at one level, in every sample.** Recording B is scaled so its noise floor equals recording A's; A is kept everywhere; where only B transmits, B's samples are used instead of A's; where both transmit at once, both are kept (real overlap). No double noise, no jump in noise level at burst edges, and no synthetic noise in the base.

# 2. The validation protocol (used for every step)

Every step passes **all five checks** before it is used. The pass rules are written down **before** the
check is run, so the result cannot be tuned afterwards.

| # | Check | What it proves | How |
|---|---|---|---|
| V1 | **Known-truth test** | the code does exactly what it should | apply the step with a known value on a synthetic signal, measure it back; the error must be below a stated tolerance |
| V2 | **Held-out real comparison** | the result looks like real data, not only like the data it was built from | values are measured on some recordings and checked on a recording **not used** to measure them (leave one recording out, repeated for every recording) |
| V3 | **Real-vs-real margin** | defines "close enough" from the data itself | the same metric between two real recordings of the same drone and flight mode gives the natural spread; ours must stay inside it (95% interval) |
| V4 | **Negative control** | the check can actually catch a bad result | the same check with the step switched off (or replaced by plain AWGN) must fail |
| V5 | **Ablation** | the step is needed | removing the step must make the match with real data measurably worse |

**Statistics rules:**

- One recording = one independent unit (pieces of the same recording are not independent).
- Uncertainty with **block bootstrap** (resampling blocks of time, not single samples); report 95% intervals.
- Report **effect sizes** (how big the difference is), not only p-values.
- "Matches real data" is tested as **equivalence**: the difference must be inside the V3 margin.
- Results are reported **per recording**, not only as an average.
- Every run is reproducible: fixed seeds, code version (commit), config file saved with the results.

**Gate report** (`docs/validation/<step>.md`, one per step): the pass rules (written first), the
recordings used, V1–V5 results with numbers and intervals, PASS / FAIL, and what is measured vs assumed.

# 3. Who does what

| Member | Main job |
|---|---|
| **Mohammad Maali (M1)** | measuring the recordings (noise floor, video band, receiver flaws) and the validation toolkit + all held-out checks |
| **Mohammad Ghabboun (M2)** | frequency shift, receiver flaws on our messages, 12-bit rounding |
| **Abdelhamid (M3)** | the shared skeleton (first), message loudness, connecting all parts, labels, final merge |
| **Ahmad Milhem (M4)** | background mode, more recordings, the self-check runner, audit update |

# 4. Getting ready to work in parallel (11–12 Dec, Abdelhamid)

Before anyone writes real code, Abdelhamid makes a **skeleton PR**: all files and function names exist, each
function does nothing yet ("pass-through"), so the pipeline already runs end to end. Then everyone fills in
**their own file**, with no waiting and no merge conflicts.

**Branches:** one shared branch `phaseA` (from main). Everyone branches from `phaseA` and opens PRs into it.
On 19 Dec, one final PR `phaseA → main`.

**Files and functions (one file per member):**

| File | Functions | Owner |
|---|---|---|
| `realism/measure.py` | `find_band(iq, mask, fs) → dict`; `measure_floor(iq, mask, band_mask) → float`; `measure_receiver_flaws(iq, mask, fs) → dict` | M1 |
| `realism/gates.py` | `real_vs_real_margin(metric, recordings)`; `held_out_check(metric, ours, real)`; `block_bootstrap(values, block)`; `write_gate_report(step, results)` | M1 |
| `realism/transmit.py` | `apply_freq_shift(msg, fs, shift_hz)` | M2 |
| `realism/receiver.py` | `apply_receiver_flaws(msg, flaws)`; `quantize(iq, bits, full_scale)` | M2 |
| `realism/loudness.py` | `scale_to_snr(msg, floor_power, snr_db)` | M3 |
| `realism/background.py` | `build_background(x, y, mask_x, mask_y, mode)` | M4 |
| `assembly.py` (wiring) | calls the chain in order, writes labels | M3 |

**Shared settings (config + default.yaml):** `background_mode` (`one_real` / `both_real` / `zero`),
`snr_mode` (`floor` / `fixed`), `msg_snr_db`, `freq_shift_ppm`, `receiver_flaws_dir`, `adc_bits` (12),
`adc_full_scale`.

**Measurement file (one per recording, JSON, written by M1, read by M2 and M3):**
`floor_power`, `band_low_mhz`, `band_high_mhz`, `band_on_frac`, `q_gain`, `iq_phase_deg`,
`image_rejection_db`, `filter_edge_db`. Until M1's real files exist, everyone uses a **dummy file** with
example values, so nobody waits.

**New label columns:** `msg_snr_db`, `overlaps_band`.

# 5. Detailed tasks per member

## Mohammad Maali (M1): measurements + validation toolkit

| Day | Task | Validation (protocol section 2) |
|---|---|---|
| 12–13 Dec | `find_band` + `measure_floor`: find the video band; measure the noise floor **only when the band is off**, for all recordings | V1: inject a synthetic band with known width / on-time / level into real noise and recover it; floor error ≤ 0.2 dB. V2/V3: floor of two runs of the same drone compared |
| 13–14 Dec | `measure_receiver_flaws`: I/Q imbalance from the **real bursts' mirror** and from the noise; band-edge shape | V1: apply known flaws to a synthetic signal and recover them. Two independent methods (mirror vs noise) must agree within their intervals |
| 14–15 Dec | `gates.py`: real-vs-real margin, leave-one-recording-out loop, block bootstrap, equivalence test, gate report | calibration of the toolkit itself: real-vs-real must PASS, AWGN must FAIL, a known-shifted copy must FAIL |
| 16–17 Dec | run the held-out checks (V2–V5) for every step | one gate report per step |
| 18 Dec | whole-base checks (section 6) + comparison with the controlled version (zeroed gaps + fitted noise) | final validation report |

## Mohammad Ghabboun (M2): transmitter + receiver effects on our messages

| Day | Task | Validation |
|---|---|---|
| 12–13 Dec | `apply_freq_shift`: each drone's messages shifted by a fixed offset, uniform within ±20 ppm per drone (up to ±48.75 kHz) | V1: measured shift = set shift (error < 1% of the shift); range stated from hardware tolerance |
| 13–14 Dec | `apply_receiver_flaws`: I/Q imbalance + band-edge shape from the JSON file (dummy first, M1's values later) | V1: mirror strength and edge measured on the message = values applied. V2–V5 (run with M1): our messages' mirror/edges vs **real bursts** of a held-out recording, inside the real-vs-real margin; messages without flaws must fail |
| 14–15 Dec | `quantize`: 12-bit rounding + clipping on the total | V1: 100% of values on the 12-bit grid; clipped-sample rate measured. V2: clipping rate ≤ the real files' rate |
| 16–17 Dec | fix whatever the held-out checks find | gates A3, A4, A6 PASS |

## Abdelhamid (M3): skeleton, loudness, wiring, labels

| Day | Task | Validation |
|---|---|---|
| 11–12 Dec | **skeleton PR** (section 4): files, pass-through functions, settings, dummy JSON, label columns, gate report template | pipeline runs end to end; with all steps off the output equals today's output (regression test) |
| 13 Dec | `scale_to_snr`: message power from the file's floor and the target SNR | V1: measured SNR = target ± 0.5 dB over a range of targets. V4: fixed power 1.0 gives different SNRs per recording (shows why the step is needed) |
| 14–15 Dec | wire the chain in `assembly.py` in the stated order; labels `msg_snr_db`, `overlaps_band` | every message inside a gap and its TDMA turn; labels recomputed independently from the insertion log must match 100%; `overlaps_band` checked against M1's band times |
| 16–17 Dec | update tests and docs; fix what the gates find | gates A2, A5 PASS on every held-out recording |
| 18–19 Dec | final PR `phaseA → main`, changelog, methods summary for the paper | all gate reports linked |

## Ahmad Milhem (M4): background, data, self-checks, audit

| Day | Task | Validation |
|---|---|---|
| 12 Dec | download more **CLEAN flying** recordings: all available runs per drone (folder `CLEAN`, `<DRONE>_FY`, names `*_0010_*`; Phantom 4 has none); build the catalog. BLUE / WIFI / BOTH are **not** needed in Phase A (only in Phase B) | checksums recorded; each file's length, sample rate and 12-bit grid checked |
| 12–13 Dec | `build_background`: `one_real` = scale B to A's noise floor (floors from M1's measurement files), keep A everywhere, use B's samples where only B transmits, keep both where both transmit | V1: floor in the gaps = A's floor (± 0.5 dB); B's floor after scaling = A's floor (± 0.5 dB); no sample holds two receiver noises except where both drones transmit (counted). V4: without level matching a noise jump at B's burst edges is detected; `both_real` shows the floor rise of two noises |
| 14–15 Dec | a runner that executes all V1 self-checks on a build and writes the gate reports | runner tested on a deliberately broken build (must report FAIL) |
| 16–17 Dec | update the audit (`check_clean_dataset.py`) for the new mode (real background, no exact zeros) | audit PASS on the new build, FAIL on a deliberately broken one |
| 18 Dec | final runs and figures with M1 | figures reproducible from saved config + seed |

# 6. Whole-base validation (18 Dec)

| Check | What it proves | Pass rule |
|---|---|---|
| **Two-sample test** | a strong model can't tell the surroundings of real bursts from the surroundings of our messages | accuracy inside the chance interval (≈ 50%) on held-out recordings; **positive control**: messages without receiver flaws are clearly detected |
| **Shortcut check** | no hidden clue gives the label away | messages made invisible → simple classifier at chance (≈ 50%), tested with a label-permutation test |
| **Controlled-version comparison** | effect of real background vs zeroed gaps + fitted noise | same checks on both versions; differences reported with effect sizes |
| **Reproducibility** | anyone can rebuild the results | the full build + all gate reports regenerate from the saved config, seed and commit |

# 7. Timeline

| Date | Milestone |
|---|---|
| 11–12 Dec | skeleton PR merged into `phaseA`; downloads started; pass rules written for every step |
| 13–15 Dec | everyone builds their part with V1 tests (dummy values where needed); M1's measurement files ready by 14 Dec |
| 15 Dec | first full build with all real parts |
| 16–17 Dec | held-out checks (V2–V5) per step; fixes |
| 18 Dec | whole-base validation + controlled-version comparison |
| 19 Dec | final validation report; `phaseA → main` |

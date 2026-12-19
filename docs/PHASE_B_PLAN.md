---
title: "Phase B Team Plan: realistic scenarios"
subtitle: "Draft, 19 December 2026 · environment layers on top of the Phase A base, every layer validated for the paper"
---

# 1. The goal

Phase A gave a **base**: real recordings kept as they are, and our messages made to look recorded by the same
receiver. Phase B adds **the environment**: how far the drones are, what blocks or reflects the signal, a
noisier place, Wi-Fi / Bluetooth, and whether the other drone actually hears a message. The result is a set
of **scenarios** (e.g. quiet countryside, busy city), each built only from **validated** layers.

**Data:** DroneDetect **CLEAN, BLUE, WIFI and BOTH** flying recordings (same drones and flight mode as Phase A).

# 2. The layers

Two kinds: layers that change **our messages** (the trip from a drone to the ground receiver), and layers that
change **the whole signal** (what is around the receiver). The real drone signals already went through their
real channel, so they never get a second one.

| # | Layer | Represents | How | Values from |
|---|---|---|---|---|
| B1 | Distance | drone near / far | per message: path loss (free space, two-ray, 3GPP TR 38.901) sets its SNR | 3GPP; AERPAW air-to-ground path loss (CC0) |
| B2 | Shadowing + antenna | buildings, trees, the drone's body | a slowly changing random gain per link, spread 4 dB (clear view) to 6–8 dB (blocked) | 3GPP TR 38.901; AERPAW air-to-air |
| B3 | Fading | direct path + reflections adding / cancelling | one Rician gain and phase per message, K about 7–20 dB | 3GPP TR 36.777 / 38.901; drone measurements |
| B4 | Echoes | ground / building reflections | a 2–3 tap filter (small at our 0.23 ms scale) | published delay spreads; AERPAW air-to-ground |
| B5 | Extra background noise | a noisier place | noise on top of the whole signal, raising the floor by a set amount | Phase A fitted noise model; ITU-R P.372 levels (to check) |
| B6 | Wi-Fi / Bluetooth | a crowded radio environment | use the real **BLUE / WIFI / BOTH** recordings as the background | DroneDetect subsets |
| B7 | More drones | a bigger swarm | 3+ recordings overlaid, 3+ message senders | our pipeline |
| B8 | Packet loss (labels) | the other drone did not hear it | drone-to-drone distance → SNR → bit errors → lost → resend | QPSK error formula; AERPAW air-to-air |

**Chain for one message:**

message → frequency shift → **fading + echoes (B3, B4)** → receiver flaws → **loudness from distance +
shadowing (B1, B2)** → added in a gap → 12-bit rounding (once)

The whole signal: background (B6 picks the subset) → **extra noise (B5)** → more drones (B7).
Labels: **packet loss (B8)** decides ACKs and resends; new columns `distance_m`, `shadow_db`, `fade_db`,
`scenario`.

# 3. How every layer is validated

The same protocol as Phase A (V1–V5, pass rules written **before** any run, one frozen run, every change after
seeing data disclosed). For layers taken from standards or other measurements there is no real recording of
our messages to compare with, so the checks are:

| Check | What it means |
|---|---|
| **V1 known truth** | set a value, measure it back (e.g. set K = 10 dB, estimate K from 10,000 messages) |
| **Literature range** | the values sit inside the published ranges (3GPP, AERPAW) |
| **Real data where it exists** | B1 vs AERPAW path-loss data; B6 vs held-out BLUE / WIFI recordings; B3 vs real hovering bursts |
| **"Off" must fail** | the same check without the layer must fail |
| **Range test** | what cannot be checked against real data is run over a range of values and stated as a limit |

| Layer | Main check | Pass rule (to be written before the run) |
|---|---|---|
| B1 | power vs distance | slope inside the AERPAW air-to-ground confidence interval |
| B2 | spread of the random gain | as set; inside the 3GPP / AERPAW range |
| B3 | K and fading statistics measured back | as set; inside published ranges; similar to real hovering bursts |
| B4 | delay spread | inside published ranges |
| B5 | floor rise measured back | as set; labels' SNR follows the new floor |
| B6 | burst statistics (how often, long, wide, where, loud) | inside the real-vs-real margin of held-out BLUE / WIFI recordings; CLEAN vs BLUE detected as different |
| B7 | per-sender placement, slots, labels | 100% correct for 3–4 senders |
| B8 | loss vs distance | matches the formula; resends follow loss |

# 4. Who does what

| Member | Main job |
|---|---|
| **Mohammad Maali (M1)** | B6 measurements on BLUE / WIFI / BOTH (bands, floors, burst statistics) + the validation of every layer against real data (B1, B3, B6) |
| **Mohammad Ghabboun (M2)** | B3 fading + B4 echoes (signal processing on our messages), B5 extra noise (with the 12-bit rounding) |
| **Abdelhamid (M3)** | the Phase B skeleton (first), B1 distance + B2 shadowing (per-message SNR), B8 packet loss, scenario presets, labels |
| **Ahmad Milhem (M4)** | B6 data (download + condition BLUE / WIFI / BOTH, catalog), B7 more drones (3+ recordings), the self-check runner |

# 5. Working in parallel

As in Phase A: Abdelhamid first makes a **skeleton PR** on a new branch `phaseB` (from `main`): one file per layer in `src/swarmrf/scenario/`, agreed function names, settings all **off** by default
(output unchanged), new label columns, a scenario-preset format, and a gate-report template. Then everyone fills
in their own file.

| File | Functions | Owner |
|---|---|---|
| `scenario/geometry.py` | `draw_positions(cfg, rng)`, `distance(a, b)` | M3 |
| `scenario/pathloss.py` | `path_loss_db(d_m, fc, model)`, `snr_from_distance(...)` | M3 |
| `scenario/shadowing.py` | `shadow_db(link, t, cfg, rng)` | M3 |
| `scenario/fading.py` | `rician_gain(k_db, rng)`, `apply_echoes(msg, taps, fs)` | M2 |
| `scenario/extra_noise.py` | `raise_floor(iq, rise_db, model, rng)` | M2 |
| `scenario/loss.py` | `packet_error_rate(snr_db, n_bits)`, `received(...)` | M3 |
| `scenario/presets.py` | scenario files (`configs/scenarios/*.yaml`) | M3 |
| `measure` (B6 additions) | burst statistics per recording | M1 |
| `assembly` (B7) | 3+ recordings per example | M4 |

# 6. Timeline (proposal)

| Date | Milestone |
|---|---|
| 20 Dec | Phase A merged; Phase B skeleton merged; BLUE / WIFI / BOTH downloads started; pass rules written for every layer |
| 21–24 Dec | everyone builds their layer with V1 tests |
| 25–27 Dec | real-data and range checks per layer; fixes |
| 28–29 Dec | scenario presets + whole-dataset checks per scenario |
| 30–31 Dec | final report; `phaseB → main` |

# 7. Carried over from Phase A (first tasks)

See `docs/validation/PHASE_A_STATUS.md`:
1. Official A2 and A5 runs on the 12 recordings (M3).
2. Whole-dataset shortcut checks (M1, with M4).
3. A1 noise-shape test and rerun with the committed script (M4).
4. A6 new-recordings test (M2), using the unused files in `FY.zip`.
5. A4 known-message fit; in-band SNR per recording (M1).

# 8. Design points to agree before the skeleton

1. **Extra noise (B5) vs 12-bit rounding:** today the rounding only touches our messages; noise on the whole
   signal would need the whole stream rounded once, after the noise.
2. **More drones (B7):** the pipeline builds pairs; 3+ recordings per example is a bigger change.
3. **SNR label with extra noise:** `msg_snr_db` must say whether it is over the receiver noise or over the
   raised floor.

# 9. Limits we expect to state

- Channel values come from 3.4–3.6 GHz measurements and 3GPP models, converted to 2.44 GHz.
- The DroneDetect recordings' own geometry (distance, environment) is unknown.
- The Wi-Fi / Bluetooth devices in the BLUE / WIFI recordings are unknown.
- The dataset stays **simulated**: realistic for this receiver and these value ranges.

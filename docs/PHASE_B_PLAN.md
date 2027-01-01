---
title: "Phase B Team Plan: realistic scenarios + Project-1 report"
subtitle: "One week, 20–26 December 2026 · every layer validated by a second member · documentation split between us"
---

# 1. The goal

Phase A gave a **base**: real recordings kept as they are, and our messages made to look recorded by the same
receiver. Phase B adds **the environment**: how far the drones are, what blocks or reflects the signal, a noisier
place, Wi-Fi / Bluetooth, and whether the other drone actually hears a message. The result is a set of
**scenarios** (e.g. quiet countryside, busy city), each built only from **validated** layers.

In the same week we write the **Project-1 report** (KASIT handbook, research-based project, chapters 1–3, plus the
optional chapter 4), split between the four of us.

**Data:** DroneDetect **CLEAN, BLUE, WIFI and BOTH** flying recordings (same drones and flight mode as Phase A).

# 2. The layers (this week)

Two kinds: layers that change **our messages** (the trip from a drone to the ground receiver), and layers that
change **the whole signal** (what is around the receiver). The real drone signals already went through their
real channel, so they never get a second one.

| # | Layer | Represents | How | Values from |
|---|---|---|---|---|
| B1 | Distance | drone near / far | per message: path loss (free space, two-ray, 3GPP TR 38.901) sets its SNR | 3GPP; AERPAW air-to-ground path loss (CC0) |
| B2 | Shadowing + antenna | buildings, trees, the drone's body | a slowly changing random gain per link, spread 4 dB (clear view) to 6–8 dB (blocked) | 3GPP TR 38.901; AERPAW air-to-air |
| B3 | Fading | direct path + reflections adding / cancelling | one Rician gain and phase per message, K about 7–20 dB | 3GPP TR 36.777 / 38.901; drone measurements |
| B4 | Echoes | ground / building reflections | a 2–3 tap filter (small at our 0.23 ms scale) | published delay spreads; AERPAW air-to-ground |
| B5 | Extra background noise | a noisier place | noise on the whole signal, raising the floor by a set amount | Phase A fitted noise model; ITU-R P.372 (to check) |
| B6 | Wi-Fi / Bluetooth | a crowded radio environment | the real **BLUE / WIFI / BOTH** recordings as the background | DroneDetect subsets |
| B8 | Packet loss (labels) | the other drone did not hear it | drone-to-drone distance → SNR → bit errors → lost → resend | QPSK error formula; AERPAW air-to-air |

**Moved to a later phase:** B7 more drones (3+ recordings per example is a bigger change than one week allows).

**Chain for one message:** message → frequency shift → **fading + echoes (B3, B4)** → receiver flaws →
**loudness from distance + shadowing (B1, B2)** → added in a gap → 12-bit rounding (once).
The whole signal: background (B6 picks the subset) → **extra noise (B5)**.
Labels: **packet loss (B8)** decides ACKs and resends; new columns `distance_m`, `shadow_db`, `fade_db`, `scenario`.

# 3. How every layer is validated

Same protocol as Phase A (`docs/validation/README.md`): pass rules written and committed **before** any run; one
frozen run on a new seed; every change after seeing data disclosed.

| Check | What it means |
|---|---|
| **V1 known truth** | set a value, measure it back (e.g. set K = 10 dB, estimate K from 10,000 messages) |
| **Literature range** | the values sit inside the published ranges (3GPP, AERPAW) |
| **Real data where it exists** | B1 vs AERPAW path-loss data; B6 vs held-out BLUE / WIFI recordings; B3 vs real hovering bursts |
| **"Off" must fail** | the same check without the layer must fail |
| **Range test** | what cannot be checked against real data runs over a range of values and is stated as a limit |

| Layer | Main check | Pass rule (written before the run) |
|---|---|---|
| B1 | power vs distance | slope inside the AERPAW air-to-ground confidence interval |
| B2 | spread of the random gain | as set; inside the 3GPP / AERPAW range |
| B3 | K and fading statistics measured back | as set; inside published ranges; similar to real hovering bursts |
| B4 | delay spread | inside published ranges |
| B5 | floor rise measured back | as set; the SNR label follows the agreed definition |
| B6 | burst statistics (how often, long, wide, where, loud) | inside the real-vs-real margin of held-out BLUE / WIFI recordings; CLEAN vs BLUE detected as different |
| B8 | loss vs distance | matches the formula; resends follow the loss |

# 4. Independent validation: every piece is checked by a second member

**Rule:** nobody validates their own work. Each member's layers and report chapters are validated by one other
member, in the ring below. A step counts as **done** only when its validator has signed it off.

| Builder | Validated by | What the validator checks |
|---|---|---|
| Mohammad Ghabboun (M2) | Abdelhamid (M3) | B3, B4, B5; A6 new-recordings test |
| Ahmad Milhem (M4) | Mohammad Ghabboun (M2) | B6 data and catalog; A1 noise-shape test; self-check runner |
| Mohammad Maali (M1) | Ahmad Milhem (M4) | B6 measurements; carried-over whole-dataset checks; A4 fit; in-band SNR |
| Abdelhamid (M3) | Mohammad Maali (M1) | B1, B2, B8, presets; official A2 / A5 runs |

The ring: M3 → M2 → M4 → M1 → M3 (each member validates the next one's work).

**What the validator does (for every step):**

1. Checks from the git history that the pass rules were committed **before** the run.
2. Reruns the check **from a clean checkout** with the committed script, config and seed, on their own machine.
3. Compares the numbers with the gate report (same numbers, or explains the difference).
4. Reads the code for the step's main formula (one page, not the whole PR).
5. Adds a signed line to the gate report: `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`.
6. Approves the PR. **A Phase B PR is merged only with its validator's approval.**

**Delivery rules (the same for everyone):**

- Each member writes **one status line per day** in `docs/PHASE_B_STATUS.md` (done / doing / blocked).
- A task that is more than **one day late without a status line** is handed to another member.
- The report's **contribution table** (section 8) lists, per step and chapter, who built it, who validated it,
  and who wrote it. It is filled in from the git history and the signed lines, not from memory.

# 5. Who does what

| Member | Builds | Validates | Report (section 8) |
|---|---|---|---|
| **Mohammad Maali (M1)** | B6 measurements on BLUE / WIFI / BOTH (bands, floors, burst statistics); carried-over whole-dataset checks; A4 known-message fit; in-band SNR | M3's work | Ch 2.3, Ch 3.5 |
| **Mohammad Ghabboun (M2)** | B3 fading, B4 echoes, B5 extra noise (with the 12-bit rounding); A6 new-recordings test | M4's work | Ch 2.2, Ch 3.3, Ch 3.6 (B3–B5) |
| **Abdelhamid (M3)** | Phase B skeleton (first); B1 distance, B2 shadowing, B8 packet loss; scenario presets; labels; official A2 / A5 runs | M2's work | Ch 1, Ch 3.1, Ch 3.4, Ch 3.6 (B1, B2, B8); compiles the report |
| **Ahmad Milhem (M4)** | B6 data (download + condition BLUE / WIFI / BOTH, catalog); A1 rerun + noise-shape test; the self-check runner | M1's work | Ch 2.1, Ch 3.2, Ch 3.7, Ch 4 |

# 6. Working in parallel

Abdelhamid first makes a **skeleton PR** on a new branch `phaseB` (from `main`): one file per layer in
`src/swarmrf/scenario/`, agreed function names, settings all **off** by default (output unchanged), new label
columns, a scenario-preset format, the gate-report template with the validator sign-off line, and
`docs/PHASE_B_STATUS.md`. Then everyone fills in their own file.

| File | Functions | Owner |
|---|---|---|
| `scenario/geometry.py` | `draw_positions(cfg, rng)`, `distance(a, b)` | M3 |
| `scenario/pathloss.py` | `path_loss_db(d_m, fc, model)`, `snr_from_distance(...)` | M3 |
| `scenario/shadowing.py` | `shadow_db(link, t, cfg, rng)` | M3 |
| `scenario/fading.py` | `rician_gain(k_db, rng)`, `apply_echoes(msg, taps, fs)` | M2 |
| `scenario/extra_noise.py` | `raise_floor(iq, rise_db, model, rng)` | M2 |
| `scenario/loss.py` | `packet_error_rate(snr_db, n_bits)`, `received(...)` | M3 |
| `scenario/presets.py` | scenario files (`configs/scenarios/*.yaml`) | M3 |
| `realism/measure.py` (B6 additions) | burst statistics per recording | M1 |

# 7. One-week timeline

| Date | Build | Validate | Report |
|---|---|---|---|
| **Sat 20 Dec** | skeleton merged; BLUE / WIFI / BOTH downloads started; design points agreed | pass rules for every layer written and committed | chapter outlines agreed (section 8) |
| **Sun 21 Dec** | everyone builds their layer + V1 tests | carried-over Phase A checks: rules committed | Ch 1 and Ch 2 drafts started |
| **Mon 22 Dec** | layers finished; PRs opened | validators rerun V1 of each PR and sign off | Ch 2 drafts done |
| **Tue 23 Dec** | real-data and range checks per layer | validators rerun them | Ch 3 drafts started |
| **Wed 24 Dec** | fixes; scenario presets | whole-dataset checks per scenario (frozen run) | Ch 3 drafts done |
| **Thu 25 Dec** | carried-over checks finished | validators sign every gate report | each chapter read by its validator |
| **Fri 26 Dec** | `phaseB → main` | Phase B status page | report compiled (Abdelhamid); contribution table filled |

This week is tight. If a layer is not validated by **Thu 25 Dec**, it is left out of the scenarios and stated
as a limit; it is not merged as "validated".

# 8. The Project-1 report (KASIT handbook, research-based project)

Structure from the KASIT Graduation Project Handbook (Appendix M). Project-1 for a research-based project covers
chapters 1–3; chapter 4 (system design) is optional and we include it because the project produces a pipeline.

| Part | Content | Writer | Reviewed by |
|---|---|---|---|
| Front matter | cover, title page, abstract, acknowledgements, contents, lists of figures, tables, abbreviations | M3 (compiles; each member sends their abbreviations and figures) | M1 |
| **Ch 1 Introduction** | motivation, problem statement, aim and objectives, scope, software and hardware, limitations, expected output, schedule, report outline | M3 | M1 |
| **Ch 2 Background and literature review** | | | |
| 2.1 | RF drone detection and datasets (DroneRF, DroneDetect, RadioML, TorchSig), what they lack for swarms | M4 | M2 |
| 2.2 | drone and swarm communication (MAVLink, PX4 rates, TDMA, RFC 5148 jitter, ACK and resend) | M2 | M3 |
| 2.3 | receiver noise, channel models (3GPP, AERPAW) and validating synthetic RF data | M1 | M4 |
| 2.4 | comparison table of related work and the gap we address | all (one row each), compiled by M3 | M1 |
| **Ch 3 Proposed research methodology** | | | |
| 3.1 | flowchart of the full pipeline; tools and environment | M3 | M1 |
| 3.2 | dataset collection and pre-processing (DroneDetect subsets, conditioning, activity masks, gaps, overlay) | M4 | M2 |
| 3.3 | message protocol and modulation (message types, framing, QPSK / RRC) | M2 | M3 |
| 3.4 | traffic rules, message insertion and labels | M3 | M1 |
| 3.5 | Phase A realism: measurements, background, loudness, frequency shift, receiver flaws, 12-bit rounding | M1 (A0, A1 with M4), M2 (A3, A4, A6), M3 (A2, A5) | rotation of section 4 |
| 3.6 | Phase B environment layers and scenarios | each layer's builder | rotation of section 4 |
| 3.7 | the validation protocol (V1–V5, real-vs-real margin, controls, statistics, independent validation) | M4 (with M1) | M2 |
| **Ch 4 System design** (optional) | pipeline architecture, data flow, configuration, file formats (labels, insertion log, measurement files) | M4 | M2 |
| References | one shared reference list; each member adds their sources in the same style | all, compiled by M3 | — |
| **Contribution table** | per step and chapter: built by, validated by, written by | M3, from the git history and signed lines | all |

**Writing focus: the problem and the algorithms.** The report is judged on what problem we solve and how.
Keep background short and put the weight on chapter 1's problem statement and chapter 3's algorithms.

- **Ch 1, problem statement (the core of the report):** no public RF dataset has drone-to-drone (swarm)
  messages; real swarm captures are expensive and rare; a simulated dataset is only useful if it is
  *realistic and validated*, so detectors trained on it do not learn shortcuts. State the research questions
  and how each one is answered (chapter 3 section and its validation).
- **Ch 2:** only what the problem needs: what existing datasets and methods cover, and the gap (table 2.4).
- **Every section of Ch 3 uses the same four parts:**
  1. **Problem:** what goes wrong without this step (with a number from our data where possible).
  2. **Algorithm:** the steps as numbered pseudocode, the equations (e.g. path loss, Rician gain, SNR
     scaling, QPSK packet error rate), inputs and outputs.
  3. **Parameters:** every value with its source (measured on our recordings, a standard, or a paper).
  4. **Validation:** the checks (V1–V5) and the result, with a link to the gate report.
- **Algorithms to write out in full** (one per step): activity mask and gap finding; overlay; message framing
  and QPSK / RRC modulation; traffic rules (timers with RFC 5148 jitter, TDMA, ACK and resend); band finding
  and noise floor; one-real background; loudness (`scale_to_snr`); frequency shift; receiver flaws;
  12-bit rounding and re-snap; each Phase B layer (B1–B6, B8); the labelling rules (50% rule,
  `overlaps_band`); the validation statistics (real-vs-real margin, block bootstrap, permutation test).

**Format (handbook):** Times New Roman 12 pt (10 pt for captions, tables and footnotes); one font style; chapter
headings centred, bold capitals, at most 14 pt; sub-headings left, 12 pt; line spacing 2.0; fully justified;
figures and tables numbered per chapter (Figure 3.1, Table 3.1); preliminary pages in lower-case Roman numerals,
main text in Arabic numerals, centred. A draft of chapter 3 already exists (`Chapter3_Methodology.docx`); it is
the starting point for sections 3.1–3.4.

# 9. Carried over from Phase A (first tasks)

See `docs/validation/PHASE_A_STATUS.md`. Each one follows the rotation of section 4.

1. Official A2 and A5 runs on the 12 recordings (M3; validated by M1).
2. Whole-dataset shortcut checks (M1; validated by M4).
3. A1 rerun with the committed script + noise-shape test (M4; validated by M2).
4. A6 new-recordings test with the unused files in `FY.zip` (M2; validated by M3).
5. A4 known-message fit; in-band SNR per recording (M1; validated by M4).

# 10. Design points to agree on 20 Dec (before the skeleton)

1. **Extra noise (B5) vs 12-bit rounding:** today the rounding only touches our messages; noise on the whole
   signal needs the whole stream rounded once, after the noise.
2. **SNR label with extra noise:** `msg_snr_db` must say whether it is over the receiver noise or over the raised
   floor (Phase A decision: over the receiver noise; the raised floor would then be reported like the SINR).
3. **Which BLUE / WIFI / BOTH files:** the same drones, flight mode and runs as the 12 CLEAN recordings.

# 11. Limits we expect to state

- Channel values come from 3.4–3.6 GHz measurements and 3GPP models, converted to 2.44 GHz.
- The DroneDetect recordings' own geometry (distance, environment) is unknown.
- The Wi-Fi / Bluetooth devices in the BLUE / WIFI recordings are unknown.
- More drones (B7) is left for a later phase.
- The dataset stays **simulated**: realistic for this receiver and these value ranges.

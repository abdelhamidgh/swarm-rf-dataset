# Gate report: A3 frequency shift

Owner: Mohammad Ghabboun (Member 2) · Pass rules written: 2026-12-13, before any check was run ·
**Rerun with the shipped pipeline: section 6**, 2027-01-01, PASS, not yet validated ·
**Result that counts: second run**, 2026-12-13 · Code: commit `b599e45` · Config and seeds: sections 1 and 1b ·
Numbers: `A3_freq_shift_evidence.json` · Script: `scripts/validate_freq_shift.py`

**The step.** Every real transmitter's crystal clock is slightly off, so its signal sits slightly above or
below the intended frequency. Each drone (and the GCS) gets one fixed offset per pair, drawn uniformly
within ±20 ppm (`freq_shift_ppm: 20`, up to ±48.75 kHz at 2437.5 MHz). Each message also starts at a random
carrier phase, because a radio's carrier phase is not reset to zero for every packet.

## 1. Pass rules (written BEFORE running)
| Check | Metric | Pass rule |
|---|---|---|
| V1a known truth | set shift vs measured shift, against the clean copy | all of the V1a rules below |
| V1b blind measurability | 95th percentile of \|error\|, estimator sees only the noisy message | ≤ 100 Hz at 10, 20 and 30 dB SNR (0 dB is reported, not judged) |
| V1c real pipeline | blind estimate vs the logged `freq_shift_hz` of every inserted message | all of the V1c rules below |
| V2 held-out real | N/A in Phase A | see section 5 |
| V3 real-vs-real margin | N/A in Phase A | see section 5 |
| V4 negative control | the V1c checker on four deliberately broken versions | each must FAIL V1c |
| V5 ablation | N/A in Phase A | see section 5 |

**V1a.** Shifts: ±100, ±1000, ±24375, ±48750 Hz and 1000 random ones from U(−48750, +48750) Hz. Signals:
a unit complex tone and one message of each of the 5 types. Estimator: least-squares line through
`unwrap(angle(y * conj(x)))` over the samples with |x| > 0.3 × rms (slope = shift, intercept = start phase).
PASS if, for every case:
- |error| < 1% of |shift| **and** < 1 Hz;
- start phase recovered within 1e-3 rad;
- relative change of mean power < 1e-5, and max | |y| − |x| | < 1e-6;
- length unchanged, output is complex64;
- shift 0 with phase 0 returns the very same object.

**V1b.** Estimator: `z = y**4` in complex128 (removes the QPSK data, leaves a line at 4 × shift), FFT
zero-padded 16×, search |f| ≤ 4 × 60 kHz, parabolic peak interpolation, divide by 4. 500 messages (random
types) per SNR in {0, 10, 20, 30} dB, shift U(±48750) Hz, phase U(0, 2π), white Gaussian noise. SNR = mean
message power / total noise power in the full 60 MHz band. Seed 2026.

**V1c.** The real pipeline (`assembly.run_batch`) with `freq_shift_ppm: 20`, `background_mode: both_real`,
every other Phase A step off. Two builds: seed 7 with `traffic_mode: simulated` (GCS included) and seed 8 with
`traffic_mode: per_gap`. For every inserted message, `pkt_start:pkt_end` is cut from the final stream and the
shift is estimated blind (V1b estimator). Messages that touch a real burst (either activity mask) are counted
and excluded. PASS if:
1. ≥ 99% of the remaining messages (both builds together) are within 200 Hz of their logged `freq_shift_hz`;
2. every (build, pair, sender) has exactly one logged offset;
3. Kolmogorov-Smirnov test of the offsets vs U(−20, +20) ppm: p > 0.01. One value per
   (build, pair, sender): the **median of the blind estimates**, not the log. With fewer than 20 values the
   test is reported as underpowered and V1c cannot be judged.

**V4.** Broken versions, made inside the validation script only, never in `src`, judged on the seed 7 build
with the same three rules:
(a) step off (ppm 0); (b) sign flipped; (c) ppm × sample rate instead of ppm × carrier frequency;
(d) a new offset for every message. Each must FAIL.

*Why rule 3 matters:* in (a) and (c) the log agrees with the (wrong) signal, so rules 1 and 2 alone would pass.
Only the spread test can catch them, and it needs at least 20 values. That is why V1c uses all available
recordings and measures the spread from the signal.

## 1b. Pass rules added after the first run (13 Dec)
A review of the first run found gaps in the checks. The rules below were written **after** the first results
(section 3, "First run") and **before** the second run. No rule in section 1 was changed.

| Added check | Why it was added | Pass rule |
|---|---|---|
| **V1d start phase in the final signal** | the first run never looked at the start phase in the finished signal, so a missing or constant start phase would have passed | rules 1-2 below |
| **V4 (e), (f)** | no broken version tested the start phase | each must FAIL V1d |
| **V1e spread of the offset draw** | 54 offsets are too few: a wrong range of ±15 ppm would be caught only about 3% of the time, ±25 ppm about 7% | rules below |
| **V1c for every recording** | the protocol asks for results per recording with 95% intervals | ≥ 99% within 200 Hz in **every** recording |
| **V1f range test** | only the ±20 ppm setting was run through the pipeline | V1c rules 1-3 pass at 5, 10 and 25 ppm too |

**V1d.** Same builds as V1c. The clean message given to the chain is kept, and the start angle is the intercept of
a line fitted to the phase of `y * conj(x)`: strongest FFT line first, then a weighted fit over 32 blocks. The
fit uses the clean message but never the logged values. PASS if:
1. ≥ 99% of messages are within 0.05 rad of their logged `start_phase_rad`;
2. KS test of the **measured** start angles vs U(0, 2π): p > 0.01.

**V4 (e), (f).** (e) every message starts at phase 0, and the log says so; (f) the log has a random start phase
but the signal does not.

**V1e.** 20,000 offsets drawn by the real `MessageChain` (10,000 pairs × 2 senders), seeded like `run_batch`, seed
2026. PASS if the KS test vs U(−20, +20) ppm gives p > 0.01 **and** the same test catches wrong ranges of ±15
and ±25 ppm in ≥ 99% of 200 simulated repeats. Detection of ±19 and ±21 ppm is reported, not judged.

**Per recording.** A recording's messages are those of every pair it is part of. The 95% intervals come from a
block bootstrap (2,000 repeats, seed 2026); one block = all messages of one sender in one pair of one build,
because they share one offset. A pair counts for both of its recordings, so recordings are not fully
independent of each other.

**V1f.** One `simulated` build per value, each with its own seed so the draws are not scaled copies of each
other: 5 ppm (seed 9), 10 ppm (seed 10), 25 ppm (seed 11). The blind estimator searches up to 1.3 × the largest
possible offset when that is above its usual 60 kHz (only at 25 ppm).

**Code changed between the two runs.** In the first version all random draws of a pair came from one stream, so
drone 2's offset depended on how many messages drone 1 had already sent. Each sender now has its own stream.
The offsets of the second run are therefore different from the first run's, and every check is run again.

## 2. Data
- V1a, V1b: synthetic only (our own messages, `protocol/messages.py`).
- **Second run (the result that counts): the team's 12 DroneDetect recordings**, two for each of 6 drone models,
  2 s each at 60 MS/s: `AIR_0010_00`, `AIR_0010_01`, `DIS_0010_00`, `DIS_0010_01`, `INS_0010_02`, `INS_0010_03`,
  `MIN_0010_00`, `MIN_0010_01`, `MA1_0010_00`, `MA1_0010_01`, `MAV_0010_00`, `MAV_0010_01`. Checked before use:
  full length, finite, 100% of values on the 12-bit grid. The team's notes name 10 of the 12; for the Mavic
  Mini they only say "two recordings", so `MIN_0010_00` and `MIN_0010_01` are **assumed**.
- **The data set changed between the runs** (13 Dec, decided by Member 2 before the second run): the first run
  used 9 recordings, 5 of which are not in the team's set. The pass rules are the same.
- First run, V1c and V4: 9 DroneDetect recordings of 5 drone models, 2 s each at 60 MS/s: `AIR_0001_00`, `INS_0001_00`,
  `MA1_0001_00`, `MAV_0001_00`, `PHA_0001_00`, `MA1_0010_00`, `MA1_0010_01`, `MAV_0010_00`, `MAV_0010_01`.
- None is held out: no value of this step is measured from the recordings. They are only the real background
  under the messages.
- Statistical unit: one drone's draw in one pair, not one message.

## 3. Results: second run (the result that counts)
The team's 12 recordings, the corrected code, and the rules of sections 1 and 1b.

| Check | Data | Value | Tolerance | Result |
|---|---|---|---|---|
| V1a shift error | 6,048 cases | worst 0.010 Hz, 0.0002% | < 1 Hz and < 1% | PASS |
| V1a phase, loudness, length, type, off | same | phase 4.2e-6 rad, power 1.7e-9, amplitude 3.6e-7, rest correct | section 1 | PASS |
| V1b 95th percentile error at 10 / 20 / 30 dB | 500 messages each | 22.6 / 16.9 / 16.9 Hz | ≤ 100 Hz | PASS |
| V1b at 0 dB | 500 messages | 128.2 Hz | not judged | reported |
| V1c rule 1: within 200 Hz of the log | 7,390 messages, 55 pair builds | 100% (median 6.9 Hz, 95th percentile 23.1 Hz, worst 101.4 Hz) | ≥ 99% | PASS |
| V1c rule 2: one offset per sender | 138 senders | 138 of 138 | all | PASS |
| V1c rule 3: spread is uniform ±20 ppm | 138 offsets, −19.7 to +19.9 ppm | KS distance 0.066, p = 0.56 | p > 0.01 | PASS |
| V1d rule 1: start phase within 0.05 rad | 7,390 messages | 100% (median 0.0016 rad, worst 0.020 rad) | ≥ 99% | PASS |
| V1d rule 2: start phases are uniform | same | KS distance 0.009, p = 0.56 | p > 0.01 | PASS |
| V1e spread of the draw | 20,000 offsets | KS distance 0.005, p = 0.77 | p > 0.01 | PASS |
| V1e catches a wrong range | 200 repeats each | ±15: 100%, ±25: 100% (±19 and ±21: 100%, reported) | ≥ 99% | PASS |
| V1f at 5 / 10 / 25 ppm | 775 / 749 / 754 messages, 84 offsets each | 100% within 200 Hz; spread p = 0.50 / 0.62 / 0.16 | as V1c | PASS |

No message touched a real burst, so none was excluded.

**Per recording** (95% block-bootstrap intervals; every recording is at 100% for both limits, PASS):

| Recording | Messages | Blocks | Within 200 Hz and 0.05 rad | Median shift error, Hz (95%) | Median phase error, mrad (95%) |
|---|---|---|---|---|---|
| `AIR_0010_00` | 1,590 | 30 | 100% | 6.5 (5.8 to 7.2) | 1.3 (1.1 to 1.8) |
| `AIR_0010_01` | 1,638 | 30 | 100% | 6.2 (5.7 to 7.1) | 1.1 (0.9 to 1.6) |
| `DIS_0010_00` | 1,600 | 33 | 100% | 10.4 (9.5 to 11.3) | 3.7 (3.5 to 4.1) |
| `DIS_0010_01` | 1,442 | 15 | 100% | 6.5 (6.4 to 6.8) | 1.6 (1.4 to 1.8) |
| `INS_0010_02` | 236 | 5 | 100% | 6.7 (5.6 to 7.5) | 1.9 (1.7 to 2.6) |
| `INS_0010_03` | 1,724 | 35 | 100% | 7.7 (7.3 to 8.5) | 2.9 (2.6 to 3.4) |
| `MIN_0010_00` | 1,726 | 30 | 100% | 6.5 (5.9 to 7.3) | 1.4 (1.1 to 2.0) |
| `MIN_0010_01` | 1,864 | 30 | 100% | 6.7 (6.0 to 7.3) | 1.4 (1.2 to 1.9) |
| `MA1_0010_00` | 1,966 | 35 | 100% | 6.3 (5.9 to 7.1) | 1.2 (0.9 to 1.6) |
| `MA1_0010_01` | 295 | 5 | 100% | 6.5 (5.9 to 8.0) | 1.6 (1.6 to 1.9) |
| `MAV_0010_00` | 400 | 23 | 100% | 6.9 (6.2 to 7.9) | 2.1 (1.8 to 2.7) |
| `MAV_0010_01` | 299 | 5 | 100% | 6.3 (5.6 to 6.9) | 1.7 (1.6 to 2.6) |

- `DIS_0010_00` has a clearly larger error than the others (about 10 Hz instead of 6-8 Hz), still far inside the
  limit. Its quiet background is probably the loudest relative to our messages; this was not tested here.
- `INS_0010_02`, `MA1_0010_01` and `MAV_0010_01` rest on 5 blocks only (they are in few pairs), so their intervals
  are rough.

**Negative controls (V4, seed 7 build: 753 messages, 84 offsets).** All six were caught:

| Broken version | Judged by | What failed |
|---|---|---|
| (a) step off | V1c | spread, p = 6e-20 |
| (b) sign flipped | V1c | 0% within 200 Hz |
| (c) ppm × sample rate | V1c | spread, p = 6e-19 |
| (d) new offset per message | V1c | one offset per sender, and the spread of the medians, p = 4e-5 |
| (e) start phase always 0 | V1d | spread of the start phases, p = 1e-175 |
| (f) start phase logged, not applied | V1d | 1.9% within 0.05 rad |

**Step off = no change.** With the default settings, four demo builds (both traffic modes, backgrounds `zero` and
`both_real`; 1,920 examples) are bit-identical to `phaseA` at `ce3e31a`: samples, labels and insertion log.

**An interrupted attempt.** A run started at 18:24 on 13 Dec (code `8d6aab6`) stopped after V1a, V1b and V1e because
the old recordings had been removed. Those three checks gave the same numbers as above. No result based on
recordings was produced.

## 3b. Results: first run (old code, 9 recordings; kept for the record)
Code: commit `9383357`. Its evidence file is in the git history (commit `ae5be98`).

| Check | Data | Value | Tolerance | Result |
|---|---|---|---|---|
| V1a shift error | 6,048 cases (tone + 5 message types) | worst 0.010 Hz, 0.0002% | < 1 Hz and < 1% | PASS |
| V1a start phase | same | worst 4.2e-6 rad | < 1e-3 rad | PASS |
| V1a loudness | same | power change 1.7e-9, amplitude 3.6e-7 | < 1e-5, < 1e-6 | PASS |
| V1a length, type, off = same object | same | all correct | all | PASS |
| V1b 95th percentile error, 10 dB | 500 messages | 22.6 Hz | ≤ 100 Hz | PASS |
| V1b 95th percentile error, 20 dB | 500 messages | 16.9 Hz | ≤ 100 Hz | PASS |
| V1b 95th percentile error, 30 dB | 500 messages | 16.9 Hz | ≤ 100 Hz | PASS |
| V1b 95th percentile error, 0 dB | 500 messages | 128.2 Hz | not judged | reported |
| V1c rule 1: within 200 Hz of the log | 2,522 messages, 21 pair builds | 100% (median error 6.3 Hz, worst 33.8 Hz) | ≥ 99% | PASS |
| V1c rule 2: one offset per sender | 54 senders | 54 of 54 | all | PASS |
| V1c rule 3: spread is uniform ±20 ppm | 54 offsets, −19.9 to +19.0 ppm | KS distance 0.172, p = 0.073 | p > 0.01 | PASS |

No message touched a real burst, so none was excluded. Every one of the 18 different pairs is at 100% within
200 Hz (per-pair numbers are in the JSON). Alone, the seed 8 build has only 18 offsets, so its spread test is
underpowered; rule 3 is judged on both builds together, as written in section 1.

**Negative controls (V4, seed 7 build: 327 messages, 36 offsets).** All four were caught:

| Broken version | Rule 1 (within 200 Hz) | Rule 2 (one offset) | Rule 3 (spread) | Result |
|---|---|---|---|---|
| (a) step off | 100% | ok | **fails**, p = 8e-9 | FAIL, as required |
| (b) sign flipped | **0%** | ok | ok, p = 0.20 | FAIL, as required |
| (c) ppm × sample rate | 100% | ok | **fails**, p = 2e-8 | FAIL, as required |
| (d) new offset per message | 100% | **fails** | ok, p = 0.047 | FAIL, as required |

**Extra look, not a pass rule (done after the results).** p = 0.073 is a pass but not far from the limit, so the
offset draw was repeated for 60,000 senders with the pipeline's own seeding: KS distance 0.005 (the
distribution is within 0.5% of uniform), standard deviation 11.55 ppm (expected 11.55). The 0.172 comes from
having only 54 offsets.

**Reproducibility.** The whole run was done twice with identical numbers. Between the runs only a label in the
script changed: a build with too few offsets now says "cannot be judged" (null) instead of "false". The pass
rules were not changed after the first run.

## 4. Verdict
**PASS** (second run) for V1a-V1f and V4: the step applies exactly the shift and start phase it logs, with one fixed
offset per sender per pair. V2, V3 and V5 are not applicable in Phase A, so this report makes **no claim** that the
range matches real drones.

**A3 must be run again** when `one_real` (A1), loudness (A2) and the receiver flaws (A4) are built: these checks used
the `both_real` background and the same fixed power for every message.
*(Update 2027-01-01: done, see section 6.)*

## 5. Measured vs assumed
- **Measured from the data:** nothing. V1a–V1c and V4 show that the step does what it says. They do **not**
  show that ±20 ppm is the right range for real drones.
- **Assumed: the range, uniform within ±20 ppm per drone.** Sources:
  - Keysight's 802.11 help page: ±25 ppm maximum for 802.11b/g and ±20 ppm for 802.11a. The number is for the
    symbol clock, and the page says the carrier must come from the same oscillator.
    (https://helpfiles.keysight.com/csg/89600B/Webhelp/Subsystems/wlan-ofdm/content/ofdm_symtblerrdata_symclkerr.htm)
  - Givehchian et al., *Practical Obfuscation of BLE Physical-Layer Fingerprints on Mobile Devices*: 1,000 real
    2.4 GHz BLE devices, bell-shaped, standard deviation 9.12 kHz ≈ 3.7 ppm.
    (https://wcsng.ucsd.edu/files/phy-obf.pdf)
  - *Wireless Fingerprinting via Deep Learning: The Impact of Confounding Factors*: a network trained only at
    exactly ±20 ppm fails on smaller offsets. (https://arxiv.org/pdf/2002.10791)
- **How to state it:** ±20 ppm is the usual oscillator tolerance. Measured 2.4 GHz devices cluster closer to
  zero, so our range is deliberately wider than typical. It is not the widest legal range (802.11b/g allows
  ±25 ppm). There is no drone measurement yet (planned: DRFF-R2, 26 DJI drones).
- **Why V2, V3 and V5 are N/A:** our protocol is invented, so there is no real carrier of it to compare with.
- **Assumed: the start phase**, uniform in 0–2π and independent for every message.
- **A new offset in every pair:** a recording that is used in several pairs gets a new offset in each one, although one
  real drone keeps its crystal. This gives more variety, and is a design choice, not a measurement.
- **Left out, stated as limits:** Doppler (≤ 0.13 ppm at 40 m/s), drift of the offset within a recording (2 s),
  phase noise, and the matching error of the symbol clock (it comes from the same crystal).
- **Separate risk for the team:** before the shift, every message sits at exactly 0 Hz, the receiver's centre.
  ±48.75 kHz is small next to the ~4 MHz message width, so a model could still learn "energy at the centre"
  as a shortcut. This step does not remove that risk.

## 6. Rerun with the pipeline as it ships (rules written 2027-01-01, before any run)
Owner: Mohammad Ghabboun (Member 2) · Validator: Abdelhamid (Member 3) ·
Script: `scripts/validate_freq_shift_shipped.py` · Numbers: `A3_freq_shift_shipped_evidence.json`

**Why.** Section 4 asks for this rerun: the December checks used `both_real` and one fixed message power, without
receiver flaws or rounding. Here the settings are those of `scripts/build_final.py` (`version_config`): `one_real`,
20 dB over recording A's noise floor, receiver flaws on, 12-bit rounding on A's codes (with the re-snap of B),
`freq_shift_ppm: 20`, `traffic_mode: simulated`.

**Not repeated.** V1a, V1b and V1e test the shift function, the blind estimator and the offset draw alone. Their
code (`transmit.py`, `messages.py`, `MessageChain.shift_hz` and `start_phase`) is unchanged since `b599e45`. V1f
(5, 10, 25 ppm) is not repeated because the dataset uses 20 ppm only. V2, V3, V5 stay N/A (section 5).

### 6.1 Builds
The 12 recordings of section 2, in the order of the final build. The background around a message is always
recording A's.

| Build | Settings | Seed | Pairs |
|---|---|---|---|
| main | base | 20270101 (new) | all (27) |
| shipped | base, the final dataset's own pair list | 20261229 | 2 per recording (9) |
| countryside, city, open_field | the scenario presets | 20261229 | the same 9 |
| V4 (a)-(f) | base, one thing broken | 20270101 | 2 per recording (10) |

### 6.2 What is measured
- **Message alone:** the final stream minus the background before our messages, over the message's samples. It holds
  our message after every step, plus the rounding error. The shift and start phase come from a line fitted to the
  phase of `y * conj(x)` (strongest FFT line, then a weighted fit over 32 blocks, as in V1d), x = the clean message
  given to the chain. Logged values are never used to measure.
- **As received:** the blind estimator of V1b on the final stream, as in V1c.

### 6.3 Pass rules
| Check | Pass rule | Judged on |
|---|---|---|
| S1 shift, message alone | ≥ 99% of **all** messages within 200 Hz of their log, overall **and** for every background recording with at least 30 messages | main, shipped, the 3 scenarios |
| S2 shift, as received | ≥ 99% within 200 Hz, among messages that touch no drone burst and have `overlaps_band` = False. Fewer than 100 such messages: cannot be judged, not a pass | main, shipped |
| S3 start phase, message alone | ≥ 99% within 0.05 rad of the log, **and** KS test of the measured phases vs U(0, 2π) p > 0.01 | main, shipped |
| S4 offsets | exactly one logged offset per (pair, sender), **and** KS test vs U(−20, +20) ppm p > 0.01, one value per (pair, sender): the median of the measured shifts, message alone. Fewer than 20 values: cannot be judged, not a pass | main, shipped (one offset per sender also in the scenarios) |
| V4 negative controls | (a) step off, (b) sign flipped, (c) ppm × sample rate, (d) new offset per message must FAIL S1 or S4; (e) start phase always 0, (f) start phase logged but not applied must FAIL S3 | the V4 builds |

The rerun passes only if every row passes. The four KS tests each fail about 1% of the time by pure luck; a failure
still counts, and there is no second seed.

**Reported, not judged:** S2 without the exclusions (the December rule); S2 and the start phase in the scenarios; the
shares of messages excluded, with and without a known band state; the mean turn of the start phase per background
recording next to its prediction; the real chain on the ten V4 pairs (from the main build); 95% block-bootstrap
intervals per background recording (one block = one sender in one pair).

### 6.4 What is different from December, and why
- **S2 leaves out messages that share their frequencies with another signal.** Member 1's measurement files show a
  band over our messages' ±2.1 MHz in INS_0010_02 / _03 (−5.74 to +3.63 MHz, on 80% / 77% of the time) and
  MIN_0010_00 / _01 (−2.46 to −1.05 MHz, 14% / 24%). Our messages are now 20 dB over the receiver noise only, so
  such a signal can be stronger than the message and spoil the blind estimate even when the step is right. S1 was
  added so that these messages are still checked.
- **S3 uses the message alone,** so no message is left out. The measured I/Q imbalance turns every message by a small
  fixed angle, `atan2(g sin φ, 1 + g cos φ)`: at most 0.011 rad with the measured values. This was calculated before
  the run; the limit stays at 0.05 rad.
- **The scenarios are judged on the shift only:** fading and echoes turn the phase on purpose (B3, B4).
- **Per recording = per background recording A** (December: both recordings of a pair).
- The old script cannot run on today's `main`: its wrapper of `MessageChain.apply` does not accept the destination and
  start sample that the pipeline now passes. Only that wrapper is corrected.

**Known before the run (no signal data used):** the number of pairs per seed, the band values and imbalance values
above (committed files).

### 6.5 Results (frozen run, 2027-01-01)
Rules: commit `0493d5a`. Code: commit `58d69b7`, no uncommitted changes. One run, 48 minutes with `--jobs 2`; its
results are the ones below, and nothing was changed or repeated after it.

| Check | Build | Value | Result |
|---|---|---|---|
| S1 shift, message alone | main | 721 of 721 messages within 200 Hz (median 0.6 Hz, worst 7.8 Hz) | PASS |
| | shipped | 246 of 246 (median 0.6 Hz, worst 6.4 Hz) | PASS |
| | countryside | 246 of 246 (median 1.8 Hz, worst 19.7 Hz; SNR +1.4 to +39.7 dB) | PASS |
| | city | 246 of 246 (median 4.0 Hz, worst 51.5 Hz; SNR −1.9 to +39.8 dB) | PASS |
| | open_field | 246 of 246 (median 0.8 Hz, worst 9.8 Hz; SNR +8.5 to +38.4 dB) | PASS |
| S2 shift, as received | main | 633 of 633 (median 5.3 Hz, worst 28.2 Hz); left out: 51 band on, 37 band unknown, 0 burst | PASS |
| | shipped | 220 of 220 (median 4.9 Hz, worst 28.4 Hz); left out: 23 band on, 3 band unknown, 0 burst | PASS |
| S3 start phase | main | 100% within 0.05 rad (median 0.008, worst 0.013); spread p = 0.57 | PASS |
| | shipped | 100% within 0.05 rad (median 0.008, worst 0.014); spread p = 0.83 | PASS |
| S4 offsets | main | one per sender; 81 offsets, −19.9 to +20.0 ppm, KS distance 0.105, p = 0.31 | PASS |
| | shipped | one per sender; 27 offsets, −15.3 to +19.5 ppm, KS distance 0.117, p = 0.81 | PASS |
| | the 3 scenarios | one offset per sender | PASS |

**Per background recording (S1, S3; main build, and shipped where the main build has none).** All messages are inside
both limits. Intervals: 95% block bootstrap.

| Background | Messages | Blocks | Median shift error, Hz (95%) | Phase turn measured / predicted, mrad |
|---|---|---|---|---|
| `AIR_0010_00` (borrowed mirror) | 164 | 18 | 0.50 (0.42 to 0.64) | 7.5 / 7.6 |
| `AIR_0010_01` | 156 | 18 | 0.47 (0.41 to 0.60) | 7.6 / 7.6 |
| `DIS_0010_00` | 105 | 12 | 0.50 (0.44 to 0.70) | 8.9 / 9.0 |
| `DIS_0010_01` | 107 | 12 | 0.56 (0.48 to 0.71) | 10.6 / 10.6 |
| `INS_0010_02` | 27 (not judged alone) | 3 | 1.24 (0.87 to 1.74) | 9.8 / 9.6 |
| `INS_0010_03` | 28 (not judged alone) | 3 | 0.96 (0.30 to 3.20) | 9.8 / 10.1 |
| `MA1_0010_00` | 52 | 6 | 1.14 (0.84 to 1.41) | 8.0 / 8.0 |
| `MA1_0010_01` (shipped build) | 27 (not judged alone) | 3 | 1.37 (0.80 to 1.50) | 7.6 / 7.4 |
| `MIN_0010_00` | 82 | 9 | 1.98 (1.39 to 2.22) | 8.4 / 8.5 |

**Negative controls (V4, 266 messages, 30 offsets each).** All six were caught:

| Broken version | Judged by | What failed |
|---|---|---|
| (a) step off | S1, S4 | spread of the offsets, p = 2e-7 |
| (b) sign flipped | S1, S4 | 0% within 200 Hz |
| (c) ppm × sample rate | S1, S4 | spread of the offsets, p = 4e-7 |
| (d) new offset per message | S1, S4 | more than one offset per sender |
| (e) start phase always 0 | S3 | spread of the start phases, p below 1e-300 |
| (f) start phase logged, not applied | S3 | 0.8% within 0.05 rad |

Reported: the real chain on the same 10 pairs passes S1, S3 and S4 (spread of the offsets p = 0.057 with 30 offsets).

**Reported, not judged.**
- **The December rule (no band exclusion) gives 100% too:** 721 of 721 (main) and 246 of 246 (shipped). The worry in
  6.4 that another signal would spoil the blind estimate did **not** come true, so the exclusion made no difference to
  the verdict.
- Blind estimate in the scenarios: 100% (countryside, open_field) and 99.5% (city; one message off by 224 Hz).
- In countryside and city the received start phase does not follow the A3 log, as expected: fading and echoes turn it.
  In open_field (no fading, no echoes) it does, 100% within 0.05 rad.

### 6.6 Verdict
**PASS, not yet validated.** With `one_real`, the loudness step, the receiver flaws and the rounding on, every message
still has the shift and start phase that the log says, and one fixed offset per sender per pair. The receiver flaws turn
the start phase by 7 to 11 mrad, within 0.3 mrad of the prediction. The open point of section 4 is closed once the
validator signs 6.8.

### 6.7 Limits
- It shows that the step does what it says. It still makes **no claim** that ±20 ppm is the right range for drones.
- 9 of the 12 recordings were the background under messages. `MAV_0010_00` and `MAV_0010_01` never are, because of the
  pair order; `MIN_0010_01` was not in these two builds. INS_0010_02, INS_0010_03 and MA1_0010_01 have fewer than 30
  messages per build, so they count in the overall share but were not judged alone.
- The 12 extra recordings of the extra test set were not used.
- "Message alone" needs the background before insertion, which only the pipeline has. S2 is the check that uses the
  received signal alone.
- The shipped build repeats the final dataset's settings, seed and number of pairs (246 messages, as in
  `final_build/build_summary_part1.json`), but the published files themselves were not read.

### 6.8 Independent validation
Validator (not the owner): Abdelhamid (Member 3)
- Pass rules committed before the run (commit of the rules: `0493d5a`, of the run: `58d69b7`): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to 6.5 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

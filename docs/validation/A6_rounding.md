# Gate report: A6 12-bit rounding (`quantize`)

Owner: Mohammad Ghabboun (Member 2) · V1 run: 2026-12-15 · Commit: 8dc2f66 · Config: test fixtures in
`tests/test_quantize.py` · Seeds: 1-6 (fixed in the tests)

**Status: V1 PASS; V2-V5 not run yet (with Member 1).** The pass rules (section 1) were written and committed
(22fcccb) **before** any run. After Member 1 checks them they do not change; if a check fails, the code is
fixed, not the rule. One rule (F) is proposed for a change before any official V2 run, see section 3.

## 0. What the step does (short)
The real recordings are 12-bit: every value in a DroneDetect `.dat` file is exactly `code / 2048`, with
`code` a whole number. Our messages are smooth numbers. `quantize` rounds **only the samples where we added
something** (the stream after the messages are added differs from the stream before), on **recording A's own
codes**:

1. Convert back to A's codes, undoing `conditioning.normalize` with the average and spread stored in A's
   **converter file** (`configs/realism/converter/<recording>.json`, made once from the raw `.dat` by
   `scripts/measure_converter.py`).
2. **Fill in:** A's noise under the message was already rounded once. Its lost fine value is drawn inside
   the box of A's code, following the bell shape (Gaussian) of A's quiet noise (truncated normal).
3. Add our message and look the value up in A's **code table**: the measured box width of every code
   (empty codes have width 0, so they are never produced).
4. Clip at A's limits and convert back.

Every sample we did not touch is returned bit for bit. A touched sample where our message is too small to
cross a box edge returns A's own code.

Why: plain rounding would (a) put about 1 in 16 of our I values on codes this receiver never produces,
which a one-line counter could find, and (b) add a second rounding noise (+0.1 to 0.2 dB on the quiet
recordings).

## 1. Pass rules (written BEFORE running)

### V1 known truth (synthetic; automated tests in `tests/test_quantize.py`)
A **fake converter** with a known code table is used: in I every 16th code is empty plus 2 extra empty codes;
in Q every other code near the centre has half width; known limits, average and spread.
"Real path" = what a real receiver does: smooth noise + message, rounded once by the fake converter.
"Our path" = smooth noise rounded by the fake converter (the "recording"), then our message added and
`quantize` applied.

| # | Check | Pass rule |
|---|---|---|
| V1a | samples we did not touch | 100% bit-identical to the input |
| V1b | output on the 12-bit grid | 100% of output samples within 0.001 code of a whole code |
| V1c | empty codes | 0 output samples on any code of width 0 |
| V1d | rounding twice | `quantize` applied to its own output (same "before") changes 0 samples |
| V1e | units: undo `normalize` | codes recovered from `conditioning.normalize` output: 100% equal to the true codes |
| V1f | table measurement (`measure_converter`) | every code with >= 10,000 counts: abs. width error <= 0.05; empty codes found exactly (no miss, no false find) |
| V1g | noise level (fill-in) | white Gaussian noise, sd 1.5 codes, DC (11.3, 15.7) codes, 4M samples, band-limited message at +20 dB: noise power at > 10 MHz from the message, our path vs real path, abs. difference <= 0.03 dB (I+Q) |
| V1h | code use | code counts of the message region, our path vs real path: total-variation distance <= 0.005 (I and Q each) |
| V1i | clipping | values beyond the limits are set to the limits; the reported clipped count equals the true count exactly |
| V1j | refuses wrong input | background not on A's codes (Level 0 silent gaps, `both_real`, wrong converter file) -> clear error, nothing returned |
| V1k | off by default | `adc_bits: 0` returns the input unchanged; the default build is bit-identical to before |

Reasons for the numbers (set from statistics, not from results): V1f: 10,000 counts gives a 1% standard
error, so 0.05 is 5 standard errors. V1g: 4M samples give about 0.003 dB standard error; plain rounding is
expected to be about +0.15 dB off at sd 1.5 codes, so 0.03 dB is 10 standard errors and 5 times smaller than
the error we want to catch. V1h: with about 100 codes in use, sampling noise alone gives about 0.0025.

V1 negative control (must FAIL the same rules): plain rounding (round to the nearest whole code) fails
V1c and V1h; the code table without fill-in fails V1g.

### V2-V5 on the 12 real recordings (run with Member 1)
**Held out = the second half of each recording.** The converter file used here is measured on the
**first second only**; every metric is computed on the second second. This replaces "leave one recording
out", because the code pattern differs between recording groups (measured: empty I codes at 14 mod 16 on
AIR/DIS, at 4 mod 16 on MIN/MAV), so another recording's table is the wrong reference. A cross-recording
check (DIS table on AIR, and the reverse; MIN on MAV, and the reverse) is reported as extra information,
not as a gate.

Messages: the base build's settings (`one_real`, `snr_mode: floor`, the configured `msg_snr_db`), with a
fixed seed. Statistical unit = one recording; 95% intervals by block bootstrap (blocks of 1 ms).

| Metric | What | Real-vs-real margin (V3) | Pass rule (V2) |
|---|---|---|---|
| E: empty-code share | share of our message samples (I and Q) on codes that are empty in the first-second table | the same share for **real bursts** of the second second (expected about 0); margin = its 95% upper bound, at least 0.001 | ours <= margin, every recording |
| W: code widths | widths measured from our message samples vs from real bursts of the second second (same method), mean abs. difference over codes with >= 2,000 counts in both | the same metric between real bursts of the first and second half of the second second; 95% upper bound | ours <= margin, every recording |
| F: floor during messages | noise power 22-29 MHz from the centre (outside the 28 MHz receiver filter, where the rounding noise is largest), in our message samples vs the neighbouring gap samples, in dB | the same change between two gap pieces of the second second (natural spread); 95% interval | ours inside the interval, every recording |
| C: clipping | share of our message samples at A's limits | the recording's real share at its limits in bursts (AIR_0010_00 about 2.2%, the others 0) | ours <= real share + 0.001 |

| Check | Pass rule |
|---|---|
| V4 negative control | **plain rounding** must FAIL E on every recording and F on at least the recordings with quiet-noise sd below 2 codes (MIN, MAV, MA1, INS) |
| V5 ablation | with `adc_bits: 0` (no rounding) 100% of our message samples are off the 12-bit grid, against 0% of real samples: the match is worse by definition; reported as the share off the grid |

Reported, not gated: the real bursts' own change of F (context), and the cross-recording E and W.

## 2. Data
The team's 12 DroneDetect CLEAN flying recordings (`AIR_0010_00/01`, `DIS_0010_00/01`, `INS_0010_02/03`,
`MIN_0010_00/01`, `MA1_0010_00/01`, `MAV_0010_00/01`), 2 s each at 60 MS/s.

**Seen before these rules were written** (disclosed for fairness): on 4 recordings (AIR, MIN, DIS, MAV
`_0010_00`, first 0.33 s) the 12-bit grid, the empty I codes, the half-width Q codes, the quiet-noise
spread (about 1.4 to 4.3 codes) and AIR_0010_00's clipping (2.2% at -2006/+2089 in I, -2004/+2091 in Q).
No rounding result, ours or plain, was looked at on real data before these rules.

## 3. Results

### V1 (commit 8dc2f66; `pytest tests/test_quantize.py`: 18 passed; full suite 464 passed)
| Check | Value | Rule | Result |
|---|---|---|---|
| V1a untouched samples | bit-identical | 100% | PASS |
| V1b on the grid | max 0.000008 code from a whole code | <= 0.001 | PASS |
| V1c empty codes | 0 output samples on them | 0 | PASS |
| V1d rounding twice | 0 samples changed; a message too small to cross an edge keeps the code | 0 | PASS |
| V1e units | codes from `normalize` output 100% equal; codes back give the same floats | 100% | PASS |
| V1f table measurement | max width error 0.032 (I, 207 codes) / 0.031 (Q, 220 codes); 26 of 26 empty codes found, none false | <= 0.05; exact | PASS |
| V1g noise level | ours - real path: +0.009 dB | abs <= 0.03 dB | PASS |
| V1h code use | TV distance 0.0019 (I) / 0.0021 (Q) | <= 0.005 | PASS |
| V1i clipping | clipped counts equal the true counts (I and Q) | exact | PASS |
| V1j wrong input | silent gaps, both_real, wrong file: refused | error | PASS |
| V1k off by default | `adc_bits: 0` returns the input; default config output unchanged | unchanged | PASS |

V1 negative controls (must fail): plain rounding puts 6.3% of I samples on empty codes (V1c FAIL), TV distance
0.064 (V1h FAIL), noise +0.12 dB; the code table without fill-in gives +0.21 dB (V1g FAIL).

### Smoke test on real recordings (NOT a gate result; draft, does not count)
Before the official V2 run, 0.5 ms band-limited messages at +20 dB were added into quiet stretches of the
first 0.5 s of MAV_0010_00, MIN_0010_00, AIR_0010_01 and MA1_0010_00 and rounded. Every untouched sample was
bit-identical; 0% of our I samples landed on empty codes (plain rounding: 6.2% on MAV, MIN and MA1; AIR_0010_01
has no empty codes near its centre).

**Rule F needs a change (proposed, not applied).** The out-of-filter floor (22-29 MHz) under our messages,
relative to the gaps, was -0.56 dB (MAV), -0.02 (MIN), -0.26 (AIR_0010_01), -0.88 (MA1); plain rounding
+0.30, +0.25, -0.69, +0.00. A check with white noise through each recording's measured code table shows the
**real receiver does the same**: a strong signal moves the values away from the very uneven codes at the noise
centre, so the rounding noise drops (real path -0.74, +0.00, -0.11, -0.67 dB; ours -0.74, +0.01, -0.11, -0.67;
plain +0.13, +0.21, +0.04, +0.13). So rule F as written (ours inside the gap-vs-gap spread) would fail a
correct result. Proposed new reference for F: the same floor change under **real bursts** of the held-out
second (margin = its 95% interval, widened by the real-vs-real spread between the two halves), with the
white-noise model's real-path value reported next to it. This needs Mohammad's and Member 1's OK before the
official V2 run, and is disclosed here as a change made after seeing a draft result.

## 4. Verdict
V1: PASS. V2-V5: not run yet.

## 5. Measured vs assumed
- Measured from the data: each recording's average and spread as used by `normalize`, its code table, its
  limits, its quiet-noise average and spread (converter file).
- Assumed: the fill-in draws each sample on its own; real noise samples are linked to their neighbours (the
  noise is filtered), so this is an approximation, tested by V1g/F. I and Q have separate tables; Q's
  half-width codes probably depend on I too (a digital correction mixing I into Q), so this is an
  approximation, tested by W. The cause of the empty codes (a digital gain/phase/DC correction after the
  converter, then rounded again) is a hypothesis; we copy the pattern, not the cause.
- Recording B's samples in `one_real` (where B transmits) sat on B's stretched grid, not on A's codes, so
  `quantize` refused PR 40's background. Fixed by the re-snap, section 6.

## 6. B's samples in `one_real` (re-snap; option 4)

**Pass rules R1-R8 below were written and committed BEFORE the re-snap was run on any real recording.**
After this commit they do not change; if a rule fails on real data the result is reported as FAIL and the
team decides (the rule is not loosened after seeing data).

### 6.0 The problem and the fix (short)
PR 40 (A1 `one_real`, Member 4) builds the pair's background as: A everywhere; where only B transmits,
`B x s`; where both transmit, `A + B x s`, with `s = sqrt(floor_A / floor_B)`. `B x s` is not on A's 12-bit
codes (and not on B's either), so A6's lock (`round_touched`: 99.99% of the untouched samples on A's codes)
refuses it. The fix, `converter.snap_other_recording`, runs right after `build_background` (only with
`one_real` and `adc_bits` > 0) and makes B's samples look rounded by A's receiver:

1. Read B's codes with **B's own converter file** (undo `normalize` with B's average and spread).
2. **Fill in** B's lost fine value inside its code's box: a cut normal with the **segment's own** average and
   spread (per contiguous run of the region, per I and Q). Not A6's quiet-noise prior: inside a burst the
   values are not noise. *Method detail settled during the synthetic V1 tests, before any real run (the rules
   did not change):* the first version took the rounding's 1/12 code^2 out of the codes' variance (Sheppard)
   and kept the spread at least B's quiet-noise spread; with uneven boxes (Q's 0.5/1.5 widths round more
   coarsely, ~0.145 code^2) that over-estimated the spread and the synthetic R3a check failed (0.034 dB off).
   Now: mean and spread from the box centres minus mean(width^2)/12; for narrow runs (spread < 4 codes) solved
   exactly through the boxes (the normal whose rounded mean and variance equal the codes'); only runs shorter
   than 64 samples get at least B's quiet-noise spread.
3. Scale by the **analog factor** `f`: the ratio of A's and B's noise spread **before rounding**
   (`noise_sd_analog`, I and Q powers added, each in normalized units with its file's `code_scale` and
   `norm_std`). Not PR 40's `sqrt(floor_A / floor_B)`, which holds each receiver's rounding noise; both factors
   are reported per pair.
4. Where both transmit, add A's value with A's own fill-in (segment prior of A's codes in that run).
5. Look the value up in **A's code table** (as `round_touched` does), clip at A's limits, convert back with
   `from_codes`. Every other sample is returned bit for bit. Own random stream:
   `default_rng([pair_seed(pair_id, seed), 4])`.

`quantize` and its 99.99% lock are not changed: after the re-snap they must pass and they catch any B sample
the re-snap missed.

### 6.1 Pass rules

Pairs (real data): the 6 pairs of the A1 validation (PR 40, `scripts/validate_background.py`): A/B =
AIR_0010_00/DIS_0010_00, DIS_0010_01/INS_0010_02, INS_0010_03/MA1_0010_00, MA1_0010_01/MAV_0010_00,
MAV_0010_01/MIN_0010_00, MIN_0010_01/AIR_0010_01. "B region" = only-B plus both (B's mask on). Every rule is
judged per pair; a rule passes only when it passes on all 6 pairs.

| # | Check | Pass rule |
|---|---|---|
| R1 | B samples on A's codes | >= 99.99% of the B-region output samples have I and Q within `GRID_TOL` (0.01 code) of a whole code of A |
| R2 | empty codes | 0 B-region output samples on A's empty codes (width 0), I or Q |
| R3a | B's noise change | function-level run of the re-snap on **all of B's quiet time** (B's mask off; segments = its quiet runs). "Before" = `y x f` (B's own codes, scaled, not rounded again); "after" = re-snapped. Both measured with `measure_floor` (M1's estimator) with the **same** masks: B's activity mask and `find_band(y, mask_B)`'s band-on and checked masks. Measured change = 10 log10(after / before). Predicted change: per channel a normal `N(noise_mean, noise_sd_analog)` (B's converter file, B codes); its variance after B's code table, times `f^2`, vs its variance after mapping to A's codes and A's code table (exact sums over the code boxes); I and Q powers added (normalized units); the ratio `r` applied to the measured before-floor without its DC part (`floor_power_no_dc`), the DC part held fixed. Pass: abs(measured - predicted) <= **0.03 dB** |
| R3b | B's floor vs A's | the R3a "after" floor vs A's floor (A's measurement file, `floor_power`, = PR 40's `floor_x`): abs difference <= **0.1 dB** |
| R4 | A1's own check still passes | PR 40's checks with the re-snap in: sample selection (`np.allclose`) on the **pre**-re-snap output (unchanged); gap floor of the re-snapped output vs A's floor, abs <= 0.5 dB; B's floor after re-snap (R3b's number) vs A's floor, abs <= 0.5 dB; V4b (`both_real` control) PASS |
| R5 | everything else untouched | 100% of the samples outside the B region (A only, no transmitter) bit-identical to PR 40's output |
| R6 | clipping | counted per pair: B-region samples clipped at A's limits (I or Q); B-region samples already at B's own measured limits; and, in a message build of the pair (base settings: `one_real`, `snr_mode: floor`, `msg_snr_db` 20, `adc_bits` 12, seed 7, `quantize`'s counts), clipped message values. Clipping **inside** message regions and **outside** them (the B region) are reported separately. FAIL only if the message clip share (clipped I and Q values / all message I and Q values) is above the Clopper-Pearson 95% upper limit of **A's real bursts'** clip share (A's mask on, I and Q values at A's measured limits); everything else is reported only |
| R7 | wrong B file | the re-snap with another recording's converter file for B stops with an error (also checked on every real pair with A's file given as B's) |
| R8 | known truth (V1, synthetic) | fake converters for A and B (A6's fake pattern: I every 16th code empty + extras; Q half/1.5 widths); A quiet spread 2.5 codes, B quiet spread 0.8 codes; B burst (+20 dB) partly overlapping an A burst. Truth = B's (and in "both" A's) smooth values, scaled with the true analog factor, rounded once with A's table. Code histograms of the B region, ours vs truth, I and Q each: total-variation distance <= **0.02**, and **no extra empty codes** (0 codes with >= 100 counts in the truth and 0 in ours). Broken versions must FAIL R8: (a) fill-in with A6's quiet-noise prior, (b) PR 40's factor instead of the analog one, (c) no fill-in (plain re-round of B's codes), (d) wrong B file (error) |

Reasons for the numbers (set before running): R1 and R2 are A6's own lock and V1c. R3a: the change is
expected to be 0.0-0.3 dB (the difference between A's and B's rounding noise); the two floors use the same
samples, so their noise mostly cancels; 0.03 dB is A6's V1g limit. R3b: 0.1 dB is 5x smaller than A1's own
0.5 dB rule and about 3x the spread between M1's two half-recording floors. R8: TV 0.02 is about 3x the
sampling spread of two independent histograms of ~1M samples over ~150 codes; the B spread of 0.8 codes is
chosen so that PR 40's factor (which holds B's rounding noise) is about 6% off the analog factor, enough to
show; at the real recordings' spreads (>= 1.1 codes) the two factors differ less, and R3/R4 report it per pair.

### 6.2 Seen before these rules were written (disclosed for fairness)
PR 40's A1 report (its floors, factors, overlap counts and gap errors on the 6 pairs) and the converter files'
summary (quiet spreads 1.1-27 codes, limits). **No re-snap result** (on real or on synthetic data) was looked
at before this commit.

# Gate report: A6 12-bit rounding (`quantize`)

Owner: Mohammad Ghabboun (Member 2) · V1 run: 2026-12-15 · Commit: 8dc2f66 · Config: test fixtures in
`tests/test_quantize.py` · Seeds: 1-6 (fixed in the tests)

**Status: V1 PASS; V2-V5 not run yet (with Member 1).** The pass rules (section 1) were written and committed
(22fcccb) **before** any run. After Member 1 checks them they do not change; if a check fails, the code is
fixed, not the rule. One rule (F) is proposed for a change before any official V2 run, see section 3.

**New-recordings test of the re-snap (section 9), 2026-12-22: FAIL, 3 of 6 pairs pass** (rules written first, one frozen
run). B's samples are on A's codes on every pair; B's noise level is off by more than 0.25 dB on 2 pairs, and on 1 pair
the control of a rule could not work. Stated limits: 9.8.

**Re-snap of B in `one_real` (section 6), 2026-12-17: FAIL on real data (1 of 6 pairs pass).** R1, R2, R5, R6,
R7 and R8 pass; R3a fails on 3 pairs, R3b on 5, R4 on 4 (B's noise floor after the re-snap is 0.3-2.4 dB off
A's). Cause found: the converter files' quiet-noise spread, which sets the factor, is wrong on the low-noise
recordings. Not merged into a pass; waiting for a team decision (section 6.5).
**Option A (section 7, converter noise re-measured, disclosed as a post-data change): still FAIL, 2 of 6 pairs
pass;** B's floor vs A's now -0.04 to +0.50 dB (was up to 2.4). What is left: a DC shift the R3a prediction leaves
out, and pair 2 (B turned up x2.7). Decision needed (section 7.5).
**Round 3, final (section 8: DC alignment, method frozen, new seed 20261217): FAIL, 2 of 6 pairs pass** (R3a 3/6,
R3b 3/6, R4 5/6). The offset is now predicted well; what is left follows a fill-in prior that is too wide where B's
quiet time holds a band signal (pair 2: +0.5 dB; pairs 3-5: 0.001-0.04 dB over the limits). Stated limits: 8.5.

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

### 6.3 Results (2026-12-17)

**Synthetic (V1, `tests/test_resnap.py`, 21 tests pass; code commit 3d06907).** R8: ours vs truth TV distance
0.0045 (I) / 0.0054 (Q), 0 extra empty codes: PASS. Broken versions all FAIL R8: (a) A6's quiet-noise prior TV
0.258 / 0.266; (b) PR 40's factor TV 0.0241 / 0.0244 (fails, but only just above 0.02: thin margin);
(c) no fill-in TV 0.505 / 0.446; (d) wrong B file: error. Synthetic R3a: measured -0.5712 dB, predicted
-0.5711 dB; B's floor vs A's +0.005 dB. R1, R2, R5, R6 (counts), R7: PASS.

**Real recordings.** Script `scripts/validate_resnap.py` (commit f272bcb) run in a temporary copy with PR 40
(a50c1cf) merged but not committed (the evidence file says `uncommitted_changes: true` for that reason), seed
7, the 12 recordings conditioned fresh from the `.dat` files. Numbers: `docs/validation/A6_resnap_evidence.json`.

| # | A / B | only-B / both samples | factor analog / PR 40 (normalized) | R1 on A's codes | R2 empty | R3a change measured / predicted (dB) | R3b B vs A (dB) | R4 gap (dB) | R5 | R6 message clips / A bursts' 95% upper | R7 | Pair |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | AIR_0010_00 / DIS_0010_00 | 16,673,439 / 2,302,561 | 0.18370 / 0.18379 | 100% | 0 | -0.043 / -0.049 (**+0.006**) | **-0.047** | +0.005 | yes | 0 / 0.2686 | yes | **PASS** |
| 2 | DIS_0010_01 / INS_0010_02 | 12,755,038 / 2,692,567 | 2.3027 / 2.7303 | 100% | 0 | -0.945 / -0.479 (**-0.466**) | **-2.425** | +0.002 | yes | 0 / 5.9e-7 | yes | FAIL (R3a, R3b, R4) |
| 3 | INS_0010_03 / MA1_0010_00 | 12,593,120 / 1,488,374 | 0.9556 / 1.0359 | 100% | 0 | +0.391 / +0.327 (**+0.064**) | **-0.311** | +0.016 | yes | 0 / 1.5e-7 | yes | FAIL (R3a, R3b) |
| 4 | MA1_0010_01 / MAV_0010_00 | 10,843,744 / 1,394,797 | 0.4009 / 0.3387 | 100% | 0 | -0.358 / -0.336 (**-0.022**) | **+1.106** | +0.003 | yes | 0 / 1.4e-7 | yes | FAIL (R3b, R4) |
| 5 | MAV_0010_01 / MIN_0010_00 | 20,542,298 / 2,502,396 | 2.7200 / 2.6530 | 100% | 0 | +0.745 / +0.748 (**-0.002**) | **+0.962** | +0.004 | yes | 0 / 1.4e-7 | yes | FAIL (R3b, R4) |
| 6 | MIN_0010_01 / AIR_0010_01 | 10,473,146 / 2,670,622 | 1.9077 / 1.9144 | 100% | 0 | +0.709 / +0.329 (**+0.381**) | **+0.679** | -0.012 | yes | 0 / 7.2e-8 | yes | FAIL (R3a, R3b, R4) |

Per rule: **R1 PASS** (100% on A's codes, 6/6), **R2 PASS** (0 on empty codes), **R3a FAIL** (3/6 within
0.03 dB), **R3b FAIL** (1/6 within 0.1 dB), **R4 FAIL** (A1's own parts pass on 6/6: sample selection on the
pre-re-snap output, gap floor within 0.016 dB, V4b rises 14.90 / 0.60 / 2.91 / 10.09 / 0.60 / 1.07 dB with errors
<= 0.215 dB; but B's floor after the re-snap is more than 0.5 dB off A's on pairs 2, 4, 5, 6), **R5 PASS**
(bit-identical, 6/6), **R6 PASS** (0 clipped message values on every pair; 2.8-4.1M message samples, 206-299
messages), **R7 PASS** (6/6 raise), **R8 PASS** (synthetic).

R6 counts reported only: B-region samples clipped at A's limits: pair 1 542,040 (all where AIR_0010_00's own
bursts clip too: its real bursts sit on its limits in 26.8% of their values), other pairs 0. B values already
at B's own limits: pair 6 83 (AIR_0010_01 touches the nominal -2048 / +2047 a few times), others 0.

**Smoke build** (`run_batch`, `one_real`, `adc_bits` 12, `snr_mode: floor`, 1 pair: DJI_Air_2S#1 +
Parrot_Disco#1): 400 examples, 179 with messages; `quantize`'s 99.99% lock passed after the re-snap. PASS.
`quantize`'s lock also passed on all 6 pairs' message builds.

### 6.4 Why R3 and R4 fail (diagnosis after the run; no rule or code changed)
Computed from the existing files only (converter files, M1's measurement files), no new data:

| recording | M1 floor (code^2, I+Q) | converter quiet variance (code^2) | M1 vs converter (dB) | rounding variance at the noise centre, through the boxes (code^2, I+Q) |
|---|---|---|---|---|
| AIR_0010_00 | 1326.9 | 1328.4 | -0.01 | negligible (spread 26 codes) |
| AIR_0010_01 | 18.02 | 18.69 | -0.16 | 1.05 |
| DIS_0010_00 | 1475.6 | 1478.5 | -0.01 | negligible (spread 27 codes) |
| DIS_0010_01 | 19.16 | 18.86 | +0.07 | 0.61 |
| INS_0010_02 | 3.85 | 5.45 | **-1.51** | 1.23 |
| INS_0010_03 | 3.90 | 3.95 | -0.05 | 1.44 |
| MIN_0010_00 | 3.01 | 3.17 | -0.22 | 0.63 |
| MIN_0010_01 | 3.04 | 3.27 | -0.32 | 0.71 |
| MA1_0010_00 | 3.94 | 4.66 | **-0.72** | 1.47 |
| MA1_0010_01 | 3.97 | 5.93 | **-1.74** | 1.37 |
| MAV_0010_00 | 3.91 | 4.21 | -0.32 | 1.47 |
| MAV_0010_01 | 4.04 | 4.40 | -0.37 | 1.56 |

1. **The factor's noise values are wrong on the low-noise recordings.** The analog factor uses the converter
   files' `noise_sd_analog` = sqrt(quiet variance - 1/12). (a) The converter's "quiet" windows (window power
   below 2x the 10th percentile) still hold other signals on some recordings: their variance is up to 1.7 dB
   above M1's band-off floor (INS_0010_02, MA1_0010_01, MA1_0010_00). M1's estimator (band-off, per-frequency
   median) is the better noise measure; this is likely, not proven (other signals in the converter's windows
   were not looked at directly). (b) Sheppard's 1/12 code^2 per channel (0.17 for I+Q) is far too small at the
   noise centre, where the uneven codes round with 0.6-1.6 code^2 (estimate through the boxes from the files'
   mean and variance), i.e. 15-40% of the whole floor of the recordings with a spread of 1.1-1.8 codes. Result:
   the analog factor is off PR 40's (in power) by +0.00, -1.48, -0.70, +1.46, +0.22, -0.03 dB on pairs 1-6.
2. **The floor change itself is physics, not a bug.** After the re-snap, B's quiet noise carries A's rounding
   noise instead of B's own (scaled) rounding noise. On these recordings rounding is a large part of the
   floor, so B's floor moves by -0.95 to +0.75 dB (R3a measured). With a correct analog factor, B's analog noise
   plus A's rounding equals A's floor, which is the aim; with the wrong factor (1) the two add up to R3b's
   -2.4 to +1.1 dB. Pair 1 passes because there rounding is negligible and the files agree with M1 (0.01 dB).
3. **R3a's prediction** uses the same file values for B's noise. It misses where B's file is far off
   (pair 2 INS_0010_02, pair 3 MA1_0010_00) and passes on pairs 4 and 5. Pair 6 (B = AIR_0010_01, file only
   0.16 dB off) misses by 0.38 dB and is **not fully explained**: hypothesis: the prediction holds B's noise at
   one place, while the real noise centre moves per quiet stretch (DC drift) across MIN_0010_01's very uneven
   centre codes (code 4 empty, noise average about 2), where the rounding noise depends on the exact place.

**Shortcut risk if used as it is:** with `one_real` + `adc_bits` 12, B's noise level would jump by up to 2.4 dB
at the edges of B's bursts, a feature a model could learn. Do not build `one_real` + rounding datasets with
this version. (`one_real` without rounding, PR 40 alone, is not affected.)

### 6.5 Decision needed (nothing changed after the run)
Options (recommendation first):
- **A (recommended): fix the noise inputs, not the rules.** Re-measure each converter file's `noise_mean` and
  `noise_sd_analog` on M1's clean band-off windows, with the rounding taken out through the boxes (as the
  re-snap's segment prior does) instead of 1/12. R3's rules stay word for word (they name these values). This
  also fixes A6 `quantize`'s own quiet-noise fill-in prior, which uses the same values (1.5-1.7 dB too wide on
  INS_0010_02 and MA1_0010_01). Cost: about half a day (measure_converter change, 12 files re-measured, this
  check and A6 V1 re-run, ~1 h of runs). Risk: a measurement-method change made after seeing data, to be
  disclosed; Member 1 should agree to share their clean windows. R3b's 0.1 dB is still not certain (point 3).
- B: take the factor from M1's floors with the box rounding removed, f^2 = (floor_A - q_A) / (floor_B - q_B).
  Same aim, but it changes the method stated in 6.0 (step 3) after seeing data.
- C: PR 40's factor with re-rounding on A's codes. Simplest, but R8(b) shows it misplaces B's values, and B's
  floor would carry both receivers' rounding (not measured).
For the deadline (priority 1), A or B keeps the rules intact and can be re-run in one day.

## 7. Option A: the converter files' noise values re-measured (2026-12-17, after section 6's failure)

**Disclosed: this is a measurement change made after seeing the failed real run (section 6.3).** Mohammad chose
option A. Rules R1-R8 and the re-snap code are **not** changed; only the noise values the factor and the R3a
prediction read (`noise_mean`, `noise_sd_analog` in each converter file) are measured better.

### 7.1 What changed
- **Where:** on Member 1's clean windows (the ones `measure_floor` uses: quiet time, at least 16 us from any band
  signal, 8 us windows), not on "the quietest 10%" of 64-sample windows. Windows far louder than the typical one
  are left out (M1's whole-window check: > 6 spreads above the median log power). New
  `converter.clean_windows_of` / `clean_noise`; `scripts/measure_converter.py` does this by default
  (`--quiet-windows` gives the old values).
- **How the rounding is taken out:** through the boxes of the recording's own uneven code table: per clean stretch
  (its own average, as the DC offset drifts) the normal whose rounded values give the stretch's codes, pooled
  over stretches. Not Sheppard's 1/12. The old values stay in each file under `noise_quiet_windows`.
- Code table, limits, average and spread used by `normalize`: unchanged (checked identical on all 12 files).
- **Cross-check of the box formula by simulation** (Mohammad's even-vs-uneven ruler idea, `tests/test_clean_noise.py`):
  known noise at each recording's own noise centre, rounded once with an even ruler and once with its uneven
  table: the even ruler gives 1/12 and the uneven table's extra noise equals the formula's on all 12 tables (I and
  Q, within 1%); and a known-truth recording (uneven table, drifting DC, a few loud packets) gives the noise
  before rounding back within 1%, where 1/12 over-states it. Kept because the formula now sets the factor.

### 7.2 Check before the re-run: new noise vs Member 1's floor
Noise power in codes^2 (I+Q, DC removed per stretch) vs M1's `floor_power_no_dc` (same windows, but M1 takes the
median per frequency, we take the mean of the kept windows):

| recording | M1 (code^2) | old quiet windows | new clean windows | old vs M1 (dB) | new vs M1 (dB) | rounding variance, new (code^2, I+Q) | spread before rounding I / Q, old -> new (codes) |
|---|---|---|---|---|---|---|---|
| AIR_0010_00 | 1304.2 | 1328.4 | 1319.3 | +0.08 | +0.05 | (-15.5)* | 25.71/25.83 -> 25.73/25.94 |
| AIR_0010_01 | 17.89 | 18.69 | 18.20 | +0.19 | +0.07 | 1.05 | 3.08/3.01 -> 2.97/2.89 |
| DIS_0010_00 | 1469.6 | 1478.5 | 1475.9 | +0.03 | +0.02 | (-0.3)* | 27.14/27.24 -> 27.10/27.24 |
| DIS_0010_01 | 18.67 | 18.86 | 18.73 | +0.04 | +0.01 | 0.61 | 3.10/3.02 -> 3.06/2.96 |
| INS_0010_02 | 3.769 | 5.446 | 3.845 | **+1.60** | +0.09 | 1.31 | 1.50/1.74 -> 1.10/1.15 |
| INS_0010_03 | 3.746 | 3.947 | 3.829 | +0.23 | +0.10 | 1.43 | 1.25/1.49 -> 1.08/1.11 |
| MIN_0010_00 | 2.985 | 3.171 | 3.009 | +0.26 | +0.03 | 0.62 | 1.10/1.34 -> 1.05/1.13 |
| MIN_0010_01 | 3.007 | 3.270 | 3.026 | +0.36 | +0.03 | 0.68 | 1.11/1.37 -> 1.05/1.12 |
| MA1_0010_00 | 3.908 | 4.655 | 3.967 | **+0.76** | +0.07 | 1.47 | 1.39/1.60 -> 1.10/1.14 |
| MA1_0010_01 | 3.899 | 5.926 | 4.023 | **+1.82** | +0.14 | 1.45 | 1.58/1.81 -> 1.12/1.15 |
| MAV_0010_00 | 3.856 | 4.213 | 3.928 | +0.39 | +0.08 | 1.44 | 1.31/1.52 -> 1.09/1.14 |
| MAV_0010_01 | 3.986 | 4.395 | 4.075 | +0.42 | +0.10 | 1.55 | 1.37/1.54 -> 1.10/1.15 |

*On the two high-gain recordings (spread 26-27 codes) rounding is negligible; the small negative value is the
code table's local scale (box widths near the noise centre average slightly above 1), within 0.05 dB.

The new values agree with M1's floor within 0.01-0.14 dB (old: up to 1.8 dB). The remaining small excess is
expected from mean vs per-frequency median. On the quiet recordings rounding is about 15-40% of the noise power,
as found in section 6.4. New analog factor vs PR 40's (power, dB), pairs 1-6: +0.02, +1.58, -0.12, +0.07, -1.02,
-0.91: different from PR 40 where the two receivers' rounding shares differ, which is the point of the analog
factor.

### 7.3 Re-run with the new files (same script, same rules, same seed)
Commit c20e781 with PR 40 (a50c1cf) merged, not committed, in a temporary copy. Numbers:
`docs/validation/A6_resnap_evidence_optionA.json` (the first run's file, `A6_resnap_evidence.json`, is kept).

| # | A / B | factor analog / PR 40 | R3a change measured / predicted (diff) dB | R3b B vs A (dB) | R4 | Pair |
|---|---|---|---|---|---|---|
| 1 | AIR_0010_00 / DIS_0010_00 | 0.18429 / 0.18379 | -0.043 / -0.049 (+0.006) | -0.019 | PASS | **PASS** |
| 2 | DIS_0010_01 / INS_0010_02 | 3.2739 / 2.7303 | -1.074 / -1.683 (**+0.609**) | **+0.504** | FAIL (0.504 > 0.5) | FAIL (R3a, R3b, R4) |
| 3 | INS_0010_03 / MA1_0010_00 | 1.0215 / 1.0359 | +0.185 / +0.170 (+0.014) | +0.063 | PASS | **PASS** |
| 4 | MA1_0010_01 / MAV_0010_00 | 0.3416 / 0.3387 | +0.085 / +0.048 (**+0.036**) | **+0.158** | PASS | FAIL (R3a, R3b) |
| 5 | MAV_0010_01 / MIN_0010_00 | 2.3590 / 2.6530 | +1.143 / +1.019 (**+0.124**) | **+0.123** | PASS | FAIL (R3a, R3b) |
| 6 | MIN_0010_01 / AIR_0010_01 | 1.7234 / 1.9144 | +0.871 / +0.339 (**+0.533**) | -0.042 | PASS | FAIL (R3a) |

Unchanged from the first run, all PASS on 6/6: R1 (100% on A's codes), R2 (0 on empty codes), R5 (bit-identical),
R6 (0 clipped message values; same report-only counts as 6.3), R7 (wrong file raises), A1's own parts of R4
(selection, gap floor within 0.016 dB, V4b). Smoke build PASS (400 examples, `quantize`'s lock passed).

Per rule: R3a **FAIL** (2/6), R3b **FAIL** (3/6), R4 **FAIL** (5/6: pair 2 only, by 0.004 dB). **2 of 6 pairs
pass** (first run: 1). B's floor vs A's is now within -0.04 to +0.50 dB (first run: -2.42 to +1.11).

### 7.4 What is left (diagnosis after the re-run; no rule or code changed)
1. **R3a misses are mostly a DC (constant offset) shift the prediction leaves out** (rule: "DC part held fixed").
   The re-snap puts B's noise around A's **overall** average (normalize's zero), while A's own noise sits around
   A's **quiet-noise** average; on A's uneven centre codes the rounding then also moves the average. Adding this
   shift to the same model (diagnostic, from the files) gives pair 6 +0.889 dB (measured +0.871), pair 5 +1.119
   (+1.143), pairs 1, 3, 4 unchanged; pair 2 -1.596 (measured -1.074: still 0.5 dB off). A check that the noise
   centre drifting per stretch causes it (my earlier hypothesis for pair 6) was **negative**: a per-stretch
   prediction gives the same value as the single one (0.345 vs 0.341 dB).
   Physics: a DC offset belongs to the receiver (its own leakage), so in A's receiver B's signal should carry A's
   DC, not sit at A's overall average. Today B's bursts sit about 0.3 code off A's noise centre on pair 6: a small
   DC step at B's burst edges, also present (without rounding) in PR 40's formula.
2. **Pair 2 has a 0.5 dB excess** that neither the factor nor the DC explains. It is the only pair where B is
   turned **up** a lot (x2.7 in codes): any error in B's fill-in is multiplied by 7.3 in power. The fill-in
   assumes I and Q are rounded on separate code tables; A6 already noted Q's table probably depends on I (a
   digital correction mixing them), so the reconstructed fine values of a quiet recording are approximate. Likely,
   not proven.

### 7.5 Decision needed
- **DC alignment (recommended, small):** map B's quiet-noise average onto A's quiet-noise average (B loses its
  receiver's DC, gains A's), and let R3a's prediction use that same mapping. Physics-based; a method change after
  seeing data, to be disclosed. Expected to fix pairs 5 and 6 for R3a (diagnostic above), not pair 2.
- **Pair 2 (B turned up a lot):** (a) choose A as the recording with the smaller noise in codes, so B is always
  turned down and its fill-in errors shrink (changes which recording is the background: A1, needs Ahmad);
  (b) accept and document it as a limit (R3b/R4 fail on such pairs); (c) model the I/Q-linked code table (larger
  work, research-level).

## 8. Round 3: DC alignment, pair 2 as a stated limit, method frozen (written before the final run)
Decision (Mohammad, 2026-12-17): align the receiver offset (DC) and document pair 2 as a limit; keep A/B as
PR 40 chooses them (A1 unchanged). Both changes below were made **after seeing the data of rounds 1 and 2**
(sections 6, 7) and are disclosed as such. After this section is committed the method is frozen: one final run
with a seed never used before, reported whatever it shows; no rule, code or value is changed after it.

### 8.1 What changes
1. **DC alignment** (`snap_other_recording`, `align_dc=True`, the default). Every receiver adds its own constant
   offset (DC: leakage of its own oscillator into the mixer), seen as the centre of its quiet noise
   (`noise_mean`, section 7). Before: B's values were mapped as `(B - B's overall average) x factor + A's overall
   average`, so B's quiet noise sat at A's *overall* average, a fraction of a code to a few codes away from A's
   noise centre, and B's own offset (scaled) stayed in. Now: `(B - B's noise centre) x factor + A's noise
   centre`: B loses its receiver's offset and carries A's, as if A's receiver had recorded it. Where both
   transmit A's own value is used as before (it already carries A's offset). PR 40's formula has the same
   offset step at B's burst edges (no rounding involved); the re-snap removes it.
2. **R3a's prediction, DC part** (amendment to 6.1's wording "the DC part held fixed"; the 0.03 dB limit and
   every other rule unchanged). With (1) the re-snap moves the offset on purpose, so holding it fixed would test
   the wrong thing. Predicted DC after = measured DC before - the model's DC before (B's rounded noise centre
   vs normalize's zero, x factor) + the model's DC after (A's noise centre after A's boxes vs A's zero)
   (`predicted_noise_terms`). The literal 6.1 prediction (DC held fixed) is still computed and reported next to
   it (`r3_predicted_change_db_dc_fixed`), so nothing is hidden.
3. **Tests:** R8's and R6's synthetic truth now carries A's offset (B's true smooth values minus B's true
   offset, x factor, plus A's true offset). New known-truth test: off-centre bursts make each recording's overall
   average several codes from its noise centre; after the re-snap B's quiet noise must sit within 0.3 code of
   A's noise centre and the model's DC terms must match the measured ones within 5%; the old mapping
   (`align_dc=False`) must fail it (it does). `tests/test_resnap.py`: 22 pass. Full suite: 836 pass, the same
   24 `test_loudness::test_v1a_snr_comes_back_exactly` failures as on untouched `phaseA`.
4. **Seed of the final run: 20261217** (never used before; `validate_resnap.py --seed`). It replaces seed 7 in
   R6's base settings and in every pair stream for this run only. Rounds 1 and 2 used 7.

### 8.2 Pair 2 (DIS_0010_01 / INS_0010_02): reason, with its evidence level
Diagnostics on rounds 1-2 data (read-only, no new data; run before the final run):
- **Cause found (measured, not proven by a fix): the fill-in prior of the R3 test is too wide for
  INS_0010_02.** R3 runs the re-snap on all of B's quiet time (B's activity mask off), and the fill-in prior is fit
  per quiet stretch. In INS_0010_02 **65%** of that "quiet" time is inside its own band signal (`find_band`'s
  band-on mask: a weak signal the activity mask does not count as a burst). The per-stretch spreads come out
  +4.4 to +4.7 dB above the clean-window noise in the file, so inside each code box the filled-in values spread
  too far. On B's clean samples the filled-in values' variance is **+0.53 dB** above a fill with the
  clean-window prior; pair 2's R3a misses by +0.5 to +0.6 dB (round 2). B is turned up x2.7 there, so B's
  noise is far above A's rounding and the error shows almost in full.
  The other five B recordings: +0.00 (DIS_0010_00, AIR_0010_01), +0.07 (MIN_0010_00), +0.08 (MAV_0010_00),
  +0.11 dB (MA1_0010_00); smaller, and partly hidden by A's own rounding where B is not turned up.
- **What it means for the dataset (argued, not tested separately):** in a dataset the re-snap only touches B's
  bursts (B's mask on); there the prior is the burst's own spread, many codes wide, where the box fill-in is
  close to exact. The over-wide prior is a property of the R3 test's stand-in (quiet time with a band signal in
  it), so pair 2's R3a/R3b numbers over-state the error in the built data. Not proven: B's noise under its bursts
  cannot be measured.
- **I/Q-linked rounding (my earlier guess): not supported.** On the clean samples Q's odd-code share depends
  on I's code parity by at most 0.2% (z = +5.3 for INS_0010_02), but the same test with I taken one sample
  earlier (which breaks any same-sample link) gives the same size (z = +6.9): a slow drift, not a link in the
  converter. I-Q correlation +0.004 to +0.019 on the six B recordings.
- **Second, smaller uncertainty (measured):** even with the clean-window prior, the filled-in values of the
  narrow-noise recordings spread +0.06 to +0.43 dB more than the file's analog spread (INS_0010_02 +0.43,
  DIS_0010_00 +0.03). So the box model itself is approximate for noise about one code wide, and R3a's 0.03 dB
  cannot be met there even with a perfect prior.
- **Not done (would be a further change):** fit the fill-in prior on band-off quiet samples only, or on clean
  windows. Left for a team decision; pair 2 is kept and stated as a limit.

### 8.3 Expected before the run (so the result can be compared)
R1, R2, R5, R6, R7 and the smoke build pass. R3a: pairs 1, 3, 5, 6 within 0.03 dB likely, pair 4 uncertain,
pair 2 fails (8.2). R3b: pair 2 fails, others uncertain (the DC now matches A's; the noise part is unchanged
from round 2). R4: pair 2 near its 0.5 dB limit.

### 8.4 Final run (frozen method; seed 20261217; code aaa71d1 + PR 40 a50c1cf merged, not committed, in a temporary copy)
Numbers: `docs/validation/A6_resnap_evidence_final.json`. "Noise" = M1's floor without DC (`floor_power_no_dc`).

| # | A / B | R3a change measured / predicted (diff) dB | noise part measured / model (dB) | R3a literal 6.1 (DC fixed) diff | R3b B vs A (dB) | R4 | Pair |
|---|---|---|---|---|---|---|---|
| 1 | AIR_0010_00 / DIS_0010_00 | +0.011 / +0.011 (+0.000) | -0.049 / -0.049 | +0.060 | +0.035 | PASS | **PASS** |
| 2 | DIS_0010_01 / INS_0010_02 | -1.053 / -1.616 (**+0.563**) | -1.073 / -1.656 | +0.561 | **+0.524** | FAIL (0.524 > 0.5) | FAIL (R3a, R3b, R4) |
| 3 | INS_0010_03 / MA1_0010_00 | +0.189 / +0.148 (**+0.041**) | +0.064 / +0.016 | +0.173 | +0.067 | PASS | FAIL (R3a) |
| 4 | MA1_0010_01 / MAV_0010_00 | +0.030 / +0.005 (+0.025) | -0.006 / -0.036 | +0.066 | **+0.104** | PASS | FAIL (R3b) |
| 5 | MAV_0010_01 / MIN_0010_00 | +1.122 / +1.082 (**+0.040**) | +1.127 / +1.092 | +0.038 | **+0.101** | PASS | FAIL (R3a, R3b) |
| 6 | MIN_0010_01 / AIR_0010_01 | +0.830 / +0.830 (+0.000) | +0.824 / +0.824 | +0.011 | -0.083 | PASS | **PASS** |

R1 (100% on A's codes), R2 (0 on empty codes), R5 (bit-identical), R6 (0 clipped message values), R7 (wrong file
raises) and A1's own parts of R4 (selection, gap floor within 0.016 dB, V4b) pass on 6/6. Smoke build PASS (400
examples, 189 with messages; `quantize`'s lock passed).

**Verdict: FAIL, 2 of 6 pairs pass** (round 1: 1, round 2: 2). R3a 3/6, R3b 3/6, R4 5/6.

Against 8.3 (written before the run): as expected for R1, R2, R5-R7, the smoke build, pairs 1 and 6 (R3a) and
pair 2 (all three). Not as expected: pairs 3 and 5 miss R3a by 0.041 and 0.040 dB; pairs 4 and 5 miss R3b by
0.004 and 0.001 dB (limit 0.1).

What the run shows:
- **The DC part is now predicted well:** DC after, measured vs model, within 1-4% on pairs 1, 2, 3, 4, 6 (pair 5:
  measured 3.03e-4, model 2.56e-4). Pair 6, the round-2 worst R3a miss (+0.53 dB), now matches to 0.000 dB.
- **What is left is the noise part, and it follows the fill-in prior excess measured before the run (8.2):**
  noise part measured minus model = +0.58 (pair 2; excess 0.53), +0.048 (pair 3; 0.11), +0.035 (pair 5; 0.07),
  +0.030 (pair 4; 0.08), 0.000 (pair 6; 0.004), 0.000 (pair 1; 0.000). Same order on all six; smaller than the
  excess where B is not turned up (A's rounding takes part of it). This supports 8.2's cause; it is not a proof
  (6 points, no fix tested).
- The literal 6.1 prediction (DC held fixed) would fail pairs 1, 3, 4 as well: the DC does move, by design.

### 8.5 Stated limits (for the team decision and the paper)
1. Pair 2 (B turned up x2.7, B = INS_0010_02 with a band signal 65% of its quiet time): R3a/R3b/R4 fail by about
   0.5 dB. Cause measured (8.2), argued to come mostly from the R3 test's quiet-time stand-in, not from built data.
2. The R3a 0.03 dB limit is missed by 0.04 dB on pairs 3 and 5, and R3b's 0.1 dB by 0.001-0.004 dB on pairs 4
   and 5. Correction (found after the run, while preparing the PR; no rule changed): 6.1's reason for R3b
   ("about 3x the spread between M1's two half-recording floors") under-states that spread. In M1's measurement
   files the two halves of one recording differ by 0.007 to 0.164 dB (RMS 0.08 dB over the 12 recordings;
   `floor_first_half` vs `floor_second_half`). So R3b's 0.1 dB is about the floor measurement's own
   repeatability, and misses of 0.001-0.004 dB over it are within that. A model sees one example (a few ms),
   where the floor's measuring noise is far larger. They are still FAILs under the rules as written.
3. The background offsets (floor, DC) are the same in examples with and without messages (the re-snap runs
   before messages are added), so these misses are not label clues. They are realism errors of the background.
4. Three rounds used the same 6 pairs; two method changes followed the data (7, 8). The fresh seed renews the
   randomness, not the data. A held-out check (V2) on recordings not used here is still needed.
5. Not done (would be a fourth change; needs a decision): fit the fill-in prior on band-off quiet samples or
   clean windows only.

## 9. New-recordings test of the re-snap (team decision P2; carried over to Phase B)

**The pass rules, the recordings, the pairs and the seed below were written and committed BEFORE any converter or
measurement file of the new recordings was made and before any re-snap run on them.** Validated by Abdelhamid (M3).

The question: does the re-snap (section 6, frozen in section 8) work on recordings it was not developed on? The
method is not changed: `src/swarmrf/realism/converter.py` and `scripts/validate_resnap.py` are identical to round 3's
(commit aaa71d1). There is one run. Whatever it shows is reported; nothing is changed after it to get a pass.

### 9.1 Pass rules
Judged per pair, on the numbers `validate_resnap.check_pair` returns.

| # | Old rule | Check | Pass rule |
|---|---|---|---|
| N1 | R1 | B-region samples on A's codes after the re-snap | >= 99.99% |
| N2 | R2 | B-region samples on A's empty codes | 0 |
| N3 | R3b, **new limit** | B's noise floor after the re-snap (measured on all of B's quiet time, as in 6.1) vs A's floor | within +-**0.25 dB** |
| N4 | R4 | A1's own checks with the re-snap in: sample selection before the re-snap; gap floor vs A's floor; the `both_real` control | selection equal; gap floor within +-0.5 dB; the control rises by more than 0.5 dB and is within 0.5 dB of the sum of the two floors |
| N5 | R3a | B's noise change, measured vs predicted | reported only, **not judged** (8.2: the 0.03 dB limit cannot be met for noise about one code wide) |
| N6 | R5 | samples outside the B region vs the output without the re-snap | 100% bit-identical |
| N7 | R6 | share of our message I and Q values clipped at A's limits | not above the Clopper-Pearson 95% upper limit of A's real bursts' clip share; other clip counts reported only |
| N8 | R7 | the re-snap with A's converter file given as B's | stops with an error |

**Verdict:** PASS only if all 6 pairs pass N1-N4 and N6-N8. Decided now, not after the run: **pairs 2-6 also get their
own result**, because pair 1 is the hard case that failed in round 3 and is expected to fail again (9.3). That second
result never replaces the overall verdict. 12-bit rounding stays on either way (P2).

"Off must fail": N1 is also measured on the same background without the re-snap. It must be below 99.99%. If it is
not on some pair, N1 shows nothing there and the report says so.

**Why 0.25 dB (N3):** the two halves of one recording differ by 0.084 dB RMS in floor (`floor_first_half` vs
`floor_second_half`, the 12 Phase A files); 0.25 dB is about 3 times that. With a correct method and normal errors of
that size, measuring noise alone fails at least one of 6 pairs about 2% of the time.

### 9.2 Recordings
The 18 flying recordings (CLEAN) of `FY.zip` that Phase A did not use, 3 per drone. Left out, by these limits:

| Left out | Reason | Limit |
|---|---|---|
| INS_0010_02, INS_0010_03 | same file as one of the 12 used ones | SHA-256 |
| AIR_0010_04, DIS_0010_02, DIS_0010_04 | clipped (0.19%, 2.0%, 5.3%) | >= 0.1% of the samples inside the activity mask on one extreme code (I or Q) that occurs >= 100 times (B3's rule) |
| DIS_0010_03 (and AIR_0010_04 again) | the receiver's gain changes inside the file: the quiet level steps by 7.3 dB at 0.40 s (18.6 dB at 0.35 s) and the offset jumps with it. One floor, one offset and one code table per recording cannot describe it | a step above 3 dB in the quiet level (10th percentile of 8 us window powers) between two 50 ms blocks |

Left: **12 recordings** (AIR 2, INS 1, MA1 3, MAV 3, MIN 3). No Disco and no high-gain recording is left.

| # | A | B | Why |
|---|---|---|---|
| 1 | AIR_0010_03 | INS_0010_04 | hard case: B turned up more than 2 times and a band signal in much of B's quiet time, like round 3's pair 2 |
| 2 | MA1_0010_02 | AIR_0010_02 | ordinary |
| 3 | MA1_0010_03 | MAV_0010_02 | ordinary |
| 4 | MAV_0010_03 | MIN_0010_02 | ordinary |
| 5 | MIN_0010_03 | MA1_0010_04 | ordinary |
| 6 | MIN_0010_04 | MAV_0010_04 | ordinary |

Each recording is used once and the two drones of a pair always differ. **Seed: 20261223** (never used for A6).
Message build settings as in 6.1 (R6). The converter and measurement files are made with the committed scripts
(`measure_converter.py`, `measure_recordings.py`) into `configs/realism/new_recordings/`; the Phase A files are not
touched. The always-on check of `measure_recordings.py` then compares the 12 new recordings with each other.

### 9.3 Expected before the run
Pair 1 fails N3 by about as much as round 3's pair 2 (+0.5 dB); pairs 2-6 pass; every other rule passes on all pairs.
After the 12 recordings are measured, and before the re-snap is run on them, one line per pair is committed here with
how much B is turned up and how much of B's quiet time holds a band signal. A pair is marked **risky** when B is
turned up more than 2 times or the band share is above 50%.

**Per pair, from the measured files (24bb341, no uncommitted changes; `A6_new_recordings_measured.json`), written before the re-snap is run
on any of these recordings.** The usable recordings came out exactly as in 9.2. "File vs floor" = A's noise in its converter file vs A's
measured floor (both without offset). The re-snap aims B's noise at the file's value and N3 compares it with the
floor, so this gap goes straight into N3. In round 3 it was +0.01 to +0.14 dB for the A recordings.

| # | A / B | B turned up (codes) | band signal in B's quiet time | risky? | A's file vs floor (dB) | Expected N3 |
|---|---|---|---|---|---|---|
| 1 | AIR_0010_03 / INS_0010_04 | x2.61 | 69% | **yes** | +0.04 | **FAIL**, about +0.5 dB |
| 2 | MA1_0010_02 / AIR_0010_02 | x1.05 | 0% | no | **+0.34** | **may well FAIL**, about +0.3 dB (below) |
| 3 | MA1_0010_03 / MAV_0010_02 | x0.98 | 0% | no | +0.05 | pass, about +0.05 dB |
| 4 | MAV_0010_03 / MIN_0010_02 | x1.09 | 12% | no | +0.10 | pass, about +0.1 dB |
| 5 | MIN_0010_03 / MA1_0010_04 | x0.98 | 1% | no | +0.03 | pass, about +0.05 dB |
| 6 | MIN_0010_04 / MAV_0010_04 | x0.93 | 26% | no | +0.03 | pass, about +0.05 dB |

**Pair 2 is a new worry, found while measuring.** MA1_0010_02's two halves differ by 0.35 dB in floor (0.12 dB or
less for the other 11), and its converter file reads 0.34 dB above its floor. A likely reason is a weak signal left
in some of its clean windows, which a mean (the file) picks up and a median (the floor) does not; this was not
checked. The pair, the limit and the method stay as committed, and pair 2 still counts among pairs 2-6.
Expected for every other rule: pass on all 6 pairs.

### 9.4 Seen before these rules were written (disclosed)
- Round 3's results. The 0.25 dB limit was chosen after them: under it, round 3's 6 pairs would score **5 of 6**
  (only pair 2, +0.524 dB, fails) instead of 2 of 6.
- B3's check (PR 61) had already read these recordings' clipping, floors and burst levels.
- For the choice of recordings: file sizes, hashes, shared stretches (none besides the two duplicates), the 12-bit
  grid, extreme codes, overall spread, and the quiet level and offset over time. The 3 dB limit was set after seeing
  the steps (7.3 and 18.6 dB; every other recording stays below 1.7 dB).
- The pairs were chosen knowing the floors: that is how pair 1 was picked as the hard case.
- **Not seen:** any converter file, band timing or re-snap result of the new recordings.

### 9.5 What this test cannot show
- The recordings are new, but the drones, the receiver and the dataset are the same as in Phase A. It says nothing
  about other receivers, about a high-gain recording, or about the Disco.
- N3 is measured on B's quiet time. B's noise under its own bursts, which is where the re-snap works in a built
  dataset, cannot be measured.
- 6 pairs are few: even 6 of 6 would leave a true pass rate as low as 61% possible (95%, one-sided).

### 9.6 Results (one frozen run)
Code and data commit bdc8100, no uncommitted changes, seed 20261223, re-snap code identical to round 3.
Numbers: `A6_new_recordings_evidence.json`.

| # | A / B | N1 on A's codes (without the re-snap) | N2 | N3 B vs A (dB) | N4 gap (dB) / control rise (dB) | N5 measured - predicted (dB, not judged) | N6 | N7 clipped message values | N8 | Pair |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | AIR_0010_03 / INS_0010_04 | 100% (0.02%) | 0 | **+0.537** | +0.003 / 1.51 | +0.548 | yes | 0 | yes | **FAIL** (N3) |
| 2 | MA1_0010_02 / AIR_0010_02 | 100% (0.06%) | 0 | **+0.359** | +0.035 / 7.61 | +0.020 | yes | 0 | yes | **FAIL** (N3) |
| 3 | MA1_0010_03 / MAV_0010_02 | 100% (0.00%) | 0 | +0.001 | -0.001 / 4.20 | +0.008 | yes | 0 | yes | PASS |
| 4 | MAV_0010_03 / MIN_0010_02 | 100% (0.02%) | 0 | +0.147 | -0.010 / **0.058** | +0.037 | yes | 0 | yes | **FAIL** (N4) |
| 5 | MIN_0010_03 / MA1_0010_04 | 100% (0.00%) | 0 | +0.034 | -0.002 / 1.89 | +0.057 | yes | 0 | yes | PASS |
| 6 | MIN_0010_04 / MAV_0010_04 | 100% (0.04%) | 0 | +0.056 | +0.006 / 7.34 | +0.095 | yes | 0 | yes | PASS |

**Verdict: FAIL, 3 of 6 pairs pass. Pairs 2-6 on their own: also FAIL (3 of 5).** N1, N2, N6, N7 and N8 pass on
6/6, N3 on 4/6, N4 on 5/6. Without the re-snap N1 fails on every pair, as it must.

Against 9.3 (written before the run): pairs 1 and 2 fail as warned, by about the expected amount; pairs 3, 5 and 6
pass as expected; **pair 4 was expected to pass and fails**, on N4's control.

### 9.7 Why the three pairs fail (looked at after the run; nothing was changed)
1. **Pair 1: the known weakness, now seen on a second pair.** B is turned up x2.6 and 69% of its quiet time holds a
   band signal. The miss is almost the same as round 3's pair 2 (+0.537 against +0.524 dB). This fits 8.2's cause
   (the fill-in is too wide in B's quiet time); it is still not proven by a fix.
2. **Pair 2: a new weakness, in the measured noise of recording A.** The miss (+0.36 dB) is the gap between A's
   converter file and A's floor (+0.34 dB, known before the run). N5 agrees within 0.02 dB, so the re-snap did what
   its input told it to do; the input is too high. In MA1_0010_02 the clean windows still hold other signals: their
   mean power is far above the median near +-20 MHz (about 7 dB) and by about 0.7 dB at 6-15 MHz (its own band). The
   comparison MA1_0010_04 has at most 1.3 dB in any 1.5 MHz slice. The converter file uses a mean, the floor a median.
3. **Pair 4: the control could not work on this pair, so this is a flaw in our rule, not in the re-snap.** N4's
   control adds both real noises and must raise the floor by more than 0.5 dB. After normalization B's floor is only
   1.4% of A's (MAV_0010_03 is a weak recording), so the most it can add is 0.06 dB. It added 0.058 dB, 0.002 dB off
   the sum of the floors. The floors were already known, so this should have been noticed before the rules
   were committed. The rule stays as written and the pair stays a FAIL. The re-snap's own numbers on it pass
   (N3 +0.147 dB, gap -0.010 dB).

### 9.8 What it means
- **Works on new recordings:** B's samples sit on A's codes and never on empty ones, everything outside B's region is
  untouched, no message value is clipped, and a wrong file is caught (6/6 each).
- **Does not hold in general:** B's noise level matches A's within 0.25 dB on 4 of 6 pairs. The error is
  up to +0.54 dB, always upward.
- Rounding stays on (P2). As in 8.5 (3), the re-snap runs before messages are added, so this error is the same with
  and without a message: it is a realism error of the background, not a direct clue to the label.
- **State as a limit:** the noise in B's bursts can be up to about 0.5 dB too high when B is turned up more than
  2 times, or when recording A's converter file reads above its floor. Both can be checked per pair **before**
  building, from the measurement and converter files.
- Options for the team, none done here (each is a method or pairing change that needs new rules and a new test): leave
  such pairs out; make the quieter recording A; take the converter noise with a median, as the floor does.

### 9.9 Validation sign-off
**Status (1 Jan 2027): reviewed by M3; no independent rerun recorded.** On 24 Dec Abdelhamid (M3) reviewed the order
of the commits, the unchanged re-snap code, the tests and the three failures, and agreed with the FAIL verdict (PR 63). The
recordings for the rerun were not available on the laptop used. The line below stays empty until it is done.

To rerun: a clean checkout of **bdc8100** and the `FY_new` files. The script stops on later versions of `main`, because B5 added a
function (`round_whole`) to `converter.py`, and the script only accepts round 3's exact file.

Changed after the run (1 Jan 2027, asked for in M3's review): the script stops when two files in `--new` have the same name.
The 18 files have different names, so the results above are not affected.

`Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

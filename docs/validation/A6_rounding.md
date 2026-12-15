# Gate report: A6 12-bit rounding (`quantize`)

Owner: Mohammad Ghabboun (Member 2) · Date: (filled in at the official run) · Commit: (filled in) ·
Config: (filled in) · Seed: (filled in)

**Status: pass rules only.** This section was written and committed **before** any official run. After the
rules are checked (Member 1) they do not change; if a check fails, the code is fixed, not the rule.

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
(after the official run)

## 4. Verdict
(after the official run)

## 5. Measured vs assumed
- Measured from the data: each recording's average and spread as used by `normalize`, its code table, its
  limits, its quiet-noise average and spread (converter file).
- Assumed: the fill-in draws each sample on its own; real noise samples are linked to their neighbours (the
  noise is filtered), so this is an approximation, tested by V1g/F. I and Q have separate tables; Q's
  half-width codes probably depend on I too (a digital correction mixing I into Q), so this is an
  approximation, tested by W. The cause of the empty codes (a digital gain/phase/DC correction after the
  converter, then rounded again) is a hypothesis; we copy the pattern, not the cause.
- Not covered: recording B's samples where only B transmits sit on B's stretched grid (background step A1,
  Member 4), not on A's codes. Reported there.

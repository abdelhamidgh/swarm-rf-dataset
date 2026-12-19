# Gate report: A2 message loudness (`snr_mode: floor`)

Owner: Abdelhamid Ghannam (Member 3) · Pass rules written: 2026-12-13, **before any check was run**

**What the step does:** with `snr_mode: floor`, every message is scaled so that its mean power is
`floor_power × 10^(msg_snr_db / 10)`, where `floor_power` is the receiver noise floor of the recording the
messages sit on (from the measurement file, measured by Member 1 when the band signal is off). Only the
amplitude changes (one real, positive gain per message): not the phase, the length or the timing.
**Why:** with a fixed power (1.0), the same message has a different SNR in every recording, because the
recordings' noise floors differ (about 19 dB between our two local recordings).

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| **V1a** known truth (code) | SNR of `scale_to_snr(msg, floor, snr)` = 10·log10(mean\|y\|² / floor), on synthetic messages: 6 targets (−10, 0, 10, 20, 30, 40 dB) × 4 floors (1e-4, 5e-4, 1e-2, 4e-2) × 5 message types | every case within **±0.01 dB** of the target; same length; y/x is one real positive constant (phase unchanged, max angle error < 1e-6 rad) |
| **V1a** bad input | floor None / 0 / negative / NaN; all-zero message | each raises ValueError |
| **V1b** known truth (pipeline) | every inserted message in a build with `snr_mode: floor`: power of (stream with messages − stream without) over the message samples ÷ the floor used | within **±0.01 dB** of `msg_snr_db` for 100% of messages; the log's `msg_snr_db` and `msg_power` agree with it; both traffic modes; also with `freq_shift_ppm: 20` |
| **V1c** nothing else changes | `snr_mode: floor` vs `fixed`, same seed | same messages at the same samples (insertion log identical except `msg_power`, `msg_snr_db`); labels identical except `msg_snr_db` |
| **V2** held-out real (needs Member 1's floors) | blind SNR estimate from the data around each message, independent of the measurement file: local floor = mean power of the quiet samples of the same gap outside the message (≥ 0.2 ms of them); message power = mean power in the message window − local floor. Messages in the half of each recording **not** used to measure `floor_power` (held out in time), band signal off | at target 20 dB: **≥ 95%** of these messages within **±0.5 dB** of the target, on **every** recording (95% block-bootstrap interval of the share reported). Band-on messages reported separately, no pass rule |
| **V3** real-vs-real margin | N/A: the SNR is a setting, not a property of real data. The ±0.5 dB tolerance is the plan's; the spread of the blind estimator itself (same estimator on message-free windows) is reported | reported, no pass rule |
| **V4** negative controls | the V2 rule on deliberately broken versions: (a) floor × 2 (3 dB off); (b) the other recording's floor (A/B swapped), on pairs whose floors differ by > 1 dB; (c) `snr_mode: fixed` | (a) and (b) must **FAIL** V2; (c) must show an SNR spread across recordings > 3 dB |
| **V5** ablation | spread (max − min) of the achieved SNR across recordings, without the step (`fixed`) vs with it (`floor`, target 20 dB) | without: ≥ 3 dB; with: ≤ 0.5 dB |

## 2. Data
- V1a: synthetic messages (protocol message types via the pipeline's own modulator).
- V1b, V1c: the demo corpus and our two local CLEAN recordings (AIR_0001_00, MA1_0001_00, hovering) with
  floors from the dummy or local measurement files. These checks test the code, so the floor values do not matter.
- V2, V4, V5: the team's 12 CLEAN flying recordings (two per drone model) with Member 1's measurement files.
  Not run until those files exist.

## 3. Results
**V1a–V1c (code, `tests/test_loudness.py`, 40 tests): all PASS.** SNR within ±0.01 dB for every target ×
floor × message type × starting power; phase and length unchanged; bad floors refused; inside the pipeline
every inserted message hits the target within ±0.01 dB in both traffic modes, also with the frequency shift
on and with `both_real`; switching the step on changes nothing but the message power and `msg_snr_db`.

**V2, V4, V5: not run yet** (they need Member 1's measurement files for the 12 CLEAN flying recordings).

*Practice run, NOT the gate result* (13 Dec, `scripts/validate_loudness.py --practice`, our 2 local
hovering recordings, floors taken by me as the plain mean quiet power of the first half, band signal NOT
removed, checked on the second half, target 20 dB):

| Recording | Messages | Within ±0.5 dB | Median |
|---|---|---|---|
| AIR_0001_00 | 190 | 95.8% (CI 91.6–98.9) | 20.11 dB |
| MA1_0001_00 | 156 | 26.3% (CI 13.7–40.0) | 20.72 dB |

All negative controls were caught (floor × 2 and swapped floors: 0% within; fixed power: 19.1 dB spread).
The Mavic Pro failure is the expected one: its quiet gaps hold the switching band signal (Member 1's
finding), so a floor that includes the band is too high and the local floor jumps from gap to gap. It
confirms that `floor_power` must be measured with the band OFF and that V2 must judge band-off messages
only (the script does this automatically once `measure.find_band` exists).

### Extra held-out run (18 Dec): 2 recordings no one tuned on (not the gate's 12)
`scripts/validate_loudness.py`, same rules, not changed. Data: our 2 local CLEAN **hovering** recordings
(AIR_0001_00, MA1_0001_00), re-conditioned with the current code; measurement files made with Member 1's
`measure_recordings.py` (unchanged); `floor_power` = the **first half's** floor, checked on the **second half**;
band times known (band-off gaps only). Evidence: `A2_extra_heldout_evidence.json`.

| Check | AIR_0001_00 | MA1_0001_00 | Rule | Result |
|---|---|---|---|---|
| V2 within ±0.5 dB | 83.3% (CI 72.5–95.0), median 19.75 dB, n = 78 | 1.4% (CI 0–4.3), median 19.02 dB, n = 69 | ≥ 95% | **FAIL** |
| V4a floor × 2 | 0.0% | 3.8% | must fail | caught |
| V4b floors swapped | 0.0% | 0.0% | must fail | caught |
| V5 spread across recordings | with step 0.73 dB, without 19.10 dB | | ≤ 0.5 / ≥ 3 dB | **FAIL** (0.73 > 0.5) |

**Diagnosis (after the run; no rule or code changed).** The step itself is exact (V1). The miss is a
**definition mismatch**: `floor_power` (Member 1) is the receiver noise only (clean windows: other radios' short
packets, band signals and DC left out), while the blind estimator measures everything in the gap. In band-off
gaps of the held-out half, the mean power is above `floor_power` by +0.27 dB (AIR) and +1.14 dB (MA1), about the
same at every distance from the burst edges (0.1–5 ms), so it is not burst leakage but the short packets of
other radios that stay in the real gaps. So `msg_snr_db` is the SNR **against the receiver noise**; against the
whole real background it is about 0.3 dB (AIR) to 1.1 dB (MA1) lower.

**Decision needed (team):** (a) keep SNR = against receiver noise (standard: interference is not noise; report
the SINR offset per recording) and judge V2 with an estimator that also leaves out other radios (a change after
the data, to be disclosed); or (b) set the loudness against the whole background (`floor_plain_mean`-like),
keeping V2 as written. Until then A2's V2 is **FAIL** as written.

## 4. Verdict
V1 PASS. V2 and V5 **FAIL as written** on the extra held-out run (definition mismatch, see above); V4 controls
behave as required. The gate run on the team's 12 recordings is still to do.

## 5. Measured vs assumed
- Measured: each recording's noise floor (Member 1); the achieved SNR of every message.
- Assumed: the target SNR value (`msg_snr_db`, a setting). The same SNR for every message is a Phase A
  choice; Phase B changes it with distance.

## 6. Change after the data (19 Dec, team decision P1 = A), written BEFORE the official run
Team decision (Phase_A_Decisions answers, 19 Dec): **SNR = message power over the receiver noise only**
(other radios count as interference, reported as SINR). The extra held-out run (section 3) showed the old V2
estimator measured the SNR against everything in the gap, so V2 and V5 change as follows. Disclosed as a
change made after seeing data; it comes **before** the official run on the team's 12 recordings.

| Check | Metric (new) | Pass rule |
|---|---|---|
| **V2'** | per message: SNR_hiss = (mean power in the message window − mean power of the gap's quiet samples outside it) ÷ **the held-out half's receiver noise floor, measured with Member 1's `measure_floor`** (band and other-radio packets left out, `find_band`'s masks, second half only). Loudness set from the **first half's** floor (`floor_first_half`). Band-off gaps only | ≥ 95% of messages within ±0.5 dB of the target, on every recording (95% block-bootstrap interval reported) |
| **V2'-SINR** | per message: (same message power) ÷ the gap's quiet power outside the message | reported per recording, no pass rule (the SINR offset = SNR − SINR) |
| **V4** | unchanged: floor × 2, floors swapped, fixed power | must FAIL V2' |
| **V5'** | spread (max − min) of the median SNR_hiss across recordings, with vs without the step | with ≤ 0.5 dB; without ≥ 3 dB |
| **In-band SNR** | Member 1 computes it per recording from the noise spectrum in the measurement files | reported |

The SNR in the labels (`msg_snr_db`) is over the **full 60 MHz**; this is stated in the data card.

### 6.1 Result of V2'/V5' (19 Dec), extra held-out pair (the 12 still to do)
Same 2 local hovering recordings as section 3 (so **not new data**: they were seen in section 3 before these
rules were written; the official run on the team's 12 is the gate). Loudness from `floor_first_half`, checked on
the second half. Script `scripts/validate_loudness.py` (commit 87af00f). Evidence: `A2_v2prime_extra_evidence.json`.

| Check | AIR_0001_00 | MA1_0001_00 | Rule | Result |
|---|---|---|---|---|
| V2' within ±0.5 dB | **100%** (n = 78), median 19.80 dB | **100%** (n = 69), median 19.98 dB | ≥ 95% | **PASS** |
| SINR (reported) | median 19.75 dB (offset 0.06 dB) | median 19.02 dB (offset 0.96 dB) | — | reported |
| Floor first vs second half | +0.197 dB | +0.023 dB | — | explains AIR's 19.80 |
| V4a floor × 2 | 0% | 0% | must fail | caught |
| V4b floors swapped | 0% | 0% | must fail | caught |
| V5' spread | with 0.17 dB, without 18.18 dB | | ≤ 0.5 / ≥ 3 dB | **PASS** |

AIR's median of 19.80 dB is the receiver noise itself changing by 0.2 dB between the two halves of the
recording (the loudness uses one half, the check the other): this is the floor's real drift, not an error of the
step.

**Verdict on this pair: PASS** under the revised rules. Gate verdict: after the official run on the 12.


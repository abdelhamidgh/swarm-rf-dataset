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
(to be filled after the run; the pass rules above are not changed)

## 4. Verdict
(pending)

## 5. Measured vs assumed
- Measured: each recording's noise floor (Member 1); the achieved SNR of every message.
- Assumed: the target SNR value (`msg_snr_db`, a setting). The same SNR for every message is a Phase A
  choice; Phase B changes it with distance.

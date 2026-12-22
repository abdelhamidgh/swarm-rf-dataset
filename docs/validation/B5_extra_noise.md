# Gate report: B5 extra background noise (a noisier place), rounded with the whole stream

Owner: Mohammad Ghabboun (M2) · Validator: Abdelhamid Ghannam (M3) · Date: 22 Dec 2026 · Commit: 3b9bf72 (rules: 97ab52f)
· Script: `scripts/validate_extra_noise.py` · Seed: 20261222

Status: **owner run: all rules PASS (the preset part of B5-h is open: no preset uses extra noise yet). Waiting for the validator.**

## 0. What B5 does
1. **Noise on the whole signal**, so that the floor becomes `extra_noise_db` higher. Added power = floor x (10^(rise/10) - 1),
   floor = recording A's `floor_power` (the same floor `msg_snr_db` uses, team decision P1; it holds the receiver's small
   constant offset too).
2. **Shape** (`extra_noise_type`): `fitted` = the noise has recording A's own measured noise shape (`filter_shape_db`),
   because noise from outside passes the receiver's filter; `awgn` = flat over the whole 60 MHz, for comparison only (it
   would lift the band edges far more than the centre). The Phase A noise models are not used: they exist for only 4 of
   the 12 recordings.
3. **12-bit rounding of the whole stream** (`adc_bits: 12`). Every sample changes, so every sample is rounded again on
   recording A's codes: the background's lost fine value is filled in inside its code's box, message and noise are
   added, the sum is looked up in A's code table and clipped at A's limits. The fill-in uses the spread of the signal
   **around that sample** (short windows), not the quiet noise's spread, which is wrong inside bursts. A background
   sample at A's limits stays there (its real value is lost).

## 1. Pass rules (written BEFORE any run)
| # | Check | Metric | Pass rule |
|---|---|---|---|
| B5-a | V1 floor rise, no rounding | rise set to 1, 3, 6 and 10 dB; `floor_power` after / before, measured by Member 1's `floor_details` on the recording's clean windows (at least 1 million samples) | within ±0.05 dB of the set rise, all 12 recordings, every value |
| B5-b | V1 noise shape (`fitted`) | spectrum of the added noise in 1 MHz bins (20 million samples) vs the recording's measured shape, both scaled to the same total power | within ±0.3 dB in every bin, all 12 recordings; `awgn` must FAIL on DIS_0010_00 and AIR_0010_01 |
| B5-c | V1 floor rise, with rounding | as B5-a with `adc_bits: 12` | within ±0.05 dB of the **predicted** rise: the noise power after A's code table with the added noise / without it (I and Q added; the constant offset, which noise does not change, added to both), all 12 recordings, every value |
| B5-d | SNR label | `msg_snr_db` of every message, B5 on vs off, 6 pairs | identical |
| B5-e | shortcut check | share of samples on recording A's 12-bit codes, swarm vs no-swarm examples of a full build, 6 pairs, rise 3 dB | at least 99.9% in both, difference under 0.1 percentage points, every pair |
| B5-f | negative control for B5-e | the same with only the message parts rounded (the old way) | must FAIL, every pair |
| B5-g | "off" must fail | B5-a with `extra_noise_db: 0` against a set rise of 3 dB | must FAIL, all 12 recordings |
| B5-h | range | B5-a at every step from 0 to 10 dB (1 dB steps); rises used by scenario presets | B5-a holds at every step; presets inside 0-3 dB |
| B5-i | rounding inside bursts | synthetic burst (normal, spread 40 codes for MIN, 25 for MAV) on the code tables of MIN_0010_00 / _01 and MAV_0010_00 / _01, rise 1 and 3 dB, 2 million samples: distance (total variation, 0 = identical) between our code histogram and that of a receiver that saw the same smooth signal with the same noise | at most 0.01, I and Q, every case; the quiet-noise fill-in must FAIL (I channel, every case) |
| B5-j | off = unchanged; own stream | build with B5 off vs the code before this branch; messages and their places with B5 on vs off | off: bit-identical; on: same messages, same places |

Reasons for the numbers: with 1 million samples the measured rise scatters by about 0.006 dB. The table prediction of B5-c
was within 0.007 dB of a simulated true receiver on all 12 tables. For B5-i the quiet-noise fill-in gave 0.022-0.047 and
the burst's own spread 0.002-0.003 in simulation. The ±0.3 dB of B5-b is a choice, not derived from a source.

Validation protocol: V2 (held-out real data), V3 (real-vs-real margin) and V5 do not apply: there is no recording of the
same drones in a noisier place.

## 2. Data and sources
- The 12 CLEAN recordings of Phase A (B5-a, c, g, h; whole recordings), their 6 pairs of Phase A with a `one_real` background
  (B5-d, e, f), their measurement files (`configs/realism/measured`) and code tables (`configs/realism/converter`).
- Output shape of filtered noise = filter shape x input: MIT 6.661 course notes, chapter 2.
- Realistic range (limit to state): ITU-R P.372's man-made noise model covers only 0.3-250 MHz. Ofcom (2024) found man-made
  noise above 1 GHz mostly under 10 dB above thermal noise; with an assumed receiver noise figure of about 7 dB that is
  a floor rise of at most about 4.5 dB. Hence 0-3 dB for presets.

**Seen before these rules were written** (disclosed): simulations on the 12 code tables and noise shapes (B5-b, c, i),
which changed three rules of the 20 Dec draft: the shape, the fill-in inside bursts, and B5-c's prediction (it was "set rise plus
step^2 / 12", wrong by up to 0.32 dB). Also compared from committed files: the floor of the measurement file and the noise of
the code table differ by up to 0.14 dB, so B5-c's prediction is a ratio inside the table and never mixes the two. The
layer did not exist, and no recording had been given extra noise.

**While writing the code, before the frozen run:** the script was tried on made-up recordings only (noise and bursts drawn
through the code tables of MIN_0010_00 and MAV_0010_00). No rule changed. Two details the rules left open, fixed then: the
fill-in's windows are 1,024 samples (17 us), and B5-j's comparison with the old code is one full pair build (AIR_0010_00 +
DIS_0010_00).

**The frozen run was started twice, with the same seed and the same rules.** The first run (commit 20f103a) stopped without
a verdict: pair 1 has AIR_0010_00 as recording A, whose I/Q flaws could not be measured (its measurement file: "mostly noise
near the centre"), so the receiver-flaws step (A4) refuses it. This is a known gap of A4, not of B5. By then B5-a, b, c, g, h, i had been computed for all
recordings and B5-d, e, f, j for pairs 2-6, all inside the limits. Only the script was changed: receiver flaws are left
out for pair 1, and the pairs are built before the recordings are measured. The layer's code is the same in both runs.

## 3. Results
Frozen seed, no uncommitted changes. Numbers: `B5_extra_noise_evidence.json`.

| # | Result | Pass? |
|---|---|---|
| B5-a | worst error 0.019 dB (MA1_0010_01, 6 dB); at least 12.3 million clean samples per recording | PASS |
| B5-b | `fitted`: worst bin 0.03 dB. `awgn` fails on all 12 recordings: 4.2-4.5 dB off at worst on INS, MIN, MA1 and MAV, 9.2 dB on AIR_0010_01, 9.7 dB on DIS_0010_01, about 20-21 dB on AIR_0010_00 and DIS_0010_00 | PASS |
| B5-c | worst error 0.044 dB (MA1_0010_01, 1 dB). The rounding itself moves the rise by up to 0.26 dB from the set value (MIN_0010_00, 3 dB), and the code table predicts it | PASS |
| B5-d | all 1,467 messages: same `msg_snr_db` | PASS |
| B5-e | 100% of the samples on A's codes, swarm and no-swarm, all 6 pairs | PASS |
| B5-f | old way: 5.2-6.0% (swarm) and 0.04-0.07% (no-swarm) on the codes, so it fails on every pair, as it must | PASS |
| B5-g | off gives a rise of 0 dB, so it fails, as it must | PASS |
| B5-h | every step from 0 to 10 dB within 0.019 dB. **Presets: not tested**, none uses extra noise yet | PASS (steps) |
| B5-i | our fill-in: at most 0.0036. Quiet-noise fill-in: 0.021-0.046 (I), fails in every case, as it must | PASS |
| B5-j | off: pair 1's build has the same SHA-256 as with the `phaseB` code before this branch; on: same messages, same places, all 6 pairs | PASS |

B5-c comes close to its limit on MA1_0010_01 (0.038-0.044 dB at 1, 3 and 6 dB). It is also the recording where the measured floor and the
code table's noise disagree most (0.14 dB, section 2); that is the likely reason, not tested.

## 4. Verdict
Owner: the floor rises as set, with the recording's own noise shape, and the whole stream sits on recording A's codes in both
classes, so rounding does not give the swarm away. B5-f shows why this was needed: with only the messages rounded, the share of samples on
the codes separates the classes at once. This does not show that the added noise is like a real noisier place (section 5).

## 5. Measured vs assumed
- Measured: each recording's floor, noise shape and code table.
- Assumed: noise from outside has the same shape as the receiver's own measured noise (part of that noise may enter after the
  filter); it is normal, steady, and equal at every antenna. At 2.4 GHz a noisier place is mostly Wi-Fi and Bluetooth
  (B6), not steady noise.
- Limits: the fill-in is a guess of the value the converter lost, so the re-rounded stream is right as a whole, not sample by
  sample. The strongest samples of a clipped recording (AIR_0010_00) stay clipped whatever is added.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Abdelhamid Ghannam (M3)
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

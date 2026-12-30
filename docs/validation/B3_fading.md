# Gate report: B3 fading (each message a little stronger or weaker, at random)

Owner: Mohammad Ghabboun (M2) · Validator: Abdelhamid Ghannam (M3) · Date: 22 Dec 2026 · Commit: a1f9670 (rules: 85317d0)
· Script: `scripts/validate_fading.py` · Seed: 20261221

Status: **owner run: all rules PASS; B3-e checked on the scenario presets on 25 Dec. Validator approved PR 61 (23 Dec); signed line pending.**

## 0. What B3 does
Reflections add to the direct signal, sometimes helping it and sometimes cancelling it. Each message gets one random
complex gain h with average power 1 (`fading: rician`):

  h = e^(j theta) ( sqrt(K / (K + 1)) + sqrt(1 / (K + 1)) z ),   z complex normal with E|z|^2 = 1, theta even on the circle

K (`rician_k_db`) = power of the direct part / power of the scattered part. |h|^2 moves the message's SNR (`fade_db`), the
phase of h turns the message. h is drawn new for every message; it stays constant inside a message (0.20-0.26 ms, far
shorter than the time the channel stays the same at 2.44 GHz: about 22 ms at 1 m/s, 2-5 ms at 10 m/s).

**K per scenario: 15 dB for open land / countryside, 10 dB for city** (section 2).

## 1. Pass rules (written BEFORE any run)
| # | Check | Metric | Pass rule |
|---|---|---|---|
| B3-a | V1 K | K = 7, 10, 15, 20 dB, 10,000 gains each; K measured back with the moment formula (Greenstein et al., 1999) | within ±0.5 dB, every K |
| B3-a2 | V1 shape | the 10,000 sizes of h vs the exact Rician distribution (Kolmogorov-Smirnov) | p >= 0.001, every K |
| B3-b | V1 average power | mean of the 10,000 values of the power of h | 0.97-1.03, every K |
| B3-c | V1 phase | length of the average unit vector of the 10,000 phases | under 0.05, every K |
| B3-d | V1 real pipeline | logged `fade_db` vs the message's measured power change (fading on vs off): 2,000 messages through the chain at 60 MS/s, and every inserted message of two builds (`per_gap`, `simulated`) on silent gaps | within 0.05 dB, **every** message |
| B3-e | literature range | every K used in a scenario preset | inside 7-20 dB (section 2) |
| B3-f | consistency with real bursts | sizes of the level jumps (dB) between two bursts of one drone 100-300 ms apart, in **new recordings never used before**; ours: jumps between messages (independent gains), K = 10 and 15 dB. Bursts and messages: only those within 6 dB of the median level ("main group") | our median and our 90th percentile both inside the lowest-to-highest range of the new recordings, for K = 10 and for K = 15; K = 25 and fading off must FAIL |
| B3-g | "off" must fail | B3-a on `fading: off` | must FAIL |
| B3-h | own random stream | the builds of B3-d, fading on vs off | same messages, same places; only `fade_db`, SNR and power differ |

**How B3-f is measured (fixed now).**
- Recordings: the 18 files of the FY subset not used in Phase A (`FY_new`, 3 per drone), minus (1) files identical to one of the
  12 used ones (SHA-256), (2) clipped files: at least 0.1% of the samples inside the drone's activity mask sit on the
  recording's lowest or highest code (I or Q) and that code occurs at least 100 times, (3) files with no valid floor or fewer than 200 jumps.
  Every file left out is named. At least 8 must remain, else B3-f is not run and stated as a limit.
- Burst levels: Member 1's `own_burst_levels` (PR 50, commit 09cee73), usable bursts only (`trimmed`, not `at_edge`,
  above the floor); floor: Member 1's `floor_details`. Jumps: all pairs of main-group bursts whose starts are 100-300 ms apart.
- Why 100-300 ms: our position messages of one drone are about 200 ms apart. Bursts a few ms apart see nearly the same channel.

**What B3-f can and cannot show.** It is a consistency check, not a proof of K. Real jumps also hold the drone's own power
changes, so they are an upper bound on fading. It can reject fading that is too steady (K = 25, off). It is weak against
fading that is too strong: a simulation before these rules showed that the 6 dB cut, which must be applied to both sides, hides
most deep fades (K = 3 dB: median jump 3.55 dB without the cut, 2.75 dB with it). K = 0 and 3 dB are therefore reported,
not judged. The evidence for K is the literature.

Reason for ±0.5 dB (B3-a): the moment method scatters by 0.06-0.09 dB with 10,000 gains; 99.9% of 2,000 simulated runs were
within 0.27 dB.

Validation protocol: V2 / V3 take the form of B3-f; V5 does not apply (no recording has a known K).

## 2. Data and sources
| K | Source |
|---|---|
| fixed 15 dB, aerial links | 3GPP TR 36.777, Annex B.1.3 (read from a transcription, github.com/MehdiZD97/3gpp-tr-library; to be checked against the 3GPP document) |
| 20 dB clear view, 10 dB blocked | 3GPP TR 36.777, Annex B.1.1 (same note) |
| mean 12.6 dB clear view, 1.8 dB obstructed; 2.5 GHz, drone at 15 m | Rodriguez-Pineiro et al., arXiv:2007.11502, Fig. 9b |
| about 15 / 10 / 7 dB; 2.5 GHz, hovering at 10 / 20 / 30 m, receiver held by a person | Badi et al., IEEE TVT 71(1), 2022 |
| 4.9 dB in one case among buildings; 2.5 GHz | Aoki and Honda, Drones 9(2):86, 2025 |

New recordings: `FY_new` (kept outside git). They are also meant for the A6 new-recordings test; this check reads their burst
levels, clipping and floors, so A6's report must say so.

**Seen before these rules were written** (disclosed): the jumps of 11 of the 12 used recordings (median 0.68-2.82 dB, 90th percentile 1.73-8.98 dB at
100-300 ms), and the jumps K would give. K = 15 / 10 dB was chosen knowing them; that is why B3-f uses other recordings. Of the new
recordings only file sizes and a byte comparison had been seen. The layer did not exist.

## 3. Results
One run on the frozen seed, no uncommitted changes. Numbers: `B3_fading_evidence.json`.

| # | Result | Pass? |
|---|---|---|
| B3-a | K = 7 / 10 / 15 / 20 dB measured back as 6.97 / 9.96 / 14.93 / 20.08 dB | PASS |
| B3-a2 | p = 0.040 / 0.561 / 0.328 / 0.378 | PASS |
| B3-b | 1.015 / 1.004 / 1.003 / 1.001 | PASS |
| B3-c | 0.002 / 0.014 / 0.013 / 0.005 | PASS |
| B3-d | worst error below 0.000001 dB: 2,000 messages in the chain, 43 + 32 messages in the two builds | PASS |
| B3-e | presets (f467974, `configs/scenarios/`): countryside K 15 dB, city K 10 dB, both inside 7-20 dB; open_field has fading off. Checked on 25 Dec, after the frozen run; no rule changed. Also enforced by `tests/test_b8_loss.py` | PASS |
| B3-f | see below | PASS |
| B3-g | with fading off K has no finite value, so B3-a fails, as it must | PASS |
| B3-h | same messages and places in both builds; every gain is new | PASS |

K = 7 dB gave the least comfortable numbers of a, a2 and b (all inside the limits). Extra check after the run, other seeds, 3 x 300,000 gains at
K = 7 dB: mean power 0.999 / 1.001 / 0.999, K 7.01 / 6.98 / 7.04 dB, p = 0.53 / 0.65 / 0.35, so that was chance.

**B3-f, 13 new recordings.** Left out of the 18 files: INS_0010_02 and INS_0010_03 (identical to the used ones), AIR_0010_04,
DIS_0010_02 and DIS_0010_04 (clipped).

| Level jumps 100-300 ms apart (dB) | Median | 90th percentile | Inside the range? |
|---|---|---|---|
| Real, lowest to highest recording | 0.89-3.24 | 2.29-7.52 | |
| Real, middle recording | 1.68 | 4.93 | |
| Ours, K = 15 dB | 1.03 | 2.56 | yes |
| Ours, K = 10 dB | 1.75 | 4.36 | yes |
| Ours, K = 25 dB (control) | 0.33 | 0.81 | no, as it must |
| Fading off (control) | 0 | 0 | no, as it must |
| Reported only: K = 20 / 7 / 3 / 0 dB | 0.59 / 2.27 / 2.75 / 2.97 | 1.44 / 5.44 / 6.53 / 7.02 | no / yes / yes / yes |

## 4. Verdict
Owner: the generator and its wiring are correct, and both K values are consistent with real bursts. **B3-f does not pick a K:** every
tested value from 0 to 15 dB passes, only steadier fading is rejected. K = 15 dB sits near the calm end (its median jump is larger than in only 2 of
the 13 recordings), K = 10 dB is close to the middle recording. Real jumps also hold the drone's own power changes, so this does not show that
15 dB is wrong. The evidence for both values is the literature in section 2.

## 5. Measured vs assumed
- Assumed: Rician fading, K per scenario, a new independent gain per message (two messages of one drone a few ms apart would share
  theirs in reality), and that values measured with other receivers hold for ours. Our receiver is 1.5 m above the ground, where K
  can be much lower than on a mast; the literature shows values down to about 0-5 dB in obstructed or awkward positions.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Abdelhamid Ghannam (M3)
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

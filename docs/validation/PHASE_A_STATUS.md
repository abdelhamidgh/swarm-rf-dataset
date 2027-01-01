# Phase A validation status (19 Dec 2026)

Every Phase A step is **built and merged** into `phaseA`. All new settings are **off by default**, and the default
build is bit-identical to before. Full test suite: 909 passed, 1 skipped (the empty "not built yet" list), with all
Phase A pull requests merged together.

This page says, honestly, what each step's validation has shown so far and what is still open. Every report used
the same protocol (`README.md`: pass rules written before the run, V1 known truth, V2 held-out real data, V3
real-vs-real margin, V4 negative controls, V5 ablation).

## 1. Status per step

| Step | What it does | Owner | Report | Result | Still open |
|---|---|---|---|---|---|
| **A0** measurements | noise floor (band off), band signals, receiver flaws, one file per recording | M1 | `A0_measurements.md` | **PASS** (V1 known truth, V3 margins, V4 controls, V5) | 2 rules set after the numbers were seen (marked); V3 margins wide (recordings normalised by average power) |
| **A1** background | one real noise at one level (B scaled to A's floor; A everywhere; B where only B transmits) | M4 | `A1_background.md` | **PASS** on 6 pairs (V1, V4) | main checks are true by construction; rerun with the committed script; noise-shape test (B's scaled noise vs A's); V2, V3, V5 |
| **A2** loudness | message power set from the recording's receiver noise (`snr_mode: floor`) | M3 | `A2_loudness.md` | **V1 PASS**; V2'/V5' **PASS** on an extra held-out pair (100% / 100% within ±0.5 dB) | official run on the team's 12 recordings; first V2 FAILED (SNR definition), rules changed by team decision P1 (disclosed) |
| **A3** frequency shift | one fixed offset per sender (±20 ppm) + a start phase per message | M2 | `A3_freq_shift.md` | **PASS** (V1a–V1f, V4) | V2/V3/V5 not applicable (no real carrier of our protocol); rerun with the shipped pipeline (`one_real`, loudness, flaws, rounding) done 1 Jan 2027: PASS (`A3_freq_shift.md`, section 6), waiting for the validator |
| **A4** receiver flaws | measured I/Q imbalance + filter shape on our messages only | M2 (+ M1) | `A4_receiver_flaws.md`, `A4_receiver_flaws_heldout.md` | **PASS** (V1; V2–V5 held out on real recordings) | checked with random-bit messages only; known-message fit with the real protocol messages (M1, decision P4.1) |
| **A5** insertion + labels | step order (flaws before loudness), `overlaps_band`, every label from the log | M3 | `A5_insertion.md` | **V1 PASS**, V4 as required; frequency-first rule: unknown 36.5% → 0% on the extra pair | official run on the 12 recordings |
| **A6** 12-bit rounding | rounds our messages on recording A's own codes; re-snaps B onto A's codes | M2 | `A6_rounding.md` | rounding **V1 PASS**; re-snap **FAIL, 2 of 6 pairs** (B's floor up to ~0.5 dB off A's) | new-recordings test done 22 Dec: **FAIL, 3 of 6 pairs** (`A6_rounding.md` section 9); reviewed by M3; no independent rerun recorded; "12-bit steps" and "empty codes" shortcut check. Rounding stays ON (decision P2) |

## 2. Whole-dataset checks (not run yet)

| Check | What it proves | Pass rule (to be written before the run) |
|---|---|---|
| Background around our messages vs gap windows far from any message | no clue near our messages | a classifier at chance (label-permutation test) |
| Examples with invisible messages vs examples cut straight from the real recordings | the built background looks like the real one | a classifier at chance |
| Invisible-message shortcut check | no hidden clue gives the label away | about 50% |
| Values on the 12-bit steps / on empty codes | rounding leaves no clue | at chance with rounding on, better than chance with it off |

## 3. Team decisions (19 Dec, `Phase_A_Decisions`)

- **P1:** SNR = over the receiver noise (other radios = interference, reported as SINR). The SNR is over the full
  60 MHz; Member 1 computes the in-band SNR per recording.
- **P2:** merge the re-snap; 12-bit rounding stays **on**; new-recordings test with rules first.
- **P3:** A1 rerun with the committed script + noise-shape test.
- **P4.1:** A4 known-message fit with real protocol messages (Member 1).
- **P4.2:** `overlaps_band` frequency first (done).

## 4. Known limits (for the paper)

- B's receiver fingerprint (its DC, I/Q balance and filter shape) stays inside B's bursts.
- Where both drones transmit at once, two receiver noises add (about +3 dB there; our messages are never there).
- A6 re-snap misses on pairs 2–5 (see `A6_rounding.md` section 8.5).
- A6 re-snap on new recordings: B's noise is up to 0.54 dB too high on 2 of 6 pairs (`A6_rounding.md` section 9.8).
- Our protocol messages all start the same way (fixed preamble and whitening seed), which makes their spectrum
  lopsided; real radios vary the scrambler start.
- Only 12 recordings (6 drones × 2 runs), one flight mode; the receiver's gain and exact model are not published.
- The dataset is **simulated**: realistic for this receiver and these value ranges.

## 5. Carried into the start of Phase B

1. Official A2 and A5 runs on the 12 recordings (M3).
2. Whole-dataset checks (M1, with M4).
3. A1 noise-shape test and rerun with the committed script (M4).
4. A6 new-recordings test (M2), using the unused files in `FY.zip`.
5. A4 known-message fit (M1); in-band SNR per recording (M1).

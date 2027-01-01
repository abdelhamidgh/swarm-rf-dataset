# The drone's own bursts, one by one (Member 1, for Member 2's B3 fading check)

Owner: Member 1 (Mohammad Maali) · Asked by: Member 2 (B3) · Code: `realism.measure.own_burst_levels`,
`scripts/measure_own_bursts.py` (commit d77f507) · Output: `configs/realism/own_bursts/` · Reported, not judged.

## What it gives

Per CLEAN recording, the drone's own bursts (runs of its activity mask) in time order, with each
burst's power over the receiver noise floor: `level_db` = (power - floor) / floor in dB, the meaning
of `msg_snr_db`. The floor is A0's `floor_power` from the recording's measurement file (all 12 found).
Columns: `start_s`, `end_s`, `duration_us`, `core_us`, `level_db`, `gap_before_ms`, `trimmed`, `at_edge`.
Use only bursts with `trimmed` True and `at_edge` False (the summary's jumps already do; a burst left
out breaks the chain, so no jump is taken across it).

## Method and known truth

The activity mask (`conditioning.activity_mask`, a 0.2 ms box) reaches up to 0.1 ms past a burst's
real edges, so the power is taken over the burst's core with 0.1 ms left out at each end.

- Planted noise-like bursts at 8-30 dB, 0.3-5 ms long, masked by the pipeline's own activity mask,
  30 seeds (210 bursts): every level within 0.074 dB (95% within 0.045 dB), every burst found.
- Negative control: without the trim, short strong bursts read up to 1.8 dB low.
- `tests/test_own_bursts.py`, 7 tests; full suite 958 passed, 1 skipped.

Side finding: A0's `burst_db_above_floor_p10/50/90` use whole runs and read low the same way (its
medians are 2-5 dB below these). No gate uses them; A0 is unchanged.

## Results (12 CLEAN recordings)

| Recording | Bursts | Used | Median level (dB) | Median jump (dB) | 90th pct jump (dB) | Bursts > 6 dB below median | Main group: median / 90th pct jump (dB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AIR_0010_00 | 399 | 393 | 37.0 | 5.24 | 20.8 | 31% | 0.17 / 5.24 (clipped, see below) |
| AIR_0010_01 | 416 | 407 | 40.9 | 3.39 | 27.7 | 32% | 0.64 / 2.01 |
| DIS_0010_00 | 506 | 453 | 15.4 | 1.65 | 8.8 | 12% | 1.65 / 8.76 |
| DIS_0010_01 | 477 | 467 | 27.2 | 3.19 | 14.5 | 16% | 2.00 / 5.40 |
| INS_0010_02 | 321 | 316 | 36.7 | 0.97 | 17.1 | 34% | 0.40 / 1.63 |
| INS_0010_03 | 254 | 246 | 35.3 | 0.72 | 13.3 | 21% | 0.52 / 1.54 |
| MA1_0010_00 | 448 | 440 | 37.0 | 1.40 | 23.3 | 21% | 0.75 / 1.78 |
| MA1_0010_01 | 443 | 430 | 36.8 | 1.08 | 19.7 | 18% | 0.66 / 1.84 |
| MAV_0010_00 | 418 | 406 | 27.6 | 0.98 | 14.0 | 14% | 0.65 / 1.54 |
| MAV_0010_01 | 441 | 432 | 26.1 | 1.63 | 14.3 | 17% | 0.93 / 2.45 |
| MIN_0010_00 | 827 | 810 | 32.7 | 0.21 | 3.0 | 5% | 0.18 / 1.97 |
| MIN_0010_01 | 948 | 943 | 32.5 | 0.11 | 2.9 | 5% | 0.10 / 1.40 |

The first five columns are the script's `summary.csv`. The last two come from a look at the
tables after the run (disclosed; nothing in the code was changed after seeing them): "main group"
keeps only bursts within 6 dB of the recording's median level, with the same chain rule.

## What to watch for (B3)

1. **Two groups of bursts.** In most recordings 12-34% of the bursts sit more than 6 dB below the
   rest (MIN: 5%). They are probably a second transmitter inside the mask, most likely the remote
   controller's own uplink (a hypothesis from the levels, not proven). The large jumps (90th
   percentile 14-28 dB) are mostly switches between the two groups, not fading. Within the main
   group the jumps are small: median 0.1-2.0 dB, 90th percentile 1.4-5.4 dB.
   Suggestion: compare our messages with the main group, and show the all-bursts numbers as the
   upper bound.
2. **AIR_0010_00 is clipped.** Its measurement file gives `clipped_share` 0.42; 41% of its bursts
   sit within 0.15 dB of the same 37.1 dB. Its strong bursts are capped, so its jumps are too small.
   Leave it out of the jump comparison.
3. **Not only fading.** The jumps also hold the drone's own power changes and the receiver; the
   recordings are short (2 s) and from one flight mode.

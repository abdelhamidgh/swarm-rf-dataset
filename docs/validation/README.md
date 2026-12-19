# Validation protocol (Phase A)

Every step passes **all five checks** before it is used. The pass rules are written in the step's gate
report **before** the check is run, so the result cannot be tuned afterwards.

| # | Check | What it proves | How |
|---|---|---|---|
| V1 | Known-truth test | the code does exactly what it should | apply the step with a known value on a synthetic signal, measure it back; error below a stated tolerance |
| V2 | Held-out real comparison | the result looks like real data, not only like the data it was built from | values measured on some recordings, checked on a recording **not used** to measure them (leave one recording out, repeated for every recording) |
| V3 | Real-vs-real margin | defines "close enough" from the data itself | the same metric between two real recordings of the same drone and flight mode gives the natural spread; ours must stay inside it (95% interval) |
| V4 | Negative control | the check can catch a bad result | the same check with the step off (or plain AWGN) must FAIL |
| V5 | Ablation | the step is needed | removing the step makes the match with real data measurably worse |

## Statistics rules
- One recording = one independent unit (pieces of the same recording are not independent).
- 95% intervals by **block bootstrap** (resample blocks of time, not single samples).
- Report **effect sizes**, not only p-values.
- "Matches real data" = **equivalence**: the difference lies inside the V3 margin.
- Report results **per recording**, not only the average.
- Reproducible: seed, commit and config saved with every result.

## Files
- `PHASE_A_STATUS.md`: what every step's validation has shown so far, and what is still open.
- `TEMPLATE.md`: copy it to `<step>.md` (e.g. `A2_loudness.md`) for each step.
- Toolkit: `src/swarmrf/realism/gates.py` (Member 1). It is itself calibrated: real-vs-real must PASS,
  AWGN must FAIL, a known-shifted copy must FAIL.

## Steps
| Step | File | Owner |
|---|---|---|
| A0 measurements (floor, band, receiver flaws) | `A0_measurements.md` | Member 1 |
| A1 background | `A1_background.md` | Member 4 |
| A2 loudness | `A2_loudness.md` | Member 3 |
| A3 frequency shift | `A3_freq_shift.md` | Member 2 |
| A4 receiver flaws | `A4_receiver_flaws.md` | Member 2 (+ Member 1 for V2-V5) |
| A5 insertion + labels | `A5_insertion.md` | Member 3 |
| A6 12-bit rounding | `A6_rounding.md` | Member 2 |
| Whole base | `whole_base.md` | Member 1 (+ Member 4) |

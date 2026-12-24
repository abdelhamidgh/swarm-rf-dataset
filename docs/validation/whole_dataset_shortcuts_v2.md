# Gate report: Whole-dataset shortcut checks v2: messages placed by time (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-24 · Commit: c56388e

Report written: 2026-12-24 · Commit: 3726186 · Config: whole_dataset_check_v2.yaml (dataset seed 7) · Seed: 20261222

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| W1 label leak (invisible messages), quiet-matched | as v1: per example, W1's features of the stream before our messages; classifier -> interdrone_present; AUC within 5 quiet-time groups; messages placed by time (traffic_mode simulated) | PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max(0.05, 2 x the 97.5th percentile of /AUC - 0.5/ over 100 label-shuffled runs)); the plain AUC is reported |
| G background beyond the gap structure | AUC(gap structure + W1's features) - AUC(gap structure alone), plain, out-of-fold; gap structure = quiet share, gaps touching the example, their total and longest length inside it, activity bursts in it; 95% interval from a paired bootstrap over pairs | PASS when the whole 95% interval lies inside 0 +- delta_G (delta_G = max(0.02, 2 x the 97.5th percentile of /G/ over 50 label-shuffled runs)) |
| W2a untouched samples (exact) | as v1: per pair, samples outside B's activity region and outside our messages where the final stream differs from recording A (bit for bit) | 0 in every pair |
| W2b background around messages | as v1, except the far windows: 0.1 ms windows in the gap list's quiet stretches at least 1.0 ms from any message, matched on the distance to the nearest drone activity (within x1.25) | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| W3 12-bit grid (rounding on) | as v1: per example, share off A's 12-bit codes and share on A's empty codes, final stream | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| V1 planted leak caught (W1 and G) | a 0.5 dB level lift on the examples holding a message; W1 quiet-matched and G | caught by both: W1's interval low end above 0.5 + W1's delta, and G's low end above delta_G |
| V4a visible messages found | W1's features of the final stream (with the messages), plain AUC | found: the 95% interval's low end above 0.5 + W1's delta |
| V4b rounding off found | W3's features of the stream with the messages BEFORE the 12-bit rounding | found: the 95% interval's low end above 0.5 + W3's delta |
| Reported, not judged | W1 plain; V4c (our messages rounded onto A's grid WITHOUT the code table, W3's features); the final stream's samples on empty codes by region (messages, B's region, A's own); W1, G, W2b and W3 with folds and bootstrap grouped by recording A; the gap structure alone (plain AUC) | reported (Member 2's review on #49); no pass rule |

Rules fingerprint: sha256:ea6d2e10b5dbaf28ca78f576668594c49b336ec8201c73bb668013f7f76a74d7

## 2. Data

The pipeline's own build (assembly.run_batch, no files written) of 28 pairs, config whole_dataset_check_v2.yaml (v1's settings with traffic_mode simulated): 11200 examples of 5 ms, 724 holding a message. Share with a message per quiet-time group (quietest last): 0.05, 0.07, 0.07, 0.07, 0.06.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| W1 quiet-matched | 28 pairs | 0.4838 | 0.4667 to 0.499 | 0.5 +- 0.059 | PASS | 11200 examples, 724 with a message; AUC within quiet-time groups |
| G beyond the gap structure | 28 pairs | -0.007994 | -0.03354 to 0.01581 | 0 +- 0.081 | PASS | gap structure alone 0.516; shuffled /G/ 97.5th pct 0.0407 |
| W2a untouched | DJI_Air_2S#1__Parrot_Disco#1 | 0 |  | 0 | PASS | 100678520 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 107731992 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105586646 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107415979 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96566966 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93917121 samples checked |
| W2a untouched | DJI_Air_2S#2__Parrot_Disco#1 | 0 |  | 0 | PASS | 100664900 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 107716372 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105573026 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107402359 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96596206 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93972161 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 107692252 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105573026 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107319759 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96635626 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93942921 samples checked |
| W2a untouched | Parrot_Disco#2__DJI_Mavic_Pro#2 | 0 |  | 0 | PASS | 106552406 samples checked |
| W2a untouched | DJI_Inspire_2#1__DJI_Mavic_2#2 | 0 |  | 0 | PASS | 106307117 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105573536 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107387250 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96610336 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93960492 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107416489 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96610336 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93945431 samples checked |
| W2a untouched | DJI_Mavic_2#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96623956 samples checked |
| W2a untouched | DJI_Mavic_2#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93963147 samples checked |
| W2b around messages | 28 pairs | 0.5547 | 0.5327 to 0.5774 | 0.5 +- 0.058 | FAIL | 3004 windows (1502 near, 1502 far, matched) |
| W3 12-bit grid | 28 pairs | 0.4925 | 0.4877 to 0.4976 | 0.5 +- 0.067 | PASS | mean share off grid / on empty codes: 0.00e+00, 3.90e-08 |
| V1 planted leak caught by W1 | 28 pairs | 0.9899 | 0.9749 to 0.9976 | 0.5 +- 0.059 | PASS | 0.5 dB lift on the examples with a message, quiet-matched |
| V1 planted leak caught by G | 28 pairs | 0.4741 | 0.4521 to 0.4935 | 0 +- 0.081 | PASS | the same lift, G |
| V4a visible messages found | 28 pairs | 0.8924 | 0.8566 to 0.927 | 0.5 +- 0.059 | PASS | W1's features of the final stream |
| V4b rounding off found | 28 pairs | 1 | 1 to 1 | 0.5 +- 0.067 | PASS | mean share off grid / on empty codes before rounding: 2.98e-03, 8.75e-08 |
| W1 plain | 28 pairs | 0.4893 | 0.4704 to 0.5049 |  | reported | all examples together |
| V4c rounded without the code table | 28 pairs | 0.8546 | 0.7555 to 0.9528 |  | reported | W3's features; mean share off grid / on empty codes: 0.00e+00, 1.19e-04 |
| Gap structure alone | 28 pairs | 0.5156 | 0.4932 to 0.5365 |  | reported | plain AUC |
| Empty codes: our messages | 28 pairs | 0 |  |  | reported | final-stream samples on A's empty codes, of 10010080 in the examples |
| Empty codes: B's region | 28 pairs | 0 |  |  | reported | final-stream samples on A's empty codes, of 510066886 in the examples |
| Empty codes: A's own samples | 28 pairs | 131 |  |  | reported | final-stream samples on A's empty codes, of 2839923034 in the examples |
| By recording A: W1 | 28 pairs | 0.5006 | 0.4757 to 0.5339 |  | reported | folds and bootstrap grouped by recording A (8 groups) |
| By recording A: G | 28 pairs | -0.004926 | -0.02644 to 0.02107 |  | reported | folds and bootstrap grouped by recording A (8 groups) |
| By recording A: W2b | 28 pairs | 0.4988 | 0.4833 to 0.5147 |  | reported | folds and bootstrap grouped by recording A (8 groups) |
| By recording A: W3 | 28 pairs | 0.4961 | 0.4948 to 0.5015 |  | reported | folds and bootstrap grouped by recording A (8 groups) |

Effect sizes:

W1 0.484 quiet-matched, 0.489 plain; G -0.008; gap structure alone 0.516; W2b 0.555; W3 0.493; planted 0.5 dB 0.990 (G +0.474); visible 0.892; rounding off 1.000; rounding without the code table 0.855.

## 4. Verdict

**FAIL** (1 of 46 rows not as required)

What changes before the next run: find which feature carries it (as whole_dataset_w1_diagnosis.md) before changing anything

## 5. Measured vs assumed

- Measured from the data: the dataset as the pipeline builds it with messages placed by time (the 12 recordings, all pairs)
- Assumed (with source or range): a gradient-boosted classifier on these features stands for 'a model'; a stronger model (e.g. a network on the raw IQ) could find what these features miss

## Notes

v2 of whole_dataset_shortcuts (v1 FAIL on W1 by placement, see whole_dataset_w1_diagnosis.md; decided on #49). Not here: B's noise shape vs A's (Member 4's A1 noise-shape test), B's receiver fingerprint inside its bursts (a stated limit). Pairs share recordings: see the rows grouped by recording A.

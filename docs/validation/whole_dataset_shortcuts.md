# Gate report: Whole-dataset shortcut checks (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-21 · Commit: f9efc0d

Report written: 2026-12-21 · Commit: ef1aab7 · Config: whole_dataset_check.yaml (dataset seed 7) · Seed: 20261220

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| W1 label leak (invisible messages), quiet-matched | per example, features of the stream before our messages (power level and its spread over 10 us blocks, also relative to A's measured floor; busy share; kurtosis; 16-band spectrum shape; DC; mirror ratio); classifier -> interdrone_present; AUC over example pairs in the same quiet-time group (5 quantile groups of the example's quiet share) | PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max(0.05, 2 x the 97.5th percentile of /AUC - 0.5/ over 100 label-shuffled runs)); the plain AUC is reported (team decision) |
| W2a untouched samples (exact) | per pair: samples outside B's activity region and outside our messages where the final stream differs from recording A (bit for bit) | 0 in every pair |
| W2b background around messages | 0.1 ms windows just before and after each message (quiet, no other message) vs windows in gaps without a message, matched on the distance to the nearest drone activity (within x1.25); the W1 features of the final stream; classifier -> near / far | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| W3 12-bit grid (rounding on) | per example, share of samples off A's 12-bit codes and share on A's empty codes, final stream; classifier -> interdrone_present | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| V1 planted leak caught | W1 with a 0.5 dB level lift on the examples holding a message | caught: the 95% interval's low end above 0.5 + W1's delta (else W1 cannot see a leak this size: FAIL) |
| V4a visible messages found | W1's features of the final stream (with the messages), plain AUC | found: the 95% interval's low end above 0.5 + W1's delta |
| V4b rounding off found | W3's features of the stream with the messages BEFORE the 12-bit rounding | found: the 95% interval's low end above 0.5 + W3's delta |

Rules fingerprint: sha256:142206d54a18d88c3365a10c7e26301e558ec89418f288c0ff2c3447ab8320e7

## 2. Data

The pipeline's own build (assembly.run_batch, no files written) of 28 pairs from the catalog, config whole_dataset_check.yaml: 11200 examples of 5 ms, 5684 holding a message. Share of examples with a message per quiet-time group (quietest last): 0.55, 0.58, 0.57, 0.50, 0.34.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| W1 quiet-matched | 28 pairs | 0.5508 | 0.5418 to 0.5614 | 0.5 +- 0.050 | FAIL | 11200 examples, 5684 with a message; AUC within quiet-time groups |
| W1 plain (reported) | 28 pairs | 0.585 | 0.5719 to 0.5976 | 0.5 +- 0.050 | reported | all examples together (team decision on the quiet effect) |
| W2a untouched | DJI_Air_2S#1__Parrot_Disco#1 | 0 |  | 0 | PASS | 98079680 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 105556172 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 102431106 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 104240899 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 92923426 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90588781 samples checked |
| W2a untouched | DJI_Air_2S#2__Parrot_Disco#1 | 0 |  | 0 | PASS | 98030380 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 104962492 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 103023646 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 104624319 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 93325626 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90180621 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Inspire_2#2 | 0 |  | 0 | PASS | 105194452 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 102542466 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 104374059 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 93166406 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90817641 samples checked |
| W2a untouched | Parrot_Disco#2__DJI_Mavic_Pro#2 | 0 |  | 0 | PASS | 103675846 samples checked |
| W2a untouched | DJI_Inspire_2#1__DJI_Mavic_2#2 | 0 |  | 0 | PASS | 103582157 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 103201716 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 104934410 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 93389996 samples checked |
| W2a untouched | DJI_Inspire_2#2__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90633052 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 104445409 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 93299916 samples checked |
| W2a untouched | DJI_Mavic_Pro#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90431011 samples checked |
| W2a untouched | DJI_Mavic_2#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 93322636 samples checked |
| W2a untouched | DJI_Mavic_2#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 90564147 samples checked |
| W2b around messages | 28 pairs | 0.5104 | 0.5039 to 0.5174 | 0.5 +- 0.050 | PASS | 27808 windows (13904 near, 13904 far, matched) |
| W3 12-bit grid | 28 pairs | 0.4828 | 0.4613 to 0.504 | 0.5 +- 0.050 | PASS | mean share off grid / on empty codes: 0.00e+00, 3.75e-08 |
| V1 planted leak caught | 28 pairs | 0.991 | 0.9799 to 0.9973 | 0.5 +- 0.050 | PASS | 0.5 dB lift on the examples with a message, W1's features, quiet-matched |
| V4a visible messages found | 28 pairs | 0.9423 | 0.9214 to 0.9599 | 0.5 +- 0.050 | PASS | W1's features of the final stream |
| V4b rounding off found | 28 pairs | 1 | 1 to 1 | 0.5 +- 0.050 | PASS | mean share off grid / on empty codes before rounding: 2.81e-02, 4.81e-07 |

Effect sizes:

W1 AUC 0.551 quiet-matched, 0.585 plain; W2b 0.510; W3 0.483; planted 0.5 dB 0.991; visible 0.942; rounding off 1.000.

## 4. Verdict

**FAIL** (1 of 35 rows not as required)

What changes before the next run: find the side effect (the feature that carries it) before changing anything

## 5. Measured vs assumed

- Measured from the data: the dataset as the pipeline builds it (the 12 recordings, all pairs)
- Assumed (with source or range): a gradient-boosted classifier on these features stands for 'a model'; a stronger model (e.g. a network on the raw IQ) could find what these features miss

## Notes

Not here: B's noise shape vs A's (Member 4's A1 noise-shape test) and B's receiver fingerprint inside its bursts (a stated limit). Folds and the bootstrap use the pair as the unit; pairs share recordings, so the interval is somewhat narrow. W1's quiet effect: see the plain AUC and the share with a message per quiet-time group.

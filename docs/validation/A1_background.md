# Gate report: A1 background

Owner: Ahmad Milhem (Member 4)
Pass rules written: 2026-12-15, before running checks.
Phase A background validation: PASS (integration pending).
Phase B official A1 rerun: PASS.
Noise-shape scientific conclusion: INCONCLUSIVE.
Phase B independent validation: PENDING.
See Sections 10-12 for current results and limitations.

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1a | Gap noise floor relative to A | Absolute difference <= 0.5 dB |
| V1b | Scaled B noise floor relative to A | Absolute difference <= 0.5 dB |
| V1c | Sample selection by activity masks | All four mask states match expected output |
| V1d | Double-noise regions | Addition occurs only where both masks are active |
| V1e | Backward compatibility | zero and both_real retain existing behavior |
| V4a | Disabled level matching | Known floor mismatch exceeds 0.5 dB and is detected |
| V4b | Both-real negative control | Floor rise is detected and agrees with expected summed power within 0.5 dB |

## 2. Method

Noise power is measured as mean(abs(iq)**2) on valid
receiver-noise samples, excluding active signals and bands.

B amplitude scale = sqrt(floor_x / floor_y).

Expected sample selection:
- Neither active: A.
- Only A active: A.
- Only B active: scaled B.
- Both active: A + scaled B.

The overlap sample count must be reported.

Synthetic checks use fixed seed 2026.
Negative controls use independent noise and known floor differences.
Real-data checks use Member 1's measured noise floors.
Dummy measurements are not accepted as real-data evidence.

## 3. Recordings and configuration

Pending.

## 4. Results

Pending. No validation results claimed.

## 5. Held-out checks and limitations

V2, V3 and V5: pending coordination with Member 1.
Real-data results will be reported per recording.

## 6. Preliminary validation results

Validation date: 2026-12-15
Base commit: b7ea448
Synthetic seed: 2026

### Automated tests

- A1 unit tests: 19 passed.
- Full regression suite: 465 passed.
- M1 floor reproduction: 12/12 recordings matched
  to the displayed precision of 0.001 dB.

### Real recording pair

- A: AIR_0010_00
- B: DIS_0010_00
- Sample rate: 60 MHz.
- Output samples: 120,000,000.
- Output dtype: complex64.
- Floor A: 0.004846100746073652.
- Floor B: 0.14347041132721355.
- Amplitude scale: 0.18378710952273475.
- Overlap samples: 2,302,561.
- Joint gap samples: 91,008,478.

| Check | Result | Status |
|---|---:|---|
| Sample selection | Expected samples matched | PASS |
| Scaled B floor difference | -0.0000000245 dB | PASS |
| Output gap floor difference | +0.005222 dB | PASS |
| Unscaled B mismatch | +14.713699 dB | PASS |
| Both-real noise rise | +14.898621 dB | PASS |
| Both-real summed floor error | +0.040650 dB | PASS |

Real-data floor measurements use Member 1's estimator
from commit 27d113f, rather than raw sample power alone.

### Synthetic burst-edge validation

Known transmitted signal removed before measuring
residual noise. Noise powers taken from the real pair.

| Configuration | Start jump (dB) | End jump (dB) | Status |
|---|---:|---:|---|
| Correct scaling | 0.002286 | 0.001433 | PASS |
| Disabled scaling | 14.715985 | -14.712266 | PASS |

### Limitations and pending results

- Burst-edge noise validation is synthetic, not a direct
  measurement of receiver noise during real transmissions.
- Real pair validation currently covers one completed pair.
- Six-pair validation covering all 12 recordings is pending
  final results.
- Final gate status remains PENDING.
- V2, V3 and V5 require coordination with Member 1.
- Full build integration has not yet been validated.


## 7. Final independent A1 validation

All six preselected recording pairs completed.
All 12 recordings were included once.

| Recording A | Recording B | Gap error (dB) | Overlap samples | Result |
|---|---|---:|---:|---|
| AIR_0010_00 | DIS_0010_00 | 0.005222 | 2302561 | PASS |
| DIS_0010_01 | INS_0010_02 | 0.001927 | 2692567 | PASS |
| INS_0010_03 | MA1_0010_00 | 0.015907 | 1488374 | PASS |
| MA1_0010_01 | MAV_0010_00 | 0.002938 | 1394797 | PASS |
| MAV_0010_01 | MIN_0010_00 | 0.003684 | 2502396 | PASS |
| MIN_0010_01 | AIR_0010_01 | -0.012096 | 2670622 | PASS |

### Negative controls

| Pair | V4a mismatch (dB) | V4a result | V4b rise (dB) | V4b error (dB) | V4b result |
|---|---:|---|---:|---:|---|
| 1 | 14.713699 | PASS | 14.898621 | 0.040650 | PASS |
| 2 | -8.724088 | PASS | 0.600691 | 0.053985 | PASS |
| 3 | -0.306702 | NOT_INFORMATIVE | 2.905735 | 0.046079 | PASS |
| 4 | 9.402796 | PASS | 10.089048 | 0.214510 | PASS |
| 5 | -8.474872 | PASS | 0.597629 | 0.020688 | PASS |
| 6 | -5.640615 | PASS | 1.071053 | 0.023250 | PASS |

### Summary

- Real recording pairs: 6/6 PASS.
- Sample selection: 6/6 PASS.
- Gap floor matching: 6/6 PASS.
- Scaled B floor matching: 6/6 PASS.
- Maximum absolute gap error: 0.015907 dB.
- Maximum absolute both-real floor error: 0.214510 dB.
- V4a: 5 PASS, 1 NOT_INFORMATIVE.
- V4b: 6/6 PASS.
- Total overlap samples: 13,051,317.
- A1 unit tests: 19 passed.
- Previous full regression suite: 465 passed.

### Verdict

Independent A1 validation: PASS.

Pair 3 is not informative for V4a because the original
floor difference is below the 0.5 dB threshold.

The burst-edge negative control used synthetic signals
with noise powers taken from real recordings.

Six selected pairs were tested, not every possible pairing.
No population-level confidence interval is claimed.

Full build integration and coordinated V2/V3/V5 checks
remain pending.

This section supersedes the preliminary pending results.



## 8. Reproducibility

Validation script: scripts/validate_background.py

Measurement implementation: Member 1, commit 27d113f.
Validation base commit: b7ea448.

Required data-root structure:

- conditioned_a1/: 12 conditioned recordings.
- measurements/: corresponding measurement JSON files.
- measure_m1.py: measurement implementation from commit 27d113f.

Run from the repository root:

    python scripts/validate_background.py --data-root PATH_TO_DATA --out PATH_TO_REPORT.csv

Recorded evidence:
docs/validation/A1_background_evidence.csv

The portable script passed syntax and CLI checks.
The full real-data results were obtained using the
original local script before parameterizing its paths.

## 9. A1 follow-up validation: pre-registered rules

Rules date: 2026-12-22.
Owner: Ahmad Milhem (Member 4).
Status at pre-registration: PENDING.
Follow-up results and current conclusions are in Section 10.

### Rerun

- Execute the committed validation script on the original six pairs.
- Retain all original V1 and V4 acceptance rules.
- Use the tracked swarmrf.realism.measure implementation.
- Save new evidence separately from the historical evidence.
- Report all failures and non-informative controls.

### Noise-shape validation

- Use the 12 original conditioned CLEAN recordings.
- Use verified receiver-noise windows, excluding active signals.
- Compute two-sided, centered, mean-normalized Welch PSD.
- Use NFFT = 256 with identical settings for every recording.
- Do not concatenate discontinuous noise stretches.
- Use RMS spectral distance in dB across corresponding bins.
- Use the six same-drone, same-flight-mode recording pairs
  to estimate the natural real-vs-real spectral distance.
- Define the exploratory reference limit as 1.96 times
  the RMS of the six real-vs-real distances.
- Evaluate all six original A1 pairs, comparing A with
  B scaled by sqrt(floor_x / floor_y).
- A pair passes the exploratory shape check only when its
  spectral distance is strictly below the reference limit.
- Use independent AWGN as a negative control, seed 2026.
- Report negative controls individually; a control that
  does not exceed the limit is non-informative.
- Missing, invalid or insufficient noise data cannot pass.
- Report individual distances, reference limit, effect
  sizes, configuration, seed and commit.
- Report uncertainty using time-block bootstrap without
  treating windows as independent recordings.

### Limitations

The reference limit is exploratory, not a validated
population-level 95 percent tolerance interval.
Only six independent reference pairs are available.
Amplitude scaling does not change normalized spectral shape.
A shape match alone does not establish V2 or V5.
Full V1-V5 acceptance and independent review remain separate.

### Implementation details fixed before the noise-shape run

- Use the tracked measure.find_band and measure.clean_windows
  functions and exclude windows intersecting the activity mask.
- Use the official FLOOR_WIN_US and FLOOR_MARGIN_US settings.
- Welch PSD: Hann window, 256 bins, 128-sample overlap,
  constant detrending and two-sided output.
- Average spectra before mean normalization.
- Use a normalized PSD numerical floor of 1e-12.
- Preserve temporal order and discontinuous noise boundaries.
- Adapt the toolkit's suggest_block method to spectral time
  series, retaining MIN_BLOCKS = 10.
- Use 1000 bootstrap repetitions and percentile 95% intervals.
- Resample complete spectral vectors, not frequency bins.
- Report bootstrap intervals as descriptive uncertainty.
- Process recordings individually to limit memory consumption.

### Known receiver-filter limitation

Existing check_find_band documentation reports differences
in receiver filter response, including AIR_0010_00 versus
DIS_0010_00 at 20-25 MHz.

Retain the full spectral comparison and all original pairs.
Do not exclude frequency bins or recordings to obtain a pass.
Report receiver-filter differences as a possible explanation,
not as grounds to override a failed check.

### Bootstrap implementation

- Select block lengths using the existing suggest_block method.
- Resample complete spectral blocks without crossing noise gaps.
- Retain all valid windows for the point estimate.
- Report bootstrap coverage and the spectral effect of excluded windows.
- Bootstrap intervals are descriptive; statistical coverage
  has not been established.
- All 16 targeted unit tests passed.
- Acceptance thresholds remain unchanged.

## 10. Phase B follow-up validation results

Date: 2026-12-22.
Owner: Ahmad Milhem (Member 4).
A1 official rerun: PASS.
Noise-shape point-estimate criterion: 6/6 PASS.
Noise-shape scientific conclusion: INCONCLUSIVE.
Independent validation: PENDING.

### 10.1 Official A1 rerun

Execution commit: 0688929.

Evidence: A1_background_rerun_evidence.csv.

All six original recording pairs passed the existing
A1 acceptance checks.

- Gap floor error: maximum absolute error 0.015907 dB.
- Scaled background floor: all six pairs passed.
- Background selection: all six pairs passed.
- V4b: all six pairs passed.
- V4a: five informative controls passed; one control
  was NOT_INFORMATIVE.

The non-informative V4a control was INS_0010_03 /
MA1_0010_00. Its unscaled floor mismatch was
-0.306702 dB, below the 0.5 dB detection threshold.

### 10.2 Noise-shape validation

Execution commit: 35dd6b7.

Evidence: A1_noise_shape_evidence.json.

All 12 original CLEAN recordings were processed.
All 16 targeted unit tests passed.

The exploratory real-vs-real reference limit was
7.253757 dB.

| Recording A | Recording B | Distance (dB) | Bootstrap interval (dB) | Result |
|---|---|---:|---:|---|
| AIR_0010_00 | DIS_0010_00 | 2.4914 | 1.8027 to 2.2235 | PASS |
| DIS_0010_01 | INS_0010_02 | 5.5350 | 5.4772 to 5.6087 | PASS |
| INS_0010_03 | MA1_0010_00 | 2.6983 | 2.3631 to 3.4485 | PASS |
| MA1_0010_01 | MAV_0010_00 | 1.6484 | 1.4732 to 2.0244 | PASS |
| MAV_0010_01 | MIN_0010_00 | 0.5581 | 0.4759 to 0.7075 | PASS |
| MIN_0010_01 | AIR_0010_01 | 4.6683 | 4.6236 to 4.6954 | PASS |

All six point estimates were below the pre-registered
reference limit.

### 10.3 Negative controls

| Recording pair | AWGN distance (dB) | Result |
|---|---:|---|
| AIR / DIS | 10.6976 | DETECTED |
| DIS / INS | 6.0892 | NOT_INFORMATIVE |
| INS / MA1 | 3.2928 | NOT_INFORMATIVE |
| MA1 / MAV | 2.5699 | NOT_INFORMATIVE |
| MAV / MIN | 1.6554 | NOT_INFORMATIVE |
| MIN / AIR | 1.6075 | NOT_INFORMATIVE |

Only one of six AWGN controls exceeded the reference
limit. This limits the discriminatory evidence of
the spectral check. No acceptance threshold was
changed after observing the results.

The MIN_0010_01 / AIR_0010_01 comparison raises a
specific potential shortcut concern: the real background
distance is 4.6683 dB, whereas the AWGN distance is
approximately 1.6075 dB. White noise is therefore closer
to recording A under this spectral metric than the real
background B. A classifier might exploit this spectral
difference to distinguish background regions. This is
a potential shortcut, not a demonstrated classifier leak.

With only one of six AWGN controls detected, the
noise-shape test does not establish sufficient
discriminatory validity. Its scientific conclusion is
INCONCLUSIVE despite all six real-pair point estimates
meeting the pre-registered numerical criterion.

### 10.4 Bootstrap diagnostics and limitations

- Bootstrap repetitions: 1000.
- Random seed: 2026.
- Available complete blocks: 277 to 1241 per recording.
- Bootstrap window coverage: 54.92% to 91.83%.
- Maximum spectral effect of excluded windows:
  0.5051 dB, for AIR_0010_00.

The AIR_0010_00 / DIS_0010_00 point estimate lies
outside its descriptive bootstrap interval.

The point estimate uses all valid windows, whereas
the bootstrap uses complete retained blocks.
The difference in window coverage is a plausible
contributor to this discrepancy, but its full cause
has not been established.

The bootstrap intervals are descriptive and should
not be interpreted as calibrated confidence intervals
for the full-window estimator.

The reference limit is exploratory and uses six
same-drone reference pairs. Reference and evaluation
pairs reuse the same recording corpus, so this is
not an independent held-out evaluation.

### 10.5 Conclusion

The committed A1 rerun reproduced the original
acceptance results for all six recording pairs.

All six noise-shape comparisons met the original
pre-registered point-estimate criterion.

The overall noise-shape conclusion is INCONCLUSIVE
because the negative controls demonstrate limited
discriminatory validity. Bootstrap coverage differences
and the small reference corpus further limit the evidence.

The original numerical results, acceptance rules and
evidence files remain unchanged. The scientific conclusion
was revised following independent review in PR #60.

These results do not establish full V1-V5 acceptance.
Independent validation and outstanding validation
requirements remain separate.

## 11. Reproduction instructions

### 11.1 Source data

Dataset: DroneDetect V2.
DOI: https://doi.org/10.21227/5jjj-1m32

Use the original 12 CLEAN flying recordings.
Required paths relative to the data root:

    FY/AIR_FY/AIR_0010_00.dat
    FY/AIR_FY/AIR_0010_01.dat
    FY/DIS_FY/DIS_0010_00.dat
    FY/DIS_FY/DIS_0010_01.dat
    FY/INS_FY/INS_0010_02.dat
    FY/INS_FY/INS_0010_03.dat
    FY/MP1_FY/MA1_0010_00.dat
    FY/MP1_FY/MA1_0010_01.dat
    FY/MP2_FY/MAV_0010_00.dat
    FY/MP2_FY/MAV_0010_01.dat
    FY/MIN_FY/MIN_0010_00.dat
    FY/MIN_FY/MIN_0010_01.dat

The MP1_FY and MP2_FY folder names are intentional.

### 11.2 Environment and preparation

Use a clean checkout with project dependencies installed.

Original execution environment:
- Python 3.13.17
- NumPy 2.5.5
- SciPy 1.18.1

Run from the repository root in PowerShell:

    $env:PYTHONPATH = "$($PWD.Path);$($PWD.Path)/src"
    $dataRoot = "C:/path/to/PhaseA_Data"
    python scripts/prepare_a1.py --data-root "$dataRoot"

The preparation script preserves the original
conditioning procedure and Config defaults:

- Sampling frequency: 60000000 Hz.
- Center frequency: 2437500000 Hz.
- Activity window: 0.2 ms.
- Activity threshold multiplier: 5.0.
- Zero-mean, unit-variance IQ normalization.

Expected outputs:
- conditioned_a1/: 12 conditioned NPZ files.
- conditioned_a1/corpus_catalog.csv.
- measurements/: 12 measurement JSON files.

The measurement JSON files are copied from
configs/realism/measured. All 12 were compared
with the original local inputs and found identical
in parsed JSON content.

No new measurement fitting is required.

The portable preparation script passed syntax
and CLI checks. A fresh full-corpus preparation
run with this wrapper has not yet been performed.

Use a separate data root to avoid overwriting
existing conditioned artifacts.

### 11.3 Execute validation

    python scripts/validate_background.py --data-root "$dataRoot" --out "$dataRoot/A1_rerun_review.csv"
    python scripts/validate_a1_noise_shape.py --data-root "$dataRoot" --out "$dataRoot/A1_noise_shape_review.json"

Compare the reproduced numerical results against:

- docs/validation/A1_background_rerun_evidence.csv
- docs/validation/A1_noise_shape_evidence.json

Original execution commits are available on
origin/member4/a1-noise-shape:

- 0688929: official A1 rerun.
- 35dd6b7: noise-shape execution.

The original noise-shape script's PASS output
refers only to the numerical point-estimate criterion.
The scientific conclusion remains INCONCLUSIVE.

Independent reproduction and sign-off remain pending.

## 12. Bootstrap Diagnostic Revision

Following the review feedback, an additional point
estimate is calculated using the same retained
windows as the bootstrap procedure.

The retained_distance_db metric is introduced for
diagnostic purposes only. The original distance,
reference threshold, acceptance criteria, and
frozen evidence remain unchanged.

All 68 targeted tests passed.

### Targeted real-data diagnostic results

Execution commit: 8af1eb1.
Seed: 2026.

The targeted execution processed AIR_0010_00,
AIR_0010_01, and DIS_0010_00 to preserve the
original RNG execution order.

Results for AIR_0010_00 / DIS_0010_00:

- Original distance: 2.491433 dB.
- Retained-window distance: 2.032303 dB.
- Bootstrap interval: [1.802713, 2.223493] dB.
- Original reference limit: 7.253757 dB.

The retained-window estimate falls within the
bootstrap interval. The original distance and
interval were reproduced to the reported precision.

Evidence: A1_bootstrap_targeted_evidence.json.

This was a targeted diagnostic, not a full-corpus
rerun. The original acceptance criteria and
frozen evidence remain unchanged.

The overall noise-shape scientific conclusion
remains INCONCLUSIVE.

Independent validation remains pending.

### 12.2 Full-corpus bootstrap diagnostic results

Execution commit: 8af1eb1eac8e7c968e77bac23d6767e04234dea1.
Seed: 2026.
Evidence: A1_noise_shape_full_review_evidence.json.

The revised script was executed on all 12 CLEAN recordings,
covering six reference pairs and six A1 cross-drone pairs.

Comparison against the original evidence confirmed exact
equality of all original pair-result fields, recording
diagnostics, reference threshold, negative-control results,
and numerical acceptance decisions.

| A1 pair | Original distance (dB) | Retained distance (dB) | Bootstrap CI (dB) |
|---|---:|---:|---:|
| AIR_0010_00 / DIS_0010_00 | 2.4914 | 2.0323 | 1.8027-2.2235 |
| DIS_0010_01 / INS_0010_02 | 5.5350 | 5.5457 | 5.4772-5.6087 |
| INS_0010_03 / MA1_0010_00 | 2.6983 | 2.9015 | 2.3631-3.4485 |
| MA1_0010_01 / MAV_0010_00 | 1.6484 | 1.7441 | 1.4732-2.0244 |
| MAV_0010_01 / MIN_0010_00 | 0.5581 | 0.5720 | 0.4759-0.7075 |
| MIN_0010_01 / AIR_0010_01 | 4.6683 | 4.6544 | 4.6236-4.6954 |

All six A1 retained-window estimates and all six reference
retained-window estimates lie within their respective
bootstrap confidence intervals.

This resolves the reported point-estimate comparability
issue by using the same retained windows for the diagnostic
estimate and bootstrap. Interval containment alone does not
establish statistical validity or calibrated coverage.

The original evidence and pre-registered acceptance rules
remain unchanged. The reference limit remains 7.25375658 dB.

The numerical point-estimate criterion remains 6/6 PASS.
The scientific noise-shape conclusion remains INCONCLUSIVE
because only one of six AWGN negative controls was detected.

Independent reproduction and reviewer sign-off remain pending.

## Independent validation

Validated by Mohammad Ghabboun, 2026-12-22, commit f5fedda, reproduced: yes. Clean checkout on my own machine with the committed scripts and seed (prepare_a1, validate_background, validate_a1_noise_shape): all A1 and noise-shape values identical to the committed evidence; 36 of 36 tests passed; pass rules committed before the run (git dates); main formula (`spectral_distance`, `compare`) read. Noise-shape conclusion stays INCONCLUSIVE (1 of 6 white-noise controls detected), stated as a limit.

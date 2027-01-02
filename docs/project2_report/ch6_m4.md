<!-- Writer: (M4) · Reviewer: (M2) · Draft 1, 1 Jan 2027 -->
<!-- Sources of results: docs/validation/A1_background.md, A1_background_rerun_evidence.csv, A1_noise_shape_full_review_evidence.json; B6_data_preparation.md, B6_raw_provenance.csv, B6_data_integrity_evidence.csv, B6_reference_integrity.csv, B6_reference_replay.csv, B6_background_integration_evidence.csv, B6_review_rules.md, B6_activity_comparison.csv, B6_real_interference.md; V1_runner.md, v1_evidence/v1_runner_results.json, v1_evidence/v1_negative_control.json; Audit_phaseA.md; final_build/README.md, build_summary_part1.json and build_summary_part2.json under final_build/. Independent reviews and merge history: PRs #50, #60, #64 and #65. -->
<!-- For Member 3 (compiler): place the A1 results under 6.2.3 and the B6 data results under 6.3.6 alongside Member 1's measurements. Insert the runner and audit results in 6.4 and reconcile the review status with 6.5. The final dataset summary in 6.6 remains with its assigned writer. Tables 6.16-6.20 are placeholders; renumber at compilation. -->

## 6.2.3 Other Phase A Steps 

### One-Real Background (A1)

The A1 validation used six selected pairs of recordings, covering all 12 core CLEAN recordings once. The pass rules for noise-power matching and the negative controls were set before the tests. Table 6.16 gives the results of the official rerun.

Table 6.16: A1 background validation results.

| Check | Acceptance rule | Result |
|---|---|---|
| V1a: gap noise power | Absolute difference from recording A no more than 0.5 dB | 6/6 PASS; maximum absolute difference 0.015907 dB |
| V1b: scaled noise power of B | Absolute difference from A no more than 0.5 dB | 6/6 PASS |
| V1c: sample selection | All four activity-mask states match the expected samples | 6/6 PASS |
| V4a: level matching disabled | Detect a known noise-floor difference greater than 0.5 dB | 5 PASS, 1 NOT_INFORMATIVE |
| V4b: both-real control | Detect the floor rise and match the expected summed power within 0.5 dB | 6/6 PASS; maximum absolute error 0.214510 dB |

The gap-power errors were well below the acceptance limit for all tested pairs. The V4a control for INS_0010_03 and MA1_0010_00 was not informative because their original noise-power difference was only −0.306702 dB. Disabling the level matching could not reveal a difference greater than the specified limit in that pair. This was reported separately rather than counted as a successful detection. The V4b results confirm that adding both recordings produces the expected increase in background power.

**Noise shape.** A further check compared normalized power spectra, using the root-mean-square difference between the spectra in dB as the distance measure. Six same-drone reference pairs gave an exploratory reference limit of 7.253757 dB. The six cross-drone A1 comparisons and their white-noise controls are shown in Table 6.17.

Table 6.17: A1 spectral distances and white-noise negative controls (values rounded to four decimal places).

| Recording pair (A / B) | Real-pair distance (dB) | AWGN control distance (dB) | Control result |
|---|---:|---:|---|
| AIR_0010_00 / DIS_0010_00 | 2.4914 | 10.6976 | DETECTED |
| DIS_0010_01 / INS_0010_02 | 5.5350 | 6.0892 | NOT_INFORMATIVE |
| INS_0010_03 / MA1_0010_00 | 2.6983 | 3.2928 | NOT_INFORMATIVE |
| MA1_0010_01 / MAV_0010_00 | 1.6484 | 2.5699 | NOT_INFORMATIVE |
| MAV_0010_01 / MIN_0010_00 | 0.5581 | 1.6554 | NOT_INFORMATIVE |
| MIN_0010_01 / AIR_0010_01 | 4.6683 | 1.6075 | NOT_INFORMATIVE |

All six real-pair distances met the numerical criterion. However, only one of the six additive white Gaussian noise (AWGN) controls exceeded the reference limit. The noise-shape result is therefore INCONCLUSIVE. The reference and evaluation pairs also reuse recordings from the same corpus. In particular, for the last pair, white noise was closer to recording A under this metric than the real background of B. This is a possible source of an artificial cue, not evidence that a classifier actually learned it.

An additional bootstrap analysis was performed to examine the difference between the original spectral distance and its estimated interval. For the AIR_0010_00 / DIS_0010_00 pair, the original distance was 2.4914 dB, while the retained-window estimate was 2.0323 dB, within the descriptive bootstrap interval of 1.8027–2.2235 dB. The diagnostic was repeated across the full corpus without changing the original acceptance criteria or validation outcomes.

The A1 results and noise-shape measurements were independently reproduced, with all 36 targeted tests passing. These findings support the use of one-real backgrounds for noise-power matching. They also show why the separate shape check was reported as inconclusive.

## 6.3.6 Wi-Fi and Bluetooth Backgrounds (B6)

### Data Preparation and Verification

The B6 preparation added 36 interference recordings to the catalog of 12 core CLEAN recordings. The frozen manifest was checked against the inspected DroneDetect archive. Table 6.18 gives the results.

Table 6.18: B6 data preparation and functional validation.

| Check | Scope | Result |
|---|---|---|
| Raw-file provenance | Size and SHA-256 comparison with the inspected archive | 48/48 matched; all hashes distinct |
| Historical output integrity | 14 checks per interference recording | 504/504 PASS |
| Frozen-reference integrity | Recording identity, raw hashes and conditioned output checks | 36/36 PASS |
| Deterministic conditioning replay | Exact equality of regenerated I/Q and activity masks | 36/36 PASS |
| Condition selection and pipeline integration | CLEAN, BLUE, WIFI and BOTH; one pair per condition | PASS; 400 examples per condition, 1,600 total |
| Follow-up targeted regression | Tests after reference and replay changes | 103 passed |
| Full regression after B6 changes | Repository software tests, 26 Dec 2026 | 1,133 passed, 1 skipped, 0 failed |

The historical preparation and output-integrity rules were committed together with their results. The original functional build rules were also not frozen before execution. Following the review, the raw-file manifest, negative controls and stronger reference and replay checks were added. The later rules were committed before the corresponding new checks. Previously observed results are not presented as preregistered. The full regression used the recorded implementation changes in a modified working tree, rather than an independent clean-checkout run.

During independent verification, three BLUE recordings initially differed because of archive extraction errors. After re-extraction, the verification results matched for all 36 interference recordings. A separate independent check confirmed matching file sizes and SHA-256 hashes for 21 recordings. An additional review confirmed that all 82 B6 software tests passed on an unmodified software version. A complete reference replay by the designated reviewer was not documented.

The four functional builds used one training pair per condition with both-real backgrounds, fixed message power (`snr_mode: fixed`), no additional noise, no receiver flaws and no ADC rounding. The results establish that condition-specific loading and example generation work in this configuration. A later integrated BLUE test build is reported in Section 6.4.

The activity mask remains a limitation because it is based on total signal power rather than transmitter identity. The B6 activity comparison shows a larger activity share for 35 of the 36 recordings compared with their CLEAN counterparts. The exception, MA1_1010_01, has an activity fraction of 0.093410, compared with 0.109282 for its corresponding CLEAN run. Strong interference may therefore be excluded from candidate message gaps, while the mask can also miss drone activity. Interference measurements outside the mask show that Wi-Fi occupies only a small part of the quiet time in most Wi-Fi recordings (median 0.1–0.2%). This limits how often inserted messages overlap Wi-Fi in the tested placement policy. No A0 noise-floor, receiver-flaw or converter measurements were prepared for these 36 recordings in the B6 data step. The held-out B6 scientific gate remained unfinished, so B6 was not included in the final CLEAN dataset. These limits do not invalidate the successful file verification or functional integration results.

## 6.4 Test Builds of the Complete Pipeline 

### Self-Check Runner Results

The first recorded full Phase A run was performed on 18 December 2026. Table 6.19 summarizes the original results and the subsequent checks. The saved full-run evidence retains its original verdict.

Table 6.19: Self-check runner findings and follow-up tests.

| Check | Result |
|---|---|
| Original Phase A full run | FAIL, exit code 1 |
| A2 component tests in the original run | 16 passed, 24 failed; separate A2 known-truth check passed |
| A5 component tests in the original run | BLOCKED; test files not available |
| ADC grid check in the original run | FAIL; ADC rounding was disabled |
| Incorrect ADC configuration control | 8-bit configuration rejected; runner returned exit code 1 |
| Later loudness and A5 component regression | 61 passed |
| Runner and audit regression | 108 passed |
| Full software regression, 24 Dec | 1,077 passed, 1 skipped |
| 12-bit diagnostic saved-output grid | 400/400 files PASS; no extra files, exit code 0 |

The ADC-disabled case was classified as FAIL in the original run. After that result was seen, the runner was changed so that a build with ADC rounding disabled and otherwise matching settings is reported as BLOCKED. The updated behavior was checked by regression tests. The original full-run result was not changed.

A later separate diagnostic build tested recording-specific 12-bit rounding with one-real backgrounds, no added noise and receiver flaws disabled. All 400 saved I/Q files passed the grid check. This confirms the grid checker on that pair, but does not replace a complete Phase A run under final build settings. The 8-bit negative control used a modified copy of the metadata, not corrupted I/Q samples. Regression tests also cover invalid grids, missing or extra files and failed component outcomes.

The initial Phase B run passed all 60 available component tests, while six test groups were blocked. A subsequent independent run passed 143 tests covering the implemented environment layers and scenario integration, while three B6 test groups remained blocked. Further testing confirmed successful B6 data preparation and background selection. The measurement tests were still unavailable at that stage.

The full Phase A and combined-mode acceptance reruns were not documented in the merged runner evidence. The runner reports component tests and checks saved evidence; it does not rerun the entire set of scientific gate experiments. The outstanding review items are included in Section 6.5.

### Dataset Audit Results

The original audit was tested on a real one-real background build. It initially failed because the recorded gap background power did not match its replay. The updated implementation supported the measured background and reproduced the build. Table 6.20 shows the diagnostic results.

Table 6.20: Dataset audit diagnostic results (Audit_phaseA.md).

| Check | Result |
|---|---|
| Original audit | FAIL: gap background power mismatch |
| Corrected audit | PASS: 400 examples, 238 messages |
| Deliberately corrupted insertion log | Rejected, exit code 1 |
| Stale PASS report after failure | Not present |
| Simulated-traffic diagnostic build | PASS: 400 examples, 28 messages, advanced replay |
| Dataset audit regression tests | 14 tests passed |

Both initial diagnostic builds used the same recording pair with ADC rounding disabled. The later audit implementation covered advanced configurations by replaying the saved build settings. An independent BLUE countryside test build produced 1,200 examples, including 75 with a message, and its advanced replay audit passed.

The CLEAN dataset build performed on 29 December provides further evidence of the audit's integration. All eight distinct output parts passed the advanced audit, as recorded in that build's summaries. This includes the base, countryside, city and open-field settings, with their core and extra test outputs. The first build stopped during the city extra-test audit; city and city extra-test were rebuilt and the remaining builds completed. The repeated city output is not counted twice. These are results of the 29 December build, not the later final build discussed in Section 6.6.

These results demonstrate that the saved examples, labels and insertion logs can be reproduced by the implemented pipeline under the recorded settings. The audit is a deterministic software consistency check, separate from the scientific gate checks and the model evaluation.


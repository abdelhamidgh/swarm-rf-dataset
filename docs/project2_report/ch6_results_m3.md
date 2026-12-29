<!-- Writer: Abdelhamid Ghannam (M3) · Project 2 draft 1, 29 Dec 2026. Sections of the other members are headings only (build_report.py STUBS). -->
<!-- Sources: docs/validation/*_evidence.json, the validation_report.md of each test build, build_summary.json, run_v1_checks.py output. -->

# CHAPTER SIX: EXPERIMENTAL RESULTS AND ANALYSIS

This chapter presents the results: first the measures used, then the validation results of the author's steps of Phase A and Phase B, then the test builds of the complete pipeline. The final dataset and the detection model are reported in Sections 6.6 and 6.7.

## 6.1 Performance Measures

Two kinds of measure are used.

**Measures of the dataset.** Each step is judged by pass rules written before it is run (Section 3.7):

- the error of a value measured back from the output against the value that was set (for example the SNR in dB);
- the share of messages within a tolerance;
- a negative control, which must fail.

A built dataset is judged by:

- the label checks: no recording in two splits, and no missing label for an example with a message;
- the audit replay: the saved IQ, labels and insertion log must come out identical when the build is replayed;
- the built-in check model.

**The built-in check model** is a logistic regression with balanced class weights on five simple features of each example: mean power, power spread, spectral flatness, occupancy and peak-to-average power ratio. It answers one question: can a simple model find the messages? A balanced accuracy close to 50 % means it cannot. A value close to 100 % would mean the task is trivial, or that a shortcut gives the label away. The check reports the result on the test split, and a cross-check in which every pair is tested once by a model trained on pairs that share no recording with it. It gives the mean balanced accuracy over the pairs with a 95 % t-interval.

**Measures of the detection model:**

- balanced accuracy, ROC AUC and PR AUC, because only about 6 % of the examples contain a message, so plain accuracy is misleading (a model that always answers "no" scores about 94 %);
- detection against SNR.

Every result is given with its number of examples and of examples that contain a message.

## 6.2 Validation Results of Phase A

### 6.2.1 Message Loudness (A2)

Table 6.1: Results of A2 (gate report A2).

| Check | Data | Result | Pass? |
|---|---|---|---|
| V1 known truth | 6 targets (−10 to 40 dB) × 4 floors × 5 message types | measured SNR within 0.01 dB of the target; phase error < 10⁻⁶ rad | PASS |
| V2 held-out real data | 2 recordings not used for tuning; floor from the first half, checked on the second | 100 % of messages within ±0.5 dB of 20 dB (medians 19.80 and 19.98 dB) | PASS |
| V4 negative controls | twice the floor; the other recording's floor | fail on every recording | PASS (fails as it must) |
| V5 ablation | loudness off vs on | SNR difference between recordings 18.2 dB → 0.17 dB | PASS |

The first V2 run failed, because it measured the SNR over everything in the gap and not over the receiver noise. The team decided the definition (P1: SNR over the receiver noise, with the SINR reported), and the rule was corrected before the next run. The official run on all 12 clean recordings is still to be made with the final data.

### 6.2.2 Step Order and Band-Overlap Label (A5)

Independent code recalculated every label from the insertion log: 0 differences. The seven known overlap cases gave the expected labels in every background mode. The old step order and overlap rule failed the same checks, as they must. On the two held-out recordings, the frequency-first rule lowered the share of "unknown" band-overlap labels from 36.5 % to 0 % without changing any message.

### 6.2.3 Other Phase A Steps (A0, A1, A3, A4, A6)

## 6.3 Validation Results of Phase B

### 6.3.1 Distance (B1)

Table 6.2: Results of B1 (gate report B1, seed 3131, 40 drone layouts).

| Check | Result | Pass? |
|---|---|---|
| V1 positions | 10,000 positions inside their ranges, means within 1 % of the middle, KS p > 0.01 | PASS |
| V1 formulas | every model within 0.01 dB of hand values (80.19 dB free space at 100 m); two-ray tends to the plane-earth law; reflection −1 at grazing | PASS |
| V1 end to end, recording 1 | 3,079 messages; median error 0.20 dB; 99.8 % within ±1 dB | PASS |
| V1 end to end, recording 2 | 2,870 messages; median error 0.03 dB; 99.8 % within ±1 dB | PASS |
| Measured path-loss exponent | 2.00 (model: 2.00) | PASS |
| V4 layer off | measured exponent ≈ 0, so the check fails | PASS (fails as it must) |
| Literature range | model exponents 2.0–2.2 inside the measured 2.01–2.6 [12]–[14] | PASS |
| Real AERPAW data [15] | not run: the download needs a login | not run (limit) |

The 0.20 dB median error on the first recording is the known drift of its noise floor (Section 3.5.3), not an error of the layer.

### 6.3.2 Shadowing (B2)

Table 6.3: Results of B2 (gate report B2).

| Check | Result | Pass? |
|---|---|---|
| V1 distribution | 20,000 links: spread within 3 % of 4 dB, mean within 0.1 dB of 0, KS p > 0.01 | PASS |
| V1 time correlation | τ = 1 s: correlation at 0.1–2 s within 0.05 of Equation 3.6, also in random time order | PASS |
| V1 end to end, run 1 | spread 3.88 dB (95 % CI 3.62–4.13), but mean −0.66 dB against ±0.5 dB | FAIL |
| V1 end to end, run 2 (seed 4242) | spread 4.10 dB (95 % CI 3.79–4.40); per link, median 0.14 dB from the drawn value, 100 % within ±1 dB | PASS |
| V4 layer off | spread 0.09 dB, so the check fails | PASS (fails as it must) |

Run 1 failed a rule, not the code: the 400 values the code had drawn had means of −0.36 and −0.75 dB by chance, and the data carried exactly these values. A rule on the mean of 400 draws tests luck. It was replaced, before run 2 and openly in the gate report, by a comparison of each link with its drawn value. The failed run is kept in the evidence (`B2_shadowing_evidence_run1_fail.json`).

### 6.3.3 Packet Loss (B8)

Table 6.4: Results of B8 (gate report B8).

| Check | Result | Pass? |
|---|---|---|
| V1 formula pieces | preamble term = brute-force count; voting term = simulation; bit error rate over 10⁶ bits at 4 dB = 1.5p − p² | PASS |
| V1 against the real decoder | 5 message types × 3 SNRs (1, 3, 5 dB), 4,000 messages each: decoded share inside the 99.9 % binomial interval in all 15 cells | PASS |
| V4b wrong model | the Gray-mapping formula fails for every message type | PASS (fails as it must) |
| V1 in the traffic | 341 of 469 commands acknowledged at the first try, against 333.2 ± 5.5 expected (z = 1.4); 290 resends | PASS |
| V4 layer off | all 469 acknowledged at the first try (z = 24.8), so the check fails | PASS (fails as it must) |

**Range result.** With the legal transmit power (16 dBm), free-space loss between drones and a noise figure of 8 dB, Es/N0 is 37.0 dB at 100 m. A link loses 1 % of its packets only beyond about 3.1 km. With the exponent measured at low altitude (2.72 [16]), the 1 % point moves to 220–800 m, inside swarm distances. So in open air, packet loss comes from shadowing, fading and long distances, not from typical swarm spacing.

### 6.3.4 Scenario Presets

All three presets load, every value lies inside its layer's validated range, and every preset runs end to end through the message chain (Section 3.6.8). The preset checks of B3 (K inside 7–20 dB) and B4 (delay spread inside 10–150 ns, never K = 15 dB with 100–150 ns) pass on countryside and city.

### 6.3.5 Fading, Echoes and Extra Noise (B3–B5)

### 6.3.6 Wi-Fi and Bluetooth Backgrounds (B6)

## 6.4 Test Builds of the Complete Pipeline

Before the final data, the complete pipeline was run on the recordings at hand. It used every Phase A step (one real background, receiver flaws, loudness over the floor at 20 dB, frequency offset of up to 20 ppm, 12-bit rounding) and the scenario presets, with realistic traffic. These recordings are not clean, so they test the pipeline and not the final dataset.

Table 6.5: Test builds (every example 5 ms; positives = examples with a message).

| Build | Recordings | Pairs | Examples | Positives | Check model, test | Cross-check (mean ± 95 %) | Audit |
|---|---|---|---|---|---|---|---|
| Wi-Fi, countryside | 6 WIFI | 3 | 1,200 | 77 | 58.3 % (AUC 0.660) | 56.8 % ± 11.9 | — |
| Wi-Fi, city | 6 WIFI | 3 | 1,200 | 77 | 58.1 % (AUC 0.658) | — | — |
| Wi-Fi, open_field | 6 WIFI | 3 | 1,200 | 77 | 60.4 % (AUC 0.663) | — | — |
| Wi-Fi, base (one-command build) | 6 WIFI | 3 | 1,200 | 77 | — | 56.0 % ± 12.4 | PASS |
| Wi-Fi, countryside (one-command build) | 6 WIFI | 3 | 1,200 | 77 | — | 51.6 % ± 7.7 | PASS |
| Bluetooth + both, countryside | 12 BLUE + 9 BOTH | 15 | 5,964 | 385 | 49.3 % (AUC 0.492) | 50.9 % ± 2.3 | — |
| Bluetooth, countryside (B6 subset) | 6 BLUE | 3 | 1,200 | 75 | — | — | PASS |

Every build passed the label checks. The message SNR spans about 2–43 dB (median 15 dB in the Bluetooth build), because distance, shadowing and fading move it around the 20 dB reference. One pair builds in about 25 s and takes about 0.96 GB.

**Analysis.**

1. *The pipeline is complete.* It runs end to end with every layer on, on 6 and on 21 recordings, and the audit replays every checked build exactly.
2. *The task is hard but learnable on Wi-Fi backgrounds.* The simple check model finds messages a little above chance (56–60 %, ROC AUC 0.66), which is the intended regime: learnable but not trivial, with no shortcut that gives the label away. With only three pairs, the cross-check interval is wide (±8 to ±12 points), so these values only show the regime.
3. *Bluetooth hides the messages from a simple model.* On Bluetooth and Bluetooth + Wi-Fi backgrounds, the check model is at chance (50.9 % ± 2.3 over 15 pairs). Bluetooth hops across the band in short bursts 1–2 MHz wide and up to a few milliseconds long, so in a 5 ms example they look much like our 4 MHz wide, 0.2 ms long messages to power-based features. This is a result about the environment, not a fault: the labels pass every check. It motivates a detection model that uses the shape of the signal (Section 6.7).
4. *A bug was found by the audit.* When the build limited the pairs per recording inside the build script, the audit replayed all pairs and failed. The limit became a configuration setting that the audit replays (Section 5.5). The audit, which compares the full saved output, made the fault visible.
5. *Independent check of the B6 files.* Twenty-one Bluetooth and Bluetooth + Wi-Fi files downloaded separately by the author match the size and SHA-256 hash in Member 4's frozen list exactly (21 of 21).

**Self-check runner** (Phase B mode, after the last merge):

- PASS: B1, B2, B3, B4, B5, B6 data preparation, B6 background selection, B8 and the scenario integration.
- BLOCKED: B6 measurements, because Member 1's burst-statistics step was not merged yet.

## 6.5 Steps Merged before their Validator's Full Rerun

To finish the pipeline in time, these steps were merged into the shared branch before the validator's full rerun. They must be rerun on the final data, and the results reported:

- B1, B2 and B8: owner gate runs pass; the validator's review is outstanding.
- B5: the parts that need no recordings were reproduced exactly; the parts on the recordings are outstanding.
- B6 data: the reviewer's blocking points were addressed, and the sign-off waits on his rerun; the author's independent check of 21 files passed (Section 6.4).
- Audit and self-check runner: six changes requested by the reviewer are still open.
- A6 new-recordings test: FAIL, 3 of 6 pairs, reported as a limit.

## 6.6 The Final Dataset

## 6.7 Detection Model Results

## 6.8 Discussion

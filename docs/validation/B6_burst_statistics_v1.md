# Gate report: B6 measurements: burst statistics, known truth (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-20 · Commit: 3442bf3

Report written: 2026-12-20 · Commit: d48be57 · Config: - · Seed: 20261222

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1a found | share of planted bursts >= 6 dB found (a found burst overlapping it in time with its centre within max(1 MHz, half its width)), per kind, mixed recordings | >= 95% for Wi-Fi-like and for Bluetooth-like |
| V1b time | the larger of /start error/ and /end error/ of the found ones (not touching drone activity) | bursts >= 10 dB: <= 5 us for >= 95%; 6-10 dB: <= 15 us for >= 90%; each kind |
| V1c frequency | /centre error/; /bandwidth error/ | centre <= 0.25 MHz and bandwidth <= max(0.3 MHz, 5%) for >= 95%, each kind |
| V1d level | level_db error (power per Hz over the noise's) | median within +-1 dB and >= 95% within +-2 dB, each kind |
| V1e rate and duty cycle | summary rate_per_s and duty_cycle vs the planted truth (all levels), mixed recordings pooled | each within 10% of the truth |
| V4a pure noise | bursts found in recordings without any | <= 1 per second of quiet time |
| V4b no made-up bursts | found bursts matching no planted one, mixed recordings | <= 1 per second of quiet time |
| V4c kinds told apart | share_wide of Wi-Fi-only recordings; share_narrow of Bluetooth-only recordings | >= 90% each |
| V4d drone activity | with a drone's activity mask: bursts reported inside it; quiet_s vs the mask's quiet time | none inside; quiet_s within 1% |

Rules fingerprint: sha256:6a75f1bf032fcb0e6850d186dd04be4d96d3ad6a43fa5f75d8141020628919d6

## 2. Data

Made-up recordings of 0.5 s at 60 MS/s (realism.testsignals.planted_bursts), new seeds from 20261222: 10 with Wi-Fi-like and Bluetooth-like bursts, 10 of noise only, 3 + 3 with one kind, 3 with a drone's activity mask.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| V1a found | Wi-Fi-like | 1 |  | >= 95% | PASS | 405 of 405 (>= 6 dB) |
| V1b time | Wi-Fi-like | 1 |  | >= 95% within 5 us (>= 10 dB); >= 90% within 15 us (weaker) | PASS | strong: 95th percentile 2.8 us; weaker: 100.0% within 15 us (61) |
| V1c frequency | Wi-Fi-like | 1 |  | >= 95% | PASS | centre 95th pct 0.037 MHz |
| V1d level | Wi-Fi-like | 0.003267 |  | median +-1 dB, >= 95% within +-2 dB | PASS | 100.0% within +-2 dB |
| V1a found | Bluetooth-like | 1 |  | >= 95% | PASS | 373 of 373 (>= 6 dB) |
| V1b time | Bluetooth-like | 0.9844 |  | >= 95% within 5 us (>= 10 dB); >= 90% within 15 us (weaker) | PASS | strong: 95th percentile 3.0 us; weaker: 100.0% within 15 us (53) |
| V1c frequency | Bluetooth-like | 0.9839 |  | >= 95% | PASS | centre 95th pct 0.052 MHz |
| V1d level | Bluetooth-like | -0.5249 |  | median +-1 dB, >= 95% within +-2 dB | PASS | 100.0% within +-2 dB |
| V1e rate and duty cycle | mixed | 0.00452 |  | <= 10% | PASS | rate 176.2 vs 177.0 per s; duty 0.109 vs 0.109 |
| V4a pure noise | noise only | 0.2 |  | <= 1 per s | PASS | 1 in 5.0 s |
| V4b no made-up bursts | mixed | 0.2 |  | <= 1 per s | PASS | 1 in 5.0 s |
| V4c kinds told apart | Wi-Fi only / Bluetooth only | 0.9913 |  | >= 90% | PASS | share wide 0.99; share narrow 1.00 |
| V4d drone activity | with an activity mask | 0 |  | 0 inside; quiet within 1% | PASS | quiet_s off by 0.29% |

Effect sizes:

881 bursts found of 885 planted (all levels); 1 matching none; 1 in pure noise.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: nothing real: known truth only
- Assumed (with source or range): Wi-Fi and Bluetooth bursts look like flat noise over their band at this resolution (OFDM and narrow FSK); real recordings are judged by the B6 gate (Member 4)

## Notes

The detector's constants (realism.measure BURST_*) were tuned on made-up recordings with seeds 100-105, 500 and 600-615 before these rules; this run uses other seeds. Known: 1 MHz bursts read about 0.1 MHz wide and 0.5 dB low (the analysis window's spread); bursts under about 6 dB are found less often.

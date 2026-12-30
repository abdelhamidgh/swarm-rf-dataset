# Gate report: B6 measurements: burst statistics, known truth (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-20 · Commit: 7aee91e

Report written: 2026-12-20 · Commit: 93f465a · Config: - · Seed: 20261224

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1a found | share of planted bursts >= 6 dB found (a found burst overlapping it in time with its centre within max(1 MHz, half its width)), per kind, mixed recordings | >= 95% for Wi-Fi-like and for Bluetooth-like |
| V1b time | the larger of /start error/ and /end error/ of the found ones (not touching drone activity) | bursts >= 10 dB: <= 5 us for >= 95%; 6-10 dB: <= 15 us for >= 90%; each kind |
| V1c frequency | /centre error/; /bandwidth error/ | centre <= 0.25 MHz and bandwidth <= max(0.3 MHz, 5%) for >= 95%, each kind |
| V1d level | level_db error (power per Hz over the noise's) | median within +-1 dB and >= 95% within +-2 dB, each kind |
| V1e rate and duty cycle | summary rate_per_s and duty_cycle vs all planted bursts (all levels, the 0 Hz zone included), mixed recordings pooled | each within 10% of the truth |
| V4a pure noise | bursts found in recordings without any | <= 1 per second of quiet time |
| V4b no made-up bursts | found bursts matching no planted burst at all (those in the 0 Hz zone included: they are real bursts, only not judged for accuracy), mixed recordings | <= 1 per second of quiet time |
| V4c kinds told apart | share_wide of Wi-Fi-only recordings; share_narrow of Bluetooth-only recordings | >= 90% each |
| V4d drone activity | with a drone's activity mask: bursts reported inside it; quiet_s vs the mask's quiet time | none inside; quiet_s within 1% |
| V4e own bands | with a switching band of the recording itself at 24.6-26 MHz and its band times: share of found bursts centred in it labelled in_known_band True; share of the planted bursts found labelled False | >= 95% each |
| Scope | made-up recordings all hold the DC offset wandering (6 dB); planted bursts at least half inside +-0.5 MHz are not expected, those within 1.5 MHz of 0 Hz are judged in V1a only | applies to every check above |

Rules fingerprint: sha256:afeaf5f1e52b80fafc22a51c6e355dc46f1f75b82a41df588a5d8778c189de31

## 2. Data

Made-up recordings of 0.5 s at 60 MS/s (realism.testsignals.planted_bursts), new seeds from 20261224: 10 with Wi-Fi-like and Bluetooth-like bursts, 10 of noise only, 3 + 3 with one kind, 3 with a drone's activity mask, 3 with a switching band of their own; all with the DC offset wandering (6 dB).

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| V1a found | Wi-Fi-like | 1 |  | >= 95% | PASS | 394 of 394 (>= 6 dB); 0 within 1.5 MHz of 0 Hz |
| V1b time | Wi-Fi-like | 1 |  | >= 95% within 5 us (>= 10 dB); >= 90% within 15 us (weaker) | PASS | strong: 95th percentile 2.8 us; weaker: 100.0% within 15 us (63) |
| V1c frequency | Wi-Fi-like | 0.9975 |  | >= 95% | PASS | centre 95th pct 0.039 MHz |
| V1d level | Wi-Fi-like | -0.01147 |  | median +-1 dB, >= 95% within +-2 dB | PASS | 100.0% within +-2 dB |
| V1a found | Bluetooth-like | 0.9973 |  | >= 95% | PASS | 363 of 364 (>= 6 dB); 18 within 1.5 MHz of 0 Hz |
| V1b time | Bluetooth-like | 0.9863 |  | >= 95% within 5 us (>= 10 dB); >= 90% within 15 us (weaker) | PASS | strong: 95th percentile 2.9 us; weaker: 100.0% within 15 us (54) |
| V1c frequency | Bluetooth-like | 0.9769 |  | >= 95% | PASS | centre 95th pct 0.047 MHz |
| V1d level | Bluetooth-like | -0.5713 |  | median +-1 dB, >= 95% within +-2 dB | PASS | 99.4% within +-2 dB |
| V1e rate and duty cycle | mixed | 0.01259 |  | <= 10% | PASS | rate 172.6 vs 174.8 per s; duty 0.106 vs 0.106 |
| V4a pure noise | noise only | 0.2 |  | <= 1 per s | PASS | 1 in 5.0 s |
| V4b no made-up bursts | mixed | 0.2 |  | <= 1 per s | PASS | 1 in 5.0 s |
| V4c kinds told apart | Wi-Fi only / Bluetooth only | 1 |  | >= 90% | PASS | share wide 1.00; share narrow 1.00 |
| V4d drone activity | with an activity mask | 0 |  | 0 inside; quiet within 1% | PASS | quiet_s off by 0.27% |
| V4e own bands | with a band of their own | 1 |  | >= 95% each | PASS | in the band: 434 of 434 labelled; planted elsewhere: 238 of 238 labelled not |

Effect sizes:

863 bursts found of 874 planted (all levels); 1 matching none; 1 in pure noise.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: nothing real: known truth only
- Assumed (with source or range): Wi-Fi and Bluetooth bursts look like flat noise over their band at this resolution (OFDM and narrow FSK); real recordings are judged by the B6 gate (Member 4)

## Notes

Version 3: version 2 failed V4b because bursts half inside the 0 Hz zone were left out of the truth but still found (8 of its 9; found by looking after its report); V4b and V1e now count every planted burst, the detector is unchanged. Version 2 (after seeing the CLEAN baseline of 20 Dec: the DC offset and the drones' own bands): +-0.5 MHz around 0 Hz not judged, bursts in known bands labelled. The detector's constants were tuned on made-up recordings with seeds 100-105, 500, 600-615, 700-701 and 900-917, and version 2's seeds were looked at (the diagnosis), before these rules; this run uses other seeds. Known: 1 MHz bursts read about 0.1 MHz wide and 0.5 dB low (the analysis window's spread); bursts under about 6 dB are found less often.

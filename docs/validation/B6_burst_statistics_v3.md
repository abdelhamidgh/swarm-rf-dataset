# Gate report: B6 measurements: burst statistics, known truth (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-20 · Commit: 7aee91e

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

(Sections 2-5 are written by write_gate_report after the run.)

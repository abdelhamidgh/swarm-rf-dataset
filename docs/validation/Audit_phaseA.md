# Phase A - Dataset Audit Validation

Owner: Member 4 (Ahmad Milhem)
Date: 2026-12-18

## Objective

Extend the existing dataset audit to support real backgrounds
and advanced Phase A pipeline configurations.

## Implementation

- Replay real backgrounds using measured recording floor powers.
- Reproduce the message chain with deterministic random seeds.
- Restrict exact-zero checks to zero-background configurations.
- Support advanced configurations through deterministic batch replay.
- Compare saved labels, insertion logs and IQ samples.
- Reject missing, extra, corrupted and non-finite IQ samples
  in the advanced replay path.
- Remove stale PASS reports before rerunning an audit.
- Reject execution with Python optimization enabled.

## Real-data validation

Seed: 2026
Source pair: AIR#1__DIS#1
Background mode: one_real
ADC bits: 0
Noise type: none

| Test | Result |
|---|---|
| Original audit | FAIL: gap_background_power mismatch |
| Updated audit | PASS: 400 examples, 238 messages |
| Deliberately corrupted insertion log | Correctly rejected |
| Negative test exit code | 1 |
| False PASS report after failure | Not present |
| Simulated traffic build | 400 examples, 28 messages |
| Advanced deterministic replay | PASS, exit code 0 |

## Automated tests

- Clean validation: 42 passed.
- Background validation: 19 passed.
- Phase A audit tests: 7 passed.
- Total: 68 passed, 0 failed.

## Limitations and pending integration

ADC was disabled for the diagnostic builds because of the
known A1/A6 integration issue.

ADC-enabled and noise-enabled replay still require actual
build validation.

Advanced replay establishes reproducibility and saved-output
consistency, not independent physical correctness.

Both diagnostic builds used the same recording pair and are
not held-out validation datasets.

Final integrated validation remains pending.


## Phase B audit integration - 2026-12-24

The dataset audit now routes advanced Phase B configurations
to deterministic replay rather than legacy clean-data checks.

### Advanced audit routing

Advanced replay is selected when any of the following is active:

- ADC quantization.
- Added noise.
- Simulated traffic.
- Distance-dependent channel modelling.
- Shadowing.
- Fading.
- Echoes.
- Packet loss.
- Additional background noise.
- Real interference background selection.

Existing clean-data audit behaviour is preserved.

### Replay verification

The advanced audit rebuilds the dataset using its recorded
configuration and compares:

- Saved labels.
- Insertion logs.
- Expected and actual IQ file sets.
- IQ data types and finite values.
- Exact IQ array contents.

The report scope is named `Advanced dataset deterministic replay`
to reflect its applicability to both phases.

### Regression results

Seven additional regression cases cover Phase B audit routing.

The packet-loss routing case uses simulated traffic, as required
by the configuration. It does not isolate packet-loss routing
from the existing simulated-traffic condition.

| Check | Result |
|---|---|
| Dataset audit regression tests | 14 passed |
| Combined runner and audit regression tests | 108 passed |
| Full repository regression suite | 1077 passed, 1 skipped |

### Current limitations

Phase B routing has been regression tested. Complete real-data
deterministic replay for every Phase B component has not been
performed.

A separate 12-bit ADC diagnostic build passed all 400 saved IQ
grid checks. This is a runner grid-validation result, not an
ADC-enabled deterministic replay result.

Deterministic replay establishes saved-output consistency and
reproducibility, not independent physical correctness.

Full integrated and independent validation remain pending.

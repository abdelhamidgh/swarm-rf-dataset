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
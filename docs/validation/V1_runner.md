# Phase A - V1 Validation Runner

## Owner
Member 4 - Ahmad Milhem

## Implementation status
Preliminary runner implemented and locally tested.
Full V1 acceptance remains blocked.

## Usage

    python scripts/run_v1_checks.py --dataset DATASET_DIR --catalog CATALOG_CSV --out REPORT_JSON

## Implemented checks

- Component test execution for A0 through A6.
- Structured pytest result collection.
- Recording-specific 12-bit ADC grid validation.
- Dataset configuration validation.
- Missing, duplicate and corrupt input detection.
- Metadata example count validation.
- JSON reporting and exit codes.
- Separate full V1 acceptance status.

## Local test results

35 runner tests passed in 5.17 seconds.

The tests cover valid and invalid ADC grids,
missing and extra IQ files, malformed metadata,
duplicate IDs, unknown recordings, invalid configuration,
component test outcomes and report generation.

## Exit codes

- 0: Preliminary checks passed.
- 1: One or more preliminary checks failed.
- 2: One or more preliminary checks are blocked.

Exit code 0 does not imply full V1 acceptance.
The v1_gate field reports the separate acceptance status.

## Integration evidence

A smoke build was attempted using a catalog of 12 real
recordings, one selected same-split pair, seed 2026,
one_real background, 12-bit ADC and no added noise.

The build reached quantization but was rejected because
83.68% of the background samples matched recording
AIR_0010_00's ADC grid, below the required 99.99%.

The runner correctly returned BLOCKED for the incomplete
build because metadata.json and labels.csv were missing.

## Known blockers

- A1/A6 background and ADC grid integration.
- 24 previously observed A2 component test failures.
- A5 integration pending in the tested branch.
- Full V1 acceptance checks not yet integrated.

## Remaining validation

- Integrate the remaining V1 acceptance checks.
- Repeat the build after integration fixes.
- Validate a complete real-data build.
- Verify rejection of a deliberately corrupted real build.
- Perform the final reproducibility audit.

The current ADC grid check is not a substitute for all
A6 acceptance criteria or the complete V1 gate.

No full V1 acceptance claim is made.

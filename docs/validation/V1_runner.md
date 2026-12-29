# Phase A and Phase B - Validation Self-check Runner

## Owner

Member 4 - Ahmad Milhem

## Implementation status

The validation runner supports Phase A, Phase B and combined execution.
Local implementation and regression testing are complete for the current scope.
Full V1 acceptance and independent validation remain pending.

## Usage

Run from the repository root with the active virtual environment:

    python -m scripts.run_v1_checks --dataset DATASET_DIR --catalog CATALOG_CSV --a0-work A0_WORK --a4-work A4_WORK --a5-work A5_WORK --a6-work A6_WORK --a3-catalog A3_CATALOG --out REPORT_JSON

Ensure that the repository root and src directory are available
on PYTHONPATH.

## Implemented checks

- Component test execution for A0 through A6.
- Structured pytest result collection.
- A0 measurement evidence validation.
- A1 background known-truth validation.
- A2 loudness known-truth validation.
- A3 frequency and phase validation across five builds.
- A4 synthetic, negative-control and pipeline evidence checks.
- A5 local regression evidence validation.
- A6 local quantization evidence validation.
- Recording-specific 12-bit ADC grid validation.
- Dataset configuration and input integrity validation.
- Missing, duplicate and corrupt input detection.
- Metadata example count validation.
- JSON reporting and exit codes.
- Separate full V1 acceptance status.

## Local full-run results - 2026-12-18

| Check | Status |
|---|---|
| A0_measurements | PASS |
| A1_background | PASS |
| A2_loudness | FAIL |
| A3_frequency_shift | PASS |
| A4_receiver_flaws | PASS |
| A5_order_band | BLOCKED |
| A6_quantization | PASS |
| a4_synthetic | PASS |
| a4_pipeline | PASS |
| a0_known_truth | PASS |
| a5_v1e_local | PASS |
| a6_local_evidence | PASS |
| a1_known_truth | PASS |
| a2_known_truth | PASS |
| a3_known_truth | PASS |
| a3_v1b | PASS |
| a3_v1e | PASS |
| a3_v1c | PASS |
| a3_v1d | PASS |
| a3_v1f | PASS |
| build_adc_grid | FAIL |

Overall: FAIL
Exit code: 1

The runner completed successfully and generated its JSON report.

Report: v1_final_local_20261218_195039.json

The original report is retained locally. A path-sanitized copy is included in v1_evidence/v1_runner_results.json.

## Outstanding issues and limitations

- A2 component tests: 16 passed and 24 failed.
  The separate A2 known-truth check passed.
- A5 component tests were unavailable in the current branch.
  The saved local A5 regression evidence passed.
- The audited dataset used adc_bits=0 instead of adc_bits=12.
  The original full run reported this configuration mismatch
  as FAIL. No enabled ADC grid validation was performed.
- The subsequent runner update classifies an otherwise
  compatible dataset with ADC rounding disabled as BLOCKED.
  Other configuration mismatches and invalid grids remain FAIL.
- The original full-run report has not been modified.
- The complete runner was not rerun after this classification
  update; the updated behavior was verified by regression tests.
- Saved evidence checks do not replace independent reproduction
  of the original measurements and builds.
- Local component and known-truth results do not establish
  full scientific acceptance or held-out validation.

## Final runner regression tests

73 tests passed in 15.49 seconds.

The tests cover valid and invalid ADC grids, disabled ADC,
incorrect configurations, missing and extra IQ files,
malformed metadata, duplicate IDs, unknown recordings,
component outcomes, evidence handling and report generation.

git diff --check completed without reported issues.

## Exit codes

- 0: All executed preliminary checks passed.
- 1: One or more preliminary checks failed.
- 2: No preliminary checks failed, but one or more are blocked.

Exit code 0 does not imply full V1 acceptance.

## Negative control

| Check | Expected | Observed | Result |
|---|---|---|---|
| Invalid ADC configuration (8 instead of 12 bits) | FAIL | FAIL | PASS |
| Runner verdict | FAIL | FAIL | PASS |
| Runner return code | 1 | 1 | PASS |

The test used a separate copy of the build metadata and labels,
with `adc_bits` changed from 0 to 8. The original build was unchanged.
The real build check and report generation were exercised through
`main`, with unrelated expensive checks isolated.

Evidence: `v1_evidence/v1_negative_control.json`.

This verifies configuration-error detection and propagation,
not corruption of IQ samples or a complete unmocked run.

## Reproducibility

Local build: seed 2026, max_pairs 1, CLEAN recordings,
`background_mode=one_real`, `noise_type=none`, `adc_bits=0`.

```powershell
python -m swarmrf.cli --config CONFIG_YAML --seed 2026 build --catalog CATALOG_CSV --outdir DATASET_DIR --max-pairs 1
```

A0 known-truth checks:

```powershell
python -m scripts.check_find_band --catalog CATALOG_CSV --out A0_WORK/band_check --only-known-truth
python -m scripts.check_floor --catalog CATALOG_CSV --out A0_WORK/floor_check --only-known-truth
python -m scripts.check_flaws --catalog CATALOG_CSV --out A0_WORK/flaws_check
```

Historical regression revisions:

| Check | Before | After | Seed | Traffic modes |
|---|---|---|---|---|
| A5 V1e | ae49c6f | f17dbe6 | 2026 | per_gap, simulated |
| A6 V1k | 22fcccb | 8dc2f66 | 2026 | per_gap, simulated |

Both regressions used the same ordered validation catalog,
one source pair per build and separate historical worktrees.

For each revision and traffic mode:

```python
from swarmrf.config import Config
from swarmrf.assembly import run_batch

cfg = Config(seed=2026, traffic_mode=mode)
labels, logs, fs = run_batch(
    str(catalog), cfg, str(out / "iq"), max_pairs=1
)
labels.to_csv(out / "labels.csv", index=False)
logs.to_csv(out / "insertion_log.csv", index=False)
```

A6 V1k uses `adc_bits=0`. Each comparison directory contains
`before_per_gap`, `after_per_gap`, `before_simulated` and
`after_simulated`, with IQ, labels and insertion logs.

Regenerate the comparison reports from the repository root:

```powershell
$env:PYTHONPATH = "$(Get-Location);$((Resolve-Path .\src).Path)"
python scripts/v1_evidence/generate_a5_v1e.py A5_WORK
$env:A6_RESULTS = "A6_WORK"
python scripts/v1_evidence/generate_a6_v1k.py
python scripts/v1_evidence/generate_a6_numeric.py
```

A6 numerical checks use the fixed quantization test fixtures.

## Evidence

| Report (`v1_evidence/`) | Scope |
|---|---|
| `v1_runner_results.json` | Local full run |
| `a5_v1e_results.json` | A5 regression |
| `a6_v1k_results.json` | Disabled-ADC regression |
| `a6_numeric_results.json` | Numerical and negative checks |
| `v1_negative_control.json` | Runner negative control |

All three comparison generators were executed successfully.
The full-run and negative-control reports have local path
prefixes removed; their check outcomes are unchanged.

Exact reproduction requires the original catalogs, recordings,
conditioning, measurements, configurations and code revisions.
The generators do not independently authenticate input provenance.

## Verdict

Runner regression tests: 73 passed.
Isolated broken-build integration: PASS.

Full V1 acceptance remains unresolved pending the outstanding
component and integration checks listed above.


## Phase B integration - 2026-12-24

### Execution modes

The runner supports three execution modes:

| Mode | Scope |
|---|---|
| `A` | Existing Phase A checks and evidence validation |
| `B` | Phase B component and scenario integration tests |
| `all` | Combined Phase A and Phase B checks |

Phase A remains the default mode for backward compatibility.

Run Phase B component checks:

    python -m scripts.run_v1_checks --phase B --out REPORT_JSON

Run combined checks:

    python -m scripts.run_v1_checks --phase all --dataset DATASET_DIR --catalog CATALOG_CSV --a0-work A0_WORK --a4-work A4_WORK --a5-work A5_WORK --a6-work A6_WORK --a3-catalog A3_CATALOG --out REPORT_JSON

Phase A and combined execution require a dataset and catalog.
Phase B component checks do not require a generated dataset.

### Result handling

- PASS: all checks in the selected scope completed successfully.
- FAIL: at least one check failed.
- BLOCKED: required inputs or tests are unavailable, or execution
  cannot establish a successful result.

FAIL takes precedence over BLOCKED, which takes precedence over PASS.
Empty check collections cannot produce PASS.

Execution errors and invalid pytest reports are recorded without
preventing subsequent component checks from running.

Combined reports include separate Phase A and Phase B statuses.
Component test success does not establish full V1 acceptance.

### Phase B component results

Integration baseline: phaseB commit `06f761a`.

| Component | Status | Result |
|---|---|---|
| B1 Distance | BLOCKED | Test file unavailable |
| B2 Shadowing | BLOCKED | Test file unavailable |
| B3 Fading | PASS | 11 tests passed |
| B4 Echoes | PASS | 19 tests passed |
| B5 Extra noise | BLOCKED | Test file unavailable |
| B6 Data preparation | BLOCKED | Test file unavailable |
| B6 Measurements | BLOCKED | Required test files unavailable |
| B8 Packet loss | BLOCKED | Test file unavailable |
| Scenario integration | PASS | 30 tests passed |

Overall Phase B status: BLOCKED (exit code 2).

All 60 available component tests passed. The six blocked groups
require the corresponding component tests to be integrated.
B7 is deferred and is not included in the runner.

### Regression results

| Check | Result |
|---|---|
| Runner and audit regression tests | 108 passed |
| Full repository regression suite | 1077 passed, 1 skipped |
| Loudness and A5 insertion tests | 61 passed |

The full regression suite completed in 1437.20 seconds.
The skipped test used an empty parameter set in
`tests/test_realism_skeleton.py`.

All 108 targeted regression tests passed after the final runner and audit updates.

### Saved IQ grid validation

A separate diagnostic dataset was generated using real conditioned
recordings and recording-specific converter measurements.

| Parameter | Value |
|---|---|
| Seed | 2027 |
| Recording pair | AIR#1__DIS#1 |
| Background mode | one_real |
| Noise type | none |
| ADC bits | 12 |
| Receiver flaws applied | No |
| Generated examples | 400 |
| Detected gaps | 577 |
| Inserted messages | 229 |

| Grid check | Result |
|---|---|
| Files checked | 400 |
| Files passed | 400 |
| Files failed | 0 |
| Extra files | 0 |
| Exit code | 0 |

Saved IQ grid validation: PASS.

The build requires valid per-recording noise floor measurements.
Measurement JSON files must be readable as UTF-8 without a BOM.
The UTF-8 copies used for this build were verified to have
identical parsed content to all 12 original measurement files.

This diagnostic build verifies the saved-output grid check
on one recording pair. It is not a held-out dataset and does
not establish corpus-wide ADC acceptance.

### Current verdict and limitations

The Phase A and Phase B self-check runner is locally implemented
and regression tested.

The historical Phase A full-run evidence remains unchanged.
The previously failing loudness tests and unavailable A5 tests
were checked successfully on the current integration baseline.

A complete Phase A evidence run has not been repeated.
Combined-mode status handling has been regression tested,
but a complete combined evidence run remains pending.

Phase B component checks must be repeated after the remaining
component tests are integrated.

Full V1 acceptance and independent validation remain pending.


### B6 background selection coverage

The Phase B runner includes a dedicated
`B6_background_selection` component using
`tests/test_b6_background.py`.

Compatibility was verified against B6 commit `494a628`
using its separate worktree and source import path.

| Check | Result |
|---|---|
| Runner and audit regression | 108/108 PASS |
| Missing B6 test files handling | PASS |
| B6 data preparation through runner | 11/11 PASS |
| B6 background selection through runner | 10/10 PASS |

Both B6 component groups completed with zero failures,
errors or skipped tests.

The B6 measurement group remains BLOCKED on the tested
checkout because its required test files are unavailable.

These results establish component-test compatibility,
not full scientific V1-V5 acceptance.

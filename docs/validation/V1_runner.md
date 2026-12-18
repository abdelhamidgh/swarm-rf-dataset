# Phase A - V1 Validation Runner

## Owner

Member 4 - Ahmad Milhem

## Implementation status

The V1 validation runner is implemented and locally tested.
Full Phase A V1 acceptance remains unconfirmed.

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

<!-- Writer: (M4) · Reviewer: (M2) · Draft 1, 1 Jan 2027 -->
<!-- Sources: src/swarmrf/realism/background.py, src/swarmrf/assembly.py, src/swarmrf/scenario/background.py, scripts/prepare_a1.py, scripts/validate_background.py, scripts/validate_a1_noise_shape.py, scripts/prepare_b6.py, scripts/verify_b6_provenance.py, scripts/verify_b6_data.py, scripts/verify_b6_reference.py, scripts/validate_b6_background.py, scripts/run_v1_checks.py, scripts/check_clean_dataset.py, scripts/build_final.py and their tests, reviewed on phaseB. Supporting reports: docs/validation/A1_background.md, B6_data_preparation.md, B6_review_rules.md, V1_runner.md and Audit_phaseA.md. PRs #40, #60, #64 and #65. -->
<!-- For Member 3 (compiler): insert 5.7.2 under 5.7, 5.9.2 after Member 1's burst measurement in 5.9, and 5.10.2-5.10.3 after Member 1's validation toolkit in 5.10. Do not append a second Chapter 5 heading. Check final subsection numbering when compiling the report. -->

### 5.7.2 One-Real Background (A1)

The background modes described in Section 3.5.2 are implemented in `src/swarmrf/realism/background.py`. The main function is:

```python
build_background(x, y, mask_x, mask_y, mode,
                 zeroed=None, floor_x=None, floor_y=None)
```

The function takes two complex recordings, their activity masks and the selected background mode. The two noise powers are required in one-real mode. In one-real mode, the implementation checks that the powers are finite and positive, that both recordings and masks are one-dimensional, and that each mask has the same length as its recording.

In `one_real` mode, the function calculates the amplitude factor using the noise powers from A0. It copies recording A into a complex64 output array. Boolean masks then identify the samples where only B is active and where both recordings are active. The scaled samples of B replace A in the first case and are added to A in the second case. The remaining samples are unchanged. The `zero` mode returns the output of the original zero-background overlay, while `both_real` adds both recordings without level matching.

The function is called by `run_batch` in `src/swarmrf/assembly.py`. The pipeline loads the measurement files and passes their `floor_power` values to the function. This happens after the overlay and before the message insertion stage. The final build selects `background_mode: one_real`. When ADC rounding is enabled in one-real mode, the pipeline calls `snap_other_recording` to map B’s contribution onto recording A’s converter grid before message insertion (Section 3.5.7).

The following scripts make the A1 checks reproducible:

- `scripts/prepare_a1.py` conditions the 12 core CLEAN recordings, creates their catalog and copies the committed measurements into the preparation directory.
- `scripts/validate_background.py` loads the prepared recordings and their measured floors. It checks the four activity-mask states, measures the resulting gap noise, and runs the negative controls. It reports results for the fixed recording pairs in a CSV file.
- `scripts/validate_a1_noise_shape.py` estimates normalized power spectra from valid noise windows, compares recording pairs and applies additive white Gaussian noise controls. It records the spectral distances, reference limit and bootstrap diagnostics in JSON.
- `tests/test_background.py` and `tests/test_a1_noise_shape.py` check the background logic and spectral comparison routines.

The level-matching and spectral-shape checks are performed separately.

### 5.9.2 Preparation and Selection of Real Interference Recordings (B6)

The B6 recordings of Section 3.6.6 are prepared by `scripts/prepare_b6.py`. The script uses a fixed list of drone models, run numbers and interference conditions to locate the selected raw recordings. Before conditioning starts, it checks that the required files exist and that their sizes are valid for the I/Q format.

The script calls the same `condition_file` function used for the CLEAN recordings. The conditioned I/Q samples, activity mask and metadata are stored in an NPZ file for each recording. The script checks that the I/Q array and mask have equal lengths and that the sample count agrees with the raw file size. It creates `corpus_catalog.csv` for the 36 interference recordings and `corpus_catalog_all.csv` for the 48 recordings, including the 12 core CLEAN recordings.

File identity and output consistency are checked separately:

- `scripts/verify_b6_provenance.py` compares the selected raw files with their entries in the original archive using byte counts and SHA-256 hashes. The frozen manifest, `docs/validation/B6_raw_provenance.csv`, stores the expected identities.
- `scripts/verify_b6_data.py` uses `verify_b6_reference.py` by default. The reference verifier checks the raw identity, the catalog, the expected conditioned path and the saved array properties. The original output-integrity checks remain available through the `--historical-integrity-only` option.
- With `--recondition`, the reference verifier runs conditioning again and compares the regenerated I/Q and activity-mask arrays with the saved arrays. The comparison checks their shapes, data types and values exactly. The evidence records the code revision and execution environment. Existing evidence output files are not overwritten.

For example, from the repository root with the project environment installed, the data preparation and reference replay can be run as follows. The data root must contain the expected raw folder layout and the prepared CLEAN recordings.

```text
python -m scripts.prepare_b6 --data-root DATA_ROOT
python -m scripts.verify_b6_data --data-root DATA_ROOT
    --reference docs/validation/B6_raw_provenance.csv
    --recondition --out NEW_REPLAY_REPORT.csv
```

The second command is shown on several lines for readability; it is entered as one command.

The condition selector is implemented by `select_background(catalog, condition)` in `src/swarmrf/scenario/background.py`. The `background_condition` setting takes `clean`, `blue`, `wifi` or `both`. An empty setting leaves the catalog unchanged. An unsupported condition, a missing condition column or an empty selected subset raises an error. The pipeline uses the selected recordings when forming its pairs.

The script `scripts/validate_b6_background.py` exercises the condition selector and the pipeline under a functional test configuration. The tests in `test_prepare_b6.py`, `test_b6_background.py`, `test_b6_reference.py` and `test_scenario_skeleton.py` cover preparation, selection, reference checks and integration. Negative controls include substituting a CLEAN file for an interference recording and changing a saved I/Q array or activity mask. These checks establish data integrity, computational reproducibility and functional integration under the tested configuration.

### 5.10.2 Phase A and Phase B Self-Check Runner

The self-check runner is implemented in `scripts/run_v1_checks.py`. It brings together selected component tests and validation checks for Phase A and Phase B. It is separate from the scientific gate reports described in Section 3.7.

The `--phase` option selects A, B or both (`all`). Phase A is the default. `run_unit_checks` runs the chosen component test files through pytest and reads their XML test reports. Phase A also performs known-truth checks for A1–A3, an A4 synthetic check, an optional A3 pipeline check and a check of the saved dataset's ADC grid. The A0, A4, A5 and A6 evidence options inspect the stored validation outputs. These evidence checks are not fresh executions of the original experiments.

For the ADC grid, `check_build_quantization` reads the build metadata and labels, looks up recording A in the catalog and loads its measured converter profile. Every saved I/Q example is checked by `check_converter_grid`. The converter maps the samples to code coordinates; the check requires finite samples and a distance of at most 0.001 code units from an integer grid position in each branch. Missing, unreadable or extra I/Q files are detected. This checks grid alignment, not the occupancy of unused converter codes.

The implemented grid check requires `adc_bits: 12`, `background_mode: one_real` and `noise_type: none`. An unrounded build with the other settings matching is BLOCKED; other configuration mismatches are reported as FAIL. It is not a general grid check for every scenario configuration.

Phase B runs the selected test groups for the implemented environment layers and scenario integration. The scientific layer studies are evaluated separately through their dedicated validation scripts. For example:

```text
python -m scripts.run_v1_checks --phase B --out REPORT.json
```

The runner combines the individual results into an overall status. A failure takes priority over BLOCKED; PASS is used only if all checks report PASS. The process returns exit code 0 for PASS, 1 for FAIL and 2 for BLOCKED. Missing evidence or unavailable inputs can block individual checks. The separate full V1 gate status in the Phase A report is not marked PASS by this runner. Its final status and limitations are reported in Chapter 6.

### 5.10.3 Dataset Audit

The dataset audit is implemented separately in `scripts/check_clean_dataset.py`. It reads the build's `metadata.json`, `labels.csv` and `insertion_log.csv`, together with the source catalog. Its configuration is taken from the saved metadata rather than chosen anew.

For the basic pipeline, the audit reconstructs the recording pairs and seeded message insertion. It recomputes the joint gaps from the activity masks using a separate routine and checks the saved insertion log, labels, sample intervals, activity fractions and I/Q samples.

For advanced configurations, `audit_advanced` calls `run_batch` in a temporary directory with the original build configuration. It compares the replayed labels and insertion log with the saved tables, verifies the expected I/Q file set, and checks the saved arrays for finite values, matching data types and exact sample equality. By replaying the same generation pipeline, the audit verifies the reproducibility and consistency of the saved dataset.

The audit removes any previous `clean_checks.json` before running and writes a new PASS report only after its checks succeed. It must run with Python assertions enabled. It can be invoked using:

```text
python scripts/check_clean_dataset.py --catalog CATALOG.csv --outdir BUILD_DIR
```

The final build script, `scripts/build_final.py`, invokes the dataset audit by default unless the audit is explicitly disabled. It does not invoke the self-check runner as part of that audit. The audit and runner therefore provide complementary implementation checks, while the scientific validation results are presented separately.


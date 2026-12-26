# B6: Real interference data preparation and background selection

Owner: Ahmad Milhem (Member 4) | Updated: 2026-12-26 |
Scripts: `scripts/prepare_b6.py`, `scripts/verify_b6_data.py`, `scripts/verify_b6_reference.py`, `scripts/validate_b6_background.py` |
Evidence: `B6_data_integrity_evidence.csv`, `B6_background_integration_evidence.csv`, `B6_raw_provenance.csv`, `B6_reference_integrity.csv`, `B6_activity_comparison.csv`, `B6_reference_replay.csv` | Rules: `B6_review_rules.md`

**The step.** Extend the conditioned CLEAN subset with real BLUE,
WIFI and BOTH recordings for interference measurements and validation, and enable condition-specific background selection in the scenario pipeline.

## 1. Data

Source: [DroneDetect V2, IEEE DataPort](https://ieee-dataport.org/open-access/dronedetect-dataset-radio-frequency-dataset-unmanned-aerial-system-uas-signals-machine).

Two flying recordings per drone model and condition:

| Drone | Source folder | Run IDs |
|---|---|---|
| AIR | AIR_FY | 00, 01 |
| DIS | DIS_FY | 00, 01 |
| INS | INS_FY | 02, 03 |
| MA1 | MP1_FY | 00, 01 |
| MAV | MP2_FY | 00, 01 |
| MIN | MIN_FY | 00, 01 |

Condition codes: CLEAN = 00, BLUE = 01, WIFI = 10, BOTH = 11.
Flying-mode code: 10.

36 new recordings (12 per interference condition), combined
with the existing 12 CLEAN recordings.

The run IDs match the CLEAN subset for consistent selection,
not to establish experimentally paired conditions.

### Raw data provenance

The frozen reference manifest (`B6_raw_provenance.csv`)
identifies all 48 selected raw recordings by recording ID,
drone model, condition, relative source path, byte count
and SHA256.

All 48 recordings had distinct SHA256 values and matched
their corresponding entries in the original DroneDetect V2
archive by byte count and SHA256. Archive entry names and
CRC32 values are also retained in the manifest.

This establishes file identity against the inspected archive,
not independent authentication of the publisher's condition
labels or physical interference content. The frozen manifest
must not be regenerated from candidate files during verification.

## 2. Method

The existing conditioning pipeline (`condition_file`) is reused
without algorithm changes.

- Sampling frequency: 60 MHz.
- Centre frequency: 2437.5 MHz.
- IQ: complex64, zero mean and unit variance.
- Activity mask: boolean, 0.2 ms window, threshold multiplier 5.
- Drone and interference condition retained in metadata.

The preparation produces a B6-only catalog and a combined
catalog including CLEAN.

### Validation chronology

The original preparation, integrity rules and results were
committed together in `48d967f`. These historical results
were not preregistered.

The follow-up rules were frozen in `680d902` before the
new follow-up checks. The three disputed BLUE hashes had
already been inspected and are excluded from any claim
of prospective rule setting.

Additional reference-hardening and deterministic replay
rules were frozen in `eb5debc` before implementation
and execution of those new checks. Earlier provenance,
integrity, activity and selector results had already been
observed.

See `B6_review_rules.md` for the frozen criteria.
No retrospective claim of preregistration is made.

## 3. Results

### Historical output-integrity results

The following fourteen checks per recording describe
the original output-integrity assessment. They are not
preregistered physical acceptance gates.

| Check | Rule | Result |
|---|---|---|
| Sample count | Raw file size / 8 | 36/36 PASS |
| Mask length | Equal to IQ length | 36/36 PASS |
| IQ dtype | complex64 | 36/36 PASS |
| Mask dtype | boolean | 36/36 PASS |
| Finite IQ | All samples finite | 36/36 PASS |
| Mean | Absolute mean < 1e-5 | 36/36 PASS |
| Variance | Absolute error from 1 < 1e-5 | 36/36 PASS |
| Sampling frequency | Metadata and catalog agree with 60 MHz | 36/36 PASS |
| Centre frequency | Metadata and catalog agree with 2437.5 MHz | 36/36 PASS |
| Drone | Metadata matches catalog | 36/36 PASS |
| Condition | Metadata matches catalog | 36/36 PASS |
| Source | Metadata matches catalog | 36/36 PASS |
| Duration | Difference < 1e-10 s | 36/36 PASS |
| Activity fraction | Difference < 1e-10 | 36/36 PASS |

| Metric | Value |
|---|---:|
| B6 recordings | 36 |
| Combined catalog recordings | 48 |
| Recordings per condition | 12 |
| Recordings per model-condition group | 2 |
| Duplicate recording IDs | 0 |
| Missing conditioned paths | 0 |
| Maximum absolute mean | 1.9283e-7 |
| Minimum variance | 0.999999881 |
| Maximum variance | 1.000000180 |
| Activity fraction range | 0.093410-0.391615 |
| Historical output-integrity checks | 504/504 PASS |

Recording identities, catalog row preservation and conditioned
filename consistency also passed.

Per-recording results: `B6_data_integrity_evidence.csv`.

These checks establish output consistency within their
defined scope. Agreement between metadata and catalog
fields does not independently establish recording identity.
Zero mean and unit variance verify normalization, not
physical realism.

### Reference-backed integrity

The subsequent reference-backed verification passed
36/36 B6 recordings against the frozen raw manifest.

It additionally checked expected recording identities,
condition and model mapping, raw byte counts and SHA256,
expected conditioned paths and one-dimensional arrays.

Evidence: `B6_reference_integrity.csv`.

### Deterministic replay

The fresh conditioning replay passed 36/36 recordings,
including 12/12 BLUE, 12/12 WIFI and 12/12 BOTH.

All regenerated IQ and activity mask arrays matched the
saved arrays in shape, dtype and elementwise equality.

Evidence: `B6_reference_replay.csv`.

These results establish computational reproducibility
in the tested environment, not physical acceptance.

## 4. Data preparation reproducibility

Extract the recordings specified in section 1 under:

    B6_raw/<CONDITION>/<SOURCE_FOLDER>/<RECORDING_ID>.dat

Condition directories are BLUE, WIFI and BOTH.

The existing CLEAN recordings and their catalog are required
under `conditioned_a1/`, with valid local conditioned paths.

Run from the repository root with the project installed in
the active environment and imports resolving to this checkout:

    python scripts/prepare_b6.py --data-root PATH_TO_DATA

Outputs under `conditioned_b6/`:

- 36 conditioned NPZ files.
- `corpus_catalog.csv` (36 recordings).
- `corpus_catalog_all.csv` (48 recordings).

Preparation may overwrite existing generated outputs.
Use a separate preparation directory when independently
regenerating artifacts that must be preserved.

### Verification modes

Reference-backed integrity (default):

    python -m scripts.verify_b6_data --data-root PATH_TO_DATA --reference docs/validation/B6_raw_provenance.csv --out NEW_INTEGRITY_REPORT.csv

Fresh deterministic conditioning replay:

    python -m scripts.verify_b6_data --data-root PATH_TO_DATA --reference docs/validation/B6_raw_provenance.csv --out NEW_REPLAY_REPORT.csv --recondition

Historical output-only integrity:

    python -m scripts.verify_b6_data --data-root PATH_TO_DATA --out NEW_HISTORICAL_REPORT.csv --historical-integrity-only

Use new evidence paths for each execution. The verification
commands do not overwrite raw or conditioned artifacts.

### Historical verifier repeatability

The original integrity verifier was run twice against
the same saved outputs, with identical results on all
36 recordings and byte-identical evidence files.

This demonstrated verifier repeatability, not fresh
conditioning reproducibility.

Historical evidence SHA256:
`2BC55672F4C55CD11B323FFCFEFD14CED054545FB481CEEC9ACC3E9DE45DC2BC`

### Fresh conditioning replay evidence

The deterministic replay was executed on 2026-12-26.

| Metric | Result |
|---|---|
| Verification mode | reference_replay |
| Recordings passed | 36/36 |
| Failed recordings | 0 |
| Unique recording IDs | 36 |
| Wall-clock duration | 396.23 seconds |
| Exit code | 0 |
| Base Git revision | eb5debcf8c1fe15c1958b34645f85c98ec52a623 |
| Working tree dirty | True |
| Environment | Python 3.13.17; NumPy 2.5.5; SciPy 1.18.1; Windows 11; AMD64 |

Working tree diff SHA256 at execution:
`46e43fd68e60be35ac38a6cdc57267dee2083f905f771f4eb4cf8b8a8eaaf2c0`

Replay evidence SHA256:
`B0FAF0FD2CE6DC89FE5DD4264C287DC404E9359788796EC0918F98F080859407`

The replay was executed with uncommitted tracked changes.
The recorded revision alone therefore does not identify
the complete executed code state. The tracked diff
fingerprint was verified again after execution, before
subsequent documentation edits.

The replay used the unchanged conditioning implementation
and frozen settings. Each reference-valid recording was
processed individually, and regenerated arrays were
compared against the saved outputs without overwriting them.

Independent reviewer reproduction remains pending.

## 5. Background selection

The selector in `src/swarmrf/scenario/background.py`
preserves the original catalog when no condition is specified.
The conditions `clean`, `blue`, `wifi` and `both` select
only the corresponding recording subset.

Unsupported conditions, missing condition columns and
unavailable subsets are rejected explicitly.
The original catalog is not modified.

Selection was verified against the combined real catalog,
including condition membership, recording counts, drone
coverage and conditioned file availability.

These selector checks demonstrate functional catalog
filtering and recording availability. Their acceptance
rules were not frozen before the original execution
in `494a628`. They are historical functional evidence,
not preregistered scientific validation.

Condition-specific selection does not independently
validate the physical interference content of a recording.

## 6. Pipeline integration

The integration check used seed 2027, one training recording
pair per condition, `both_real` background mode, fixed SNR
mode, no additional noise, no receiver flaws and no ADC
rounding.

These settings represent a functional integration
configuration, not the full paper configuration.
In particular, receiver impairments, 12-bit ADC
quantization and additional noise were not exercised.

Actual recording paths were monitored during loading
to verify that the pipeline used the requested subset.

| Condition | Recording A | Recording B | Examples | Result |
|---|---|---|---:|---|
| CLEAN | AIR_0010_00 | DIS_0010_00 | 400 | PASS |
| BLUE | AIR_0110_00 | DIS_0110_00 | 400 | PASS |
| WIFI | AIR_1010_00 | DIS_1010_00 | 400 | PASS |
| BOTH | AIR_1110_00 | DIS_1110_00 | 400 | PASS |

All four builds completed at 60 MHz, producing 1,600
examples in total.

Evidence: `B6_background_integration_evidence.csv`

Evidence SHA256:
`0313C06902B0A1E39674A52DB07FE1657E5E3FFDD8286B836F2BAEE81AD5F6CE`

The standalone validation was repeated on 25 December 2026
at commit `494a628`. All four conditions passed and the
reproduced evidence CSV matched the original byte-for-byte.

### Scope of integration evidence

The four builds demonstrate that the scenario pipeline
can load the requested condition-specific recordings
and generate examples successfully under the tested
configuration.

Only one training recording pair per condition was
exercised. These results do not establish integration
coverage across all recordings, drone combinations,
random seeds or paper configurations.

The original integration acceptance rules were not
frozen before execution. The repeated run demonstrates
repeatability of the recorded functional results,
not preregistered scientific acceptance.

Measured receiver impairments, calibrated noise-floor
and converter behavior were not established by these
builds. Consequently, these results do not establish
A4 or A6 acceptance or full B6 physical realism.

### Reproduction

From the repository root:

    python -m scripts.validate_b6_background --catalog PATH_TO_CATALOG --out NEW_OUTPUT_DIRECTORY

Use the combined `corpus_catalog_all.csv` generated by
the B6 preparation script.

## 7. Software validation

### Historical software validation

The following results describe the original software
validation before the follow-up reference and replay
hardening changes.

| Check | Result |
|---|---|
| Data preparation unit tests | 11/11 PASS |
| Background selection unit tests | 10/10 PASS |
| Scenario skeleton tests | 29/29 PASS |
| Combined targeted tests | 50/50 PASS |
| Real catalog selection | PASS |
| Self-check runner compatibility | 21/21 PASS |
| Historical full regression suite | 989 passed, 1 skipped |

The full regression suite completed with exit code 0
on 25 December 2026 at commit `494a628`.

The skipped test in `tests/test_realism_skeleton.py`
had an empty parameter set.

Runner compatibility was verified against the B6 checkout
using the separate runner worktree. The runner update is
recorded in commit `2025901`.

### Follow-up reference verification and negative controls

The reference verifier was exercised using valid synthetic
fixtures and deliberately corrupted or inconsistent inputs.

| Negative control | Expected behavior | Test result |
|---|---|---|
| Truncated conditioned NPZ | Reject unreadable artifact | PASS |
| Non-normalized IQ | Reject invalid normalization | PASS |
| Swapped condition | Reject inconsistent recording identity | PASS |
| CLEAN substituted for WIFI | Reject raw reference mismatch | PASS |
| Invalid or inconsistent reference manifest | Reject invalid reference | PASS |
| Malformed CSV structure | Reject malformed input | PASS |
| Incorrect array dimensions | Reject invalid array structure | PASS |
| Missing raw or conditioned files | Reject missing artifacts | PASS |
| Incorrect or external recording paths | Reject invalid paths | PASS |
| Raw identity mismatch | Reject before loading or replay | PASS |

The four reviewer-requested negative controls were
exercised through both direct verifier tests and the
public command-line interface.

### Deterministic replay and evidence protection

Additional tests verified the following behaviors:

| Check | Test result |
|---|---|
| Valid deterministic replay baseline | PASS |
| Aggregate-preserving IQ corruption detected by replay | PASS |
| Activity mask corruption detected by replay | PASS |
| Exact equality across comparison chunk boundaries | PASS |
| Array shape and dtype mismatch detection | PASS |
| Replay not skipped after an output-integrity failure | PASS |
| Existing evidence protected from overwrite | PASS |
| Working tree fingerprint calculation | PASS |

The IQ and mask corruption controls demonstrate that
aggregate output-integrity checks can pass even when
individual samples or mask positions have changed.
Deterministic replay detects these inconsistencies.

PASS for a negative control means that the verifier
correctly rejected the deliberately invalid input.

### Follow-up targeted regression

The final targeted regression after the reference and
replay hardening changes reported 103 passed tests
in 79.87 seconds on 26 December 2026.

This includes the reference verification tests and
the related preparation, background selection and
scenario regression tests.

These software tests establish implementation behavior
under the tested inputs. They do not independently
establish the physical validity of the real recordings
or the scientific acceptance of B6.

### Final full regression

The complete software test suite was executed on
26 December 2026 after the follow-up reference and
deterministic replay implementation changes.

| Metric | Result |
|---|---|
| Passed | 1133 |
| Failed | 0 |
| Skipped | 1 |
| Pytest duration | 1262.92 seconds |
| Exit code | 0 |
| Code revision (HEAD) | `eb5debcf8c1fe15c1958b34645f85c98ec52a623` |
| Working tree | Modified, uncommitted implementation |

The skipped test was
`test_not_built_steps_stop_and_name_their_owner`
in `tests/test_realism_skeleton.py`.

The `NOT_BUILT` dictionary is empty, resulting in an
empty parameter set for this test. The same skip was
present in the historical full regression.

Post-regression checks confirmed the expected working
tree file set, unchanged HEAD, no staged changes,
a clean Git diff check and an unchanged deterministic
replay evidence SHA256.

The full regression establishes software compatibility
within the exercised test suite. It does not establish
independent scientific acceptance of B6.

### Reproduction

    python -m pytest tests/test_b6_background.py tests/test_prepare_b6.py tests/test_scenario_skeleton.py -q

Reference verification and negative controls:

    python -m pytest tests/test_b6_reference.py -q

Full software regression:

    python -m pytest -q --tb=short -rs

## 8. Limitations

### Dataset coverage and recording identity

The subset is balanced by recording count, but its
representativeness of the full DroneDetect dataset has
not been established.

Matching drone models and run IDs do not establish
experimentally paired conditions or identical flight
behavior.

Raw SHA256 and archive agreement establish recording
identity against the inspected archive, not independent
physical authentication of interference labels.

### Interference content evidence

Member 1's burst-statistics analysis provides complementary
physical evidence in
`B6_real_interference.md`
(PR #50, revision `752b583`).

The reported observations include:

- BLUE: increased narrow bursts of varying duration
  in six of six drone models.
- BOTH: increased narrow bursts in five of six drone
  models.
- The narrow bursts are approximately 0.8-0.9 MHz wide,
  consistent with Bluetooth packet activity.
- WIFI: wide bursts outside the activity mask in five
  of six drone models, with MA1 as the exception.
- Wide and narrow burst patterns provide supporting
  evidence for the WIFI and BOTH condition labels.

These measurements support the expected interference
patterns but do not establish independent ground-truth
classification of every burst.

The burst analysis examines samples outside the activity
mask. Its observations therefore do not quantify all
interference present in the recordings.

### Activity mask comparison

The per-recording comparison is retained in
`B6_activity_comparison.csv`.

The following statistics are calculated directly from
the activity fractions in that evidence file.

| Condition | Recordings | Mean | Median | Minimum | Maximum |
|---|---:|---:|---:|---:|---:|
| CLEAN | 12 | 0.134185 | 0.114134 | 0.099240 | 0.214125 |
| BLUE | 12 | 0.244472 | 0.251398 | 0.147710 | 0.347799 |
| WIFI | 12 | 0.202601 | 0.228752 | 0.093410 | 0.264161 |
| BOTH | 12 | 0.297306 | 0.319404 | 0.138727 | 0.391615 |

Activity fractions are higher than those of the
corresponding CLEAN run IDs in 35 of 36 interference
recordings.

The sole exception is `MA1_1010_01`:

| Recording | Condition | Activity fraction |
|---|---|---:|
| MA1_0010_00 | CLEAN | 0.117345 |
| MA1_0010_01 | CLEAN | 0.109282 |
| MA1_1010_01 | WIFI | 0.093410 |

The WIFI recording has an activity fraction approximately
0.015871 lower than its corresponding CLEAN recording.

These descriptive comparisons do not establish causal
effects because the recordings are not experimentally
paired flights.

### Activity mask and message placement

The existing activity mask uses total signal power,
a 0.2 ms window and a threshold of five times the
median power envelope.

Interference can increase the median power envelope
and consequently the detection threshold. This may
cause genuine drone bursts to remain unmarked.

Conversely, interference bursts can be marked as
activity even when they are not drone transmissions.

The activity mask is therefore not a drone-only mask
or an interference ground-truth annotation.

The scenario pipeline places simulated messages in
eligible mask gaps. Consequently, inserted messages
avoid mask-marked activity, including interference
that has been marked as busy.

Unmarked interference and missed drone bursts may
still overlap inserted messages.

This placement policy may reduce the available gaps
and introduce a learnable shortcut through differences
in interference overlap or message placement patterns.

The current preparation does not resolve this
separation problem. The unchanged conditioning
algorithm is retained, and the limitation must be
considered in downstream scenario design and evaluation.

### Normalization and condition balance

Per-recording zero-mean, unit-variance normalization
changes the absolute amplitude scale.

Recordings containing different amounts of interference
may therefore have different relative drone, interference
and noise-floor levels after normalization.

For swarm versus non-swarm comparisons, background
condition distributions should be matched across classes
and checked in the generated dataset.

Otherwise, a classifier may exploit background condition
or normalization-related differences rather than the
intended swarm communication characteristics.

The current preparation and integration evidence does
not establish that downstream class balance has been
achieved.

### Missing measurements and downstream acceptance

Member 1 is responsible for the interference measurement
work, including band, floor and burst-statistics evidence.

Member 2 is responsible for receiver impairment and
converter validation, including A6.

The required measured band and noise-floor inputs and
receiver impairment and converter evidence are not
established by this data preparation report.

Consequently, this work does not establish calibrated
noise-floor behavior, A4 acceptance or A6 acceptance.

### Integration coverage

The historical pipeline integration exercised one
training recording pair per condition under a functional
configuration rather than the full paper configuration.

Held-out validation, broader recording coverage and
downstream scientific acceptance require team coordination.

### Reproducibility and trusted artifacts

The historical integrity evidence established verifier
repeatability on existing saved outputs.

The follow-up deterministic replay additionally established
elementwise IQ and activity mask equality for all 36 B6
recordings in the tested software environment.

This computational reproducibility does not establish
physical correctness of the conditioning algorithm.

Conditioned NPZ metadata uses object arrays that require
`allow_pickle=True` when loaded. Only trusted local
artifacts should be processed through this legacy format.

The recorded working tree fingerprint covers tracked
Git differences, not untracked or ignored files.

Independent reproduction and full V1-V5 scientific
acceptance remain outside the demonstrated results.

## 9. Verdict and independent validation

### Validation status

| Component | Status |
|---|---|
| Raw recording provenance | PASS: 48/48 archive matches, distinct SHA256 values |
| Historical output integrity | PASS: 504/504 checks |
| Reference-backed integrity | PASS: 36/36 recordings |
| Deterministic conditioning replay | PASS: 36/36 recordings |
| Background selection | Functional PASS |
| Pipeline integration | Functional PASS: four builds, 1600 examples |
| Reviewer-requested negative controls | PASS |
| Follow-up targeted regression | PASS: 103 tests |
| Final full regression | PASS: 1133 passed, 1 skipped, exit code 0 |
| Drone and interference mask separation | UNRESOLVED |
| Scientific B6 acceptance | PENDING |
| Independent reviewer sign-off | PENDING |

### Independent reproduction and recording discrepancies

An earlier independent reproduction identified differences
for three BLUE recordings:

- AIR_0110_00
- AIR_0110_01
- DIS_0110_00

The frozen provenance manifest records their complete
raw SHA256 values, byte counts and original archive
entry information.

The local raw recordings matched the inspected original
archive entries by byte count and SHA256.

The subsequent reference-backed integrity verification
and deterministic replay passed all 36 B6 recordings,
including the three previously disputed recordings.

These local results provide evidence for resolving the
recording identity discrepancy. They do not replace
independent reviewer confirmation using the same
frozen reference manifest.

### Scientific acceptance boundary

The current evidence establishes local data provenance,
output integrity, computational reproducibility and
functional pipeline integration within the tested scope.

Member 1's interference measurements provide complementary
evidence for the expected interference patterns.

However, the activity mask separation limitation,
downstream condition balance, measured receiver and
noise-floor inputs, and held-out scientific acceptance
remain unresolved or outside the demonstrated scope.

B6 must not be treated as scientifically accepted or
included in validated paper scenarios until the required
team acceptance and independent review are completed.

### Independent validation

Validator: Mohammad Ghabboun (Member 2).

Independent reproduction should use the frozen reference
manifest, verified raw recordings and a clean checkout
of the reviewed implementation.

The reviewer should independently execute the reference
verification, deterministic replay and relevant software
tests using new evidence output paths.

Access to the required raw recordings and independent
reviewer reproduction remain pending.

Independent reproduction and sign-off: PENDING.

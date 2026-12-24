# B6: Real interference data preparation

Owner: Ahmad Milhem (Member 4) | Date: 2026-12-22 |
Scripts: `scripts/prepare_b6.py`, `scripts/verify_b6_data.py` |
Numbers: `B6_data_integrity_evidence.csv`

**The step.** Extend the conditioned CLEAN subset with real BLUE,
WIFI and BOTH recordings for interference measurements and validation.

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

## 3. Results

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
| Integrity checks | 504/504 PASS |
| Preparation unit tests | 11/11 PASS |

Recording identities, catalog row preservation and conditioned
filename consistency also passed.

Per-recording results: `B6_data_integrity_evidence.csv`.

## 4. Verdict

**PASS: all 36 recordings prepared and all integrity checks passed.**

This verdict covers data preparation and integrity only.
Scientific B6 acceptance remains pending.

## 5. Reproducibility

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

Verification:

    python scripts/verify_b6_data.py --data-root PATH_TO_DATA --out PATH_TO_REPORT.csv

Preparation may overwrite existing generated outputs.

**Reproducibility.** The integrity checks were run twice with
identical results on all 36 recordings. The evidence files
are byte-identical, confirmed by SHA256.

Evidence SHA256:
`2BC55672F4C55CD11B323FFCFEFD14CED054545FB481CEEC9ACC3E9DE45DC2BC`

Environment: Python 3.13.17, NumPy 2.5.5, SciPy 1.18.1.

## 6. Stated limits

1. The subset is balanced by recording count; representativeness
   of the full dataset has not been established.
2. Normalization changes the absolute amplitude scale.
3. The activity mask may include interference activity and
   is not a drone-only transmission mask.
4. Band, floor and burst-statistics measurements are separate
   from data preparation.
5. The held-out split requires team coordination.
6. These integrity checks do not establish V1-V5 acceptance.

## 7. Independent validation

Validator: Mohammad Ghabboun (Member 2).

Independent reproduction and sign-off: PENDING.


## 8. Background selection and pipeline integration

### Implementation

The B6 background selector is implemented in
`src/swarmrf/scenario/background.py`.

An empty condition preserves the original catalog.
The conditions `clean`, `blue`, `wifi` and `both`
select only the corresponding recording subset.

Unsupported conditions, missing condition columns and
unavailable subsets are rejected explicitly.
The original catalog is not modified.

The B6 entry was removed from the skeleton's NOT_BUILT
registry and replaced by dedicated known-truth tests.

### Validation results

| Check | Result |
|---|---|
| B6 background selection tests | 10/10 PASS |
| B6 data preparation tests | 11/11 PASS |
| Scenario skeleton tests | 29/29 PASS |
| Combined targeted regression | 50/50 PASS |
| Real catalog selection | PASS |
| Original catalog preservation | PASS |
| Real pipeline integration | 4/4 PASS |

The combined targeted regression completed in 4.98 seconds.

The combined catalog contains 48 recordings, with 12
recordings and six drone models per condition.
All selected recording paths exist.

### Real pipeline integration

The integration check used seed 2027, one recording pair
per condition, both_real background, fixed message power,
no additional noise, no receiver flaws and no ADC rounding.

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

### Reproduction

From the repository root, with the project environment active:

    python -m pytest tests/test_b6_background.py tests/test_prepare_b6.py tests/test_scenario_skeleton.py -q

    python -m scripts.validate_b6_background --catalog PATH_TO_CATALOG --out NEW_OUTPUT_DIRECTORY

Use the combined `corpus_catalog_all.csv` generated by
the B6 preparation script.

The integration results were obtained from the original
local execution. The equivalent standalone validation
script is provided for independent reproduction; its
full execution remains pending.

### Verdict and limitations

Background selection and functional pipeline integration: PASS.

The integration check covers one training recording pair
per condition and uses both_real background mode to isolate
B6 from measurement-dependent realism layers.

It does not establish held-out interference statistics,
corpus-wide representativeness or full V1-V5 acceptance.
Scientific B6 validation remains linked to Member 1's
burst-statistics measurements.

Independent validation by Member 2: PENDING.

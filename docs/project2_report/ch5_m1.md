<!-- Writer: (M1) · Reviewer: (M4) · Draft 1, 1 Jan 2027 -->
<!-- Sources: src/swarmrf/realism/measure.py, gates.py, receiver.py, src/swarmrf/traffic.py, scripts/ and tests/ (commit 620b080); docs/validation/inband_snr.md. -->
<!-- For Member 3 (compiler): Chapter 5 has no file slot for 5.7-5.11, so this file holds Member 1's parts. Each part says where it goes:
     5.7.1 and 5.7.5 under "5.7 Realism Steps of Phase A"; 5.9.1 under "5.9 Wi-Fi and Bluetooth Backgrounds (B6)";
     5.10.1 under "5.10 Audit and Self-Check Runner" (or as its own 5.x, your choice). Either paste them in, or add this file to ORDER after ch5_implementation_m3.md.
     Numbering: Algorithms 5.3-5.5 and Tables 5.2-5.3 are placeholders; set them when the report is compiled. -->

This part describes the code behind Member 1's steps: the measurements of the recordings (A0), the mirror borrow and the checks of the receiver flaws (A4), the in-band SNR, the burst measurement of B6, and the validation toolkit with the whole-dataset shortcut checks. Table 5.2 lists the files.

Table 5.2: Member 1's parts of the code.

| Part | File | Lines | Test functions |
|---|---|---|---|
| Measurements (A0, B6 bursts, own bursts) | `swarmrf/realism/measure.py` | 1,936 | 49 + 10 + 7 |
| Measuring every recording | `scripts/measure_recordings.py` | 429 | 12 |
| Validation toolkit | `swarmrf/realism/gates.py` | 466 | 17 |
| A0 gate | `scripts/gate_a0.py` | 294 | (in `test_measure.py`) |
| A4 held-out and known-message gates | `scripts/gate_a4_heldout.py`, `scripts/gate_a4_known_message.py` | 274 (known-message) | 7 + 6 |
| Mirror borrow | `with_borrowed_mirror` in `swarmrf/realism/receiver.py` | | 10 |
| In-band SNR | `scripts/inband_snr.py` | | 6 |
| B6 gate and measurement | `scripts/gate_b6_bursts.py`, `scripts/measure_bursts.py` | 328, 127 | (in `test_burst_statistics.py`) |
| Whole-dataset checks v1, v2, v3 | `scripts/check_whole_dataset*.py` | 517, 447, 289 | 11 + 8 + 10 |
| Diagnoses of W1 and W2b | `scripts/diagnose_w1.py`, `scripts/diagnose_w2b.py` | | 4 + 4 |
| Message start in a gap (W2b fix) | `gap_start` in `swarmrf/traffic.py` | | 9 |

Some test functions run several cases each, so the number of tests that `pytest` counts is higher. Two rules hold in every one of these files. No folder path of the computer that ran them is written into any output: a recording is named by its file name only. A value that could not be measured is written as `null`, never as a made-up number or NaN.

## 5.7 Realism Steps of Phase A (Member 1's parts)

### 5.7.1 Measurements of the Recordings (A0)

The measurements of Section 3.5.1 are three functions in `realism/measure.py`, each one a pure function of a recording's samples and activity mask:

- `find_band(iq, mask, fs)` finds the drone's own bands and when each one is on (Algorithm 3.10). Its constants sit at the top of the module with a comment each (for example a 256-point fine spectrum of 0.23 MHz and a 64-bin coarse one of 0.94 MHz), so a reader can see every choice in one place.
- `measure_floor` and `floor_details` measure the noise floor in 8 µs windows of clean noise, at least 16 µs away from any band (Algorithm 3.11). They also give the noise's shape in 64 steps, `filter_shape_db`, which A4 uses.
- `measure_receiver_flaws` measures the gain mismatch, the phase error and the image rejection near the centre (0.6–5 MHz) and across the band, with 95 % intervals from 400 bootstrap rounds over bursts (Algorithm 3.12). `near_centre_verdict` refuses a value whose expected error is more than half the mirror itself. This is why AIR_0010_00 has no mirror value.

`scripts/measure_recordings.py` runs them on every recording of a catalog and writes two files per recording. `<name>.json` holds the measured values, and `<name>_band_times.csv` says when each band is on. A summary table covers all of them. Each recording is loaded once, and `find_band` runs once; its masks are passed to the floor and the flaws, so the values always equal those of the check scripts. The script also runs the always-on check (Section 3.5.1): each recording's noise shape is compared with the median of the others inside ±14 MHz. When a recording is flagged, its floor is worked out again, and the uncorrected values are kept next to the corrected ones under their own names.

```
python ../scripts/measure_recordings.py --catalog corpus_catalog.csv --out ../configs/realism/measured
```

The pipeline reads these files through its `receiver_flaws_dir` setting. The files are committed, so a build uses the same measured values on every computer.

### 5.7.5 Receiver Flaws: the Mirror Borrow and its Checks (A4, Member 1's parts)

The borrow of Section 3.5.5 is one small function in `realism/receiver.py`:

```
MIRROR_BORROW = {"AIR_0010_00": "AIR_0010_01"}
with_borrowed_mirror(meas, name, load)
```

It is called in `assembly.run_batch` right after the measurement files are loaded. It borrows only when the recording is in the table and both its own `q_gain` and `iq_phase_deg` are `null`. The donor must be a recording of the same drone that has its own values. The result is a new copy with the donor's three mirror values and a mark, `mirror_borrowed_from`; the recording's own floor and filter shape are kept. Every other recording is passed on as the very same object. The loader of the measurement files was not changed, so every gate that reads the files directly still sees what was measured.

The two checks of A4 that Member 1 ran are scripts built on the validation toolkit (Section 5.10.1). `gate_a4_heldout.py` measures the mirror of 10,000 random-bit messages blind and compares it with the other recording of the same drone. `gate_a4_known_message.py` fits the real protocol messages before and after the step by least squares. Each writes its pass rules first (`--write-rules`), and the report later refuses to be written if the rules file has changed.

**In-band SNR.** The pipeline's SNR is measured over the receiver noise of the whole 60 MHz (team decision P1). `scripts/inband_snr.py` works out, from each recording's measurement file alone, how many dB must be added to get the SNR inside the message's own band (±2.025 MHz). It uses the share of the noise that falls inside that band, taken from the measured noise shape. For flat noise this would be +11.70 dB. Over the 12 recordings it is +11.28 to +12.70 dB, or +10.08 to +11.98 dB when the offset at 0 Hz is counted as interference. A 20 ppm frequency shift changes it by at most 0.004 dB. The script has no pass rule: it is validated by running it again.

## 5.9 Wi-Fi and Bluetooth Backgrounds (B6, Member 1's part)

### 5.9.1 The Burst Measurement

The measurement of Section 3.6.6 is `burst_statistics(iq, mask, fs, noise=None, bands=None)` in `realism/measure.py`. Its settings are constants with the prefix `BURST_`, for example:

- `BURST_NFFT = 256`: the fine picture of 4.3 µs by 0.23 MHz.
- `BURST_T_AVG = BURST_F_AVG = 4`, `BURST_F_STEP = 2`: coarse cells of 4 × 4 that overlap by half in frequency.
- `BURST_SEED_FA = 1e-7`: the false-alarm chance in pure noise that a cell must beat to start a burst.
- `BURST_DC_MHZ = 0.5`: the zone around 0 Hz that is not judged.

The thresholds that give these chances are calibrated once per picture size on seeded noise and kept in memory. The noise level per frequency comes from the quiet time of the recording itself. A busy WIFI recording can instead use the noise of its CLEAN twin, through `burst_noise_level`. A second function, `own_burst_levels`, lists the drone's own bursts in time order with their power over the floor; Member 2 asked for it for the B3 fading check.

`scripts/measure_bursts.py` runs the measurement on every recording of a catalog. For each recording it writes the table of bursts and its summary, with the activity share next to that of the CLEAN recording of the same drone and run. `scripts/gate_b6_bursts.py` is the known-truth check of Table 3.14. It plants Wi-Fi-like and Bluetooth-like bursts with the functions `planted_bursts` and `dc_wobble` in `realism/testsignals.py`, at known times and levels, and always uses new seeds.

## 5.10 Audit and Self-Check Runner (Member 1's part)

### 5.10.1 The Validation Toolkit and the Whole-Dataset Checks

**The toolkit.** `realism/gates.py` holds the statistics that every gate uses, so that no step judges itself with its own private rules:

- `block_bootstrap` gives 95 % intervals over blocks of values, so that values close in time are not counted as independent.
- `real_vs_real_margin` works out the V3 margin from two real recordings.
- `held_out_check` and `leave_one_out` run V2.
- `equivalent` passes only if the whole interval of the difference lies inside the margin.
- `calibrate` checks the toolkit itself: real-vs-real must pass, white noise must fail, and a copy with a known shift must fail.

The rules are handled by two functions. `write_pass_rules` writes the rules and their SHA-256 fingerprint to the report file before the run. `write_gate_report` refuses to write a report if the rules in the file differ from those of the run. So a rule cannot be changed after the results are seen without it showing in the commit history.

**The whole-dataset checks.** `check_whole_dataset.py` (v1) builds the dataset with the real pipeline through its `on_pair` hook. It writes no example files and checks the streams the pipeline holds, pair by pair. Algorithm 5.3 gives one run.

**Algorithm 5.3: One run of the whole-dataset checks.**

1. Write the pass rules and commit them (`--write-rules`).
2. For every pair, build the streams: the final stream, and the same examples with every message multiplied by 0 (the "invisible messages" build), with the same positions and labels.
3. Cut each stream into the dataset's 5 ms examples and compute their features in 10 µs blocks: the mean power and its 10th, 50th and 90th percentiles, their distance to the measured floor, the spread, the share of loud blocks, the kurtosis of I and Q, the offset at 0 Hz, a mirror measure at 0.6–2.2 MHz, and the power in 16 frequency bands. W3 (Member 2's check) instead uses the share of samples off recording A's 12-bit code grid and on its empty codes.
4. Train a gradient-boosted classifier (scikit-learn [23], 150 rounds, learning rate 0.1) in 5 folds split by pair, and score every example with the fold that did not see it.
5. Give the AUC a 95 % interval from 1,000 bootstrap rounds over pairs, and the margin $\delta$ from 100 runs with shuffled labels (Equation 3.20).
6. Judge each check and control by its rule, and write the report with the evidence file.

v2 (`check_whole_dataset_v2.py`) holds the rules written after v1's diagnosis (Section 3.7.3); it imports the v1 code instead of copying it, so both versions measure in the same way. v3 (`check_whole_dataset_v3.py`) runs the same checks with the same rules on a dataset built by `build_final.py`, in three steps:

1. It reads the configuration from the build's own `metadata.json` and the catalog from the build's own files, so it cannot use settings that differ from the build.
2. It stops before judging anything if its examples differ from the build's `labels.csv`.
3. It measures V4a on the same pairs rebuilt at 20 dB with the channel layers off.

`diagnose_w1.py` and `diagnose_w2b.py` are the two diagnoses of Section 3.7.3. They are run only after a failure, and their results are reported as found after the fact.

**The W2b fix.** The cause found by `diagnose_w2b.py` was fixed in `traffic.py` with one new setting, `gap_start`. When a burst blocks a message, the message moves to a later gap. With `"first"`, the old behaviour and still the default, it starts at the beginning of that gap, 0.1 ms after the burst ends. With `"random"`, it starts at a random point in the gap where it still fits, within the same waiting limit. `Config` rejects any other value. `build_final.py` uses `"random"`, so the final dataset uses it. The default stays `"first"`, so older builds can still be rebuilt exactly. Nine tests check both settings, and the full suite of 1,359 tests passed after the change.

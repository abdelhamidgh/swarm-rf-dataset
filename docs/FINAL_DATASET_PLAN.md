# Final dataset plan (v1)

Simulated drone-swarm RF dataset: real DroneDetect single-drone recordings, two drones taking TDMA turns, and synthetic
drone-to-drone messages inserted in the gaps, with the Phase A realism steps and the Phase B environment layers.

## 1. What the dataset is for
- **Task:** for each 5 ms example, is a drone-to-drone message present? (yes / no). Labels also give the number of
  messages, their types and links, SNR, distance, shadowing, fading, scenario and overlap with drone bursts.
- **Use:** train and test detection models; study how detection depends on SNR and environment.
- **Not for:** claims about real over-the-air swarm captures (it is simulated, stated in the data card).

## 2. Data in
| Set | Files | Measured already? | Use |
|---|---|---|---|
| **Core: 12 CLEAN flying** | AIR_0010_00/01, DIS_0010_00/01, INS_0010_02/03, MA1_0010_00/01, MAV_0010_00/01, MIN_0010_00/01 | yes (`configs/realism/measured`, `converter`) | backgrounds of every version |
| **Extra: 12 new CLEAN flying** | AIR_0010_02/03, INS_0010_04, MA1_0010_02/03/04, MAV_0010_02/03/04, MIN_0010_02/03/04 | yes (`configs/realism/new_recordings`) | more test pairs (see 4) |
| Hard test (done) | 21 BLUE / BOTH sample files | measured in `~/swarm_task1/test_sample` | robustness test only |
| B6 (later) | BLUE / WIFI / BOTH | Milhem's #64 | version 2 |

Left out (rules from A6 / B3): INS_0010_02/03 duplicates in the new set, clipped files (AIR_0010_04, DIS_0010_02/04),
DIS_0010_03 (gain step). No Disco in the extra set.

## 3. Versions
| Version | Phase B layers | Why |
|---|---|---|
| **base** | none (Phase A only) | reference: what Phase B adds |
| **countryside** | B1 RMa, B2 RMa, B3 K 15 dB, B4 10 ns, B8 | main training set |
| **city** | B1 UMa, B2 UMa, B3 K 10 dB, B4 30 ns, B8 | harder environment |
| **open_field** | B1 two-ray, B2 2.8 dB, B8 | ground reflection only |

Same seed and same pairs in every version, so the versions differ only by the layers.

Fixed settings (all versions): `background_mode: one_real`, `snr_mode: floor`, `msg_snr_db: 20` (at the 100 m reference
drone), receiver flaws on, `adc_bits: 12` with A's converter, `freq_shift_ppm: 20`, `traffic_mode: simulated`
(about 13 messages/s), `example_ms: 5`, 60 MS/s. Extra noise (B5) off in v1 (no preset uses it).

## 4. Splits (the important part)
- Split **by recording**, never by example: no recording is in two splits.
- With the 12 core files only, the default split gives 8 / 2 / 2 recordings and **only 1 val and 1 test pair** (400
  examples, about 25 with a message): too small to trust.
- **Fix:** (a) report the **leave-pair-out cross-check** over all pairs (already in `validation_report.md`: each pair
  tested once by a model trained on pairs sharing no recording), and (b) use the 12 extra files as an
  **extra test set** (new recordings, never used for training).
- Pairs: each recording in at most 3 pairs, different drone models only.

## 5. Size and disk
- One example = 300,000 complex64 samples = 2.4 MB; one pair = 400 examples = about 0.96 GB.
- Core: up to 28 pairs → about 11,000 examples, **about 27 GB per version** (4 versions about 108 GB).
- **Needed: an external drive of 256 GB**, or build one version at a time, train, then delete it.
- About 6% of examples hold a message (realistic traffic). Stated as a limit; the model uses class weights.

## 6. Steps
All of steps 2-7 in one command: `python scripts/build_final.py --raw <folder with the .dat files> --out <output folder>`
(tested 29 Dec on 6 Wi-Fi files, `--condition wifi`: 2 versions, labels and audit PASS, 10 min).

| # | Step | Command / script | Time |
|---|---|---|---|
| 1 | Download the 24 CLEAN files | OneDrive → CLEAN-FLY | you |
| 2 | Check each file: size, SHA-256, 12-bit grid | `scripts/gate_a0.py` | 10 min |
| 3 | Condition (Stage 1) | `condition_file` per file | 15 min |
| 4 | Catalog with the committed measurement and converter files | `write_catalog` | 1 min |
| 5 | Build the 4 versions (one seed, one commit of `phaseB`) | `run_batch` via build script | 1 h |
| 6 | Save `metadata.json` with commit, seed, config, file hashes | build script | — |
| 7 | Validate (section 7) | | 30 min |
| 8 | Data card and limits | `DATA_CARD.md` | 30 min |

## 7. Validation of the final data
| Check | Pass rule |
|---|---|
| Tests | `pytest -q` all pass on the build commit |
| Audit | `scripts/check_clean_dataset.py` PASS |
| Labels | no missing values; message count and types match `insertion_log.csv` |
| SNR | logged SNR = msg_snr_db + distance + shadowing + fading, per message |
| 12-bit grid | every sample on recording A's codes (A6) |
| Learnability | built-in simple model above chance but not near 100% |
| Shortcut checks | Maali's whole-dataset checks (#49): no hidden clue gives the label away |
| Reproducible | rebuild one pair from the saved config + seed → identical SHA-256 |

## 8. Model
| Step | What |
|---|---|
| Input | log-magnitude spectrogram per example (STFT, e.g. 256-point, 60 MHz band) |
| Baseline | the built-in simple model |
| Model | small 2D CNN (3-4 conv blocks), class-weighted loss, early stopping on val |
| Metrics | balanced accuracy, ROC AUC, PR AUC on test; always with the number of examples |
| Analysis | detection vs SNR (per 2 dB bin), per version, per message type, per drone pair |
| Robustness | the same model on the extra CLEAN test set and on the BLUE / BOTH sample (5,964 examples) |

## 9. Limits to state
- Simulated swarm from single-drone recordings; one receiver; 2.4 GHz only.
- About 6% positive examples; few test pairs with 12 recordings (hence the cross-check and extra test set).
- B6 (Wi-Fi / Bluetooth backgrounds) not in v1. A6 re-snap: B's noise up to +0.5 dB too high on some pairs.
- Some steps merged before their validator's full rerun (B1, B2, B8, B5): to be rerun on the final data.

## 10. Timeline
| Day | Work |
|---|---|
| 1 | download, check, condition, build 4 versions |
| 2 | validation, data card |
| 3 | spectrograms, baseline, CNN, results |

# Detection model (work in progress)

Goal: a binary detector for "is a drone-to-drone message present in this 5 ms example?" (label `interdrone_present`), trained on the swarmrf dataset and split by recording. The full task and rules are in `MODEL_AGENT_PROMPT.md`; the dataset plan is in `docs/FINAL_DATASET_PLAN.md`.

## State (29 Dec 2026)
- **Done: data exploration on the test builds**, using the train and val splits only (the test split was not read). The look-alike check is next.
- **Not done yet:** the model, the training script (`scripts/train_model.py`), and the results on the final dataset.

## What the exploration found (`eda/`)
- The message is clearly visible in the spectrogram: a small block at the band centre, 18–32 dB above the quiet level (median per set). At 128×128 it is about 6 × 9 pixels.
- Bluetooth backgrounds contain look-alike bursts in the same place, brighter than the message.
- A simple "energy in the middle" check, on train and val, so not a test result:

| Set | ROC AUC | Examples | With a message |
|---|---|---|---|
| Bluetooth + both, countryside (15 pairs) | 0.68 | 1,000 | 316 |
| Bluetooth, B6 subset (3 pairs) | 0.68 | 500 | 50 |
| Wi-Fi, base (3 pairs) | 0.96 | 500 | 51 |
| Wi-Fi, countryside (3 pairs) | 0.81 | 500 | 51 |

- The Wi-Fi sets are about 10 dB quieter than the Bluetooth sets, so normalise each example before testing across backgrounds.
- **Caution:** messages always sit at the band centre (±50 kHz), so position alone carries signal. A run with random frequency shifts in training is planned, to check the model learns the message rather than its position.

## Files
- `eda/signal_look.py`: the exploration script.
- `eda/signal_summary.json` and `eda/signal_scores.csv`: its numbers.
- `eda/spectrogram_examples.png`, `eda/zoom_resolution.png` and `eda/reference_detectors.png`: the plots.
- `eda/*_quick.*`: a first, smaller run.
- `notes/ml-coding-artifacts.md`: the working notes of the session (decisions and log).

The test builds themselves are not in the repo (2.7–14 GB each). They are rebuilt with `scripts/build_final.py`.

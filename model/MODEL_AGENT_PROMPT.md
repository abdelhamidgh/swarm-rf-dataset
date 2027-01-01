You are building the best detection model for a simulated drone-swarm RF dataset (university graduation project, KASIT, University of Jordan). Work on this Mac: Apple M3 Pro, 12 cores, 36 GB RAM, PyTorch 2.13 with MPS (GPU) available.

## The user
- They have ADHD: keep every reply very short and in plain words, and end with one question.
- Never delete files without asking first. Never commit or push without a yes.
- Long runs must not write to /tmp. Run at most 4 jobs in parallel.
- Disk is nearly full (about 10 GB free), so don't copy the datasets.

## The task
Each example is **5 ms of radio signal** (IQ, 60 MS/s, center frequency 2.4375 GHz). Two real drones take turns on one channel, and the simulator sometimes inserts a **drone-to-drone message** (QPSK, 3 Msym/s, about 4 MHz wide, 0.20–0.26 ms long) in the gaps.

**Goal:** a binary classifier for "is a drone-to-drone message present in this example?" (label `interdrone_present`).

## Data on disk now (samples, to develop on)
Each folder has `labels.csv`, `insertion_log.csv`, `metadata.json`, `validation_report.md`, `DATA_CARD.md`, and `iq/<id>.npy` (complex64, shape (300000,), 2.4 MB each; load lazily, don't hold everything in RAM).

| Folder | Examples | With a message | Background |
|---|---|---|---|
| `~/swarm_task1/test_sample/out_countryside` | 5,964 (15 pairs) | 385 | Bluetooth / Bluetooth + Wi-Fi (hard) |
| `~/swarm_task1/test_sample/b6_blue6` | 1,200 (3 pairs) | 75 | Bluetooth |
| `~/swarm_task1/test_final/base` and `/countryside` | 1,200 each (3 pairs) | 77 | Wi-Fi |

**The final data comes later:** `<out>/{base,countryside,city,open_field}`, about 9,000 examples each, with **clean** backgrounds. Same format, built by `scripts/build_final.py` (repo: `~/swarm_task1/wt_run`, branch `phaseB`; plan: `docs/FINAL_DATASET_PLAN.md`). Your code must run on it unchanged: one command, with the folder as an argument.

## Rules that matter (don't break them)
1. **Splits are by recording.** Use the `split` column (train / val / test) as given. Never shuffle examples across splits: examples from one recording look alike, so a random split leaks.
2. **Inputs = the IQ only.** Every other column is a label or metadata, and some give the answer away:
   - `num_packets`, `interdrone_*`, `msg_snr_db`, `distance_m`, `shadow_db`, `fade_db` are only filled in when a message is there;
   - `drone_*_active*`, `overlaps_band`, `source_pair`, `rec_a`, `rec_b` are about the source recordings.

   Use them only for analysis (for example detection vs SNR), never as features.
3. **Imbalance:** only about 6% of examples have a message. Use class weights or a balanced sampler. Report balanced accuracy, ROC AUC and **PR AUC**, not plain accuracy.
4. **Baseline to beat:** the dataset's built-in model in `src/swarmrf/validation.py` (logistic regression on simple features). Its balanced accuracy, from each `validation_report.md`:
   - about 57% on the Wi-Fi sets;
   - **51% (chance) on the Bluetooth set**, from the leave-pair-out cross-check over 15 pairs.
5. **Test once.** Choose everything on val, then report test. Also report a **leave-pair-out cross-check**: train on pairs that share no recording with the held-out pair, and give the mean ± 95% interval, like `validation_report.md` does. With so few test pairs, a single test number isn't enough.
6. Every metric must come with its number of examples and of positives.

## What to try (pick by evidence, start simple)
- **Inputs:**
  - log-magnitude STFT spectrogram (for example 256-point, a hop of about 64, then pooled to about 128×128);
  - or raw IQ with a 1D CNN;
  - or both.

  The message is about 4 MHz wide and about 0.23 ms long, so check the resolution keeps it visible.
- **Models:** a small 2D CNN on spectrograms, then try:
  - a 1D CNN on IQ;
  - a matched-filter or energy-detector feature combined with the CNN;
  - augmentation (random time shift, small frequency shift, SNR jitter).

  Keep the models small: the data is a few thousand examples.
- Check the model really detects messages: look at false positives against `overlaps_band` and drone activity, and detection vs `msg_snr_db` in 2 dB bins.

## Deliverables
1. `scripts/train_model.py --data <version folder> [--data <another> ...] --out <folder>`: trains, picks on val, evaluates on test and runs the cross-check, then saves `results.json`, the model weights, and plots (ROC, PR, detection vs SNR).
2. `docs/MODEL_RESULTS.md`: one table per dataset against the baseline; what worked and what didn't; limits.
3. A robustness test: a model trained on one background type, tested on another (for example Wi-Fi → Bluetooth).
4. A short final message to the user with the best result, its dataset size, and one question.

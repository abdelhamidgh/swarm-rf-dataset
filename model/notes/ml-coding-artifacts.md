# ML Coding Artifacts — drone-to-drone message detector (swarm RF, KASIT graduation project)
<!-- task_id: 75b408 -->

## Phase tracker
- [x] format choice (.py — set by the user's task file: deliverable is `scripts/train_model.py`)
- [x] env (existing Python 3.14.6 + torch 2.13.0 MPS, named in the user's task file; no venv created, nothing installed; 6 entry-points OK)
- [ ] data exploration (label-level pass and signal-level pass both done 2026-12-29; findings shown to the user; box flips when the user answers "more checks or go on")
- [ ] approach (EDA-informed; user names the model / framework after EDA)
- [ ] grounding (single pass — papers + libs + pitfalls + objections, after approach)
- [ ] coder (writes code + post-write pitfall scan)
- [ ] diagnosis  (on demand)
- [ ] hpo  (on demand)

(Internal — agent reads this at every phase boundary to know what's done /
skipped / pending. Do NOT echo this block in user-facing replies. Mark
`[x]` when complete or `[~] skipped` if user explicitly skipped.)

## Working directory
- Project dir: `~/swarm_task1`
- Repo for the deliverables: `~/swarm_task1/wt_run` (git worktree).
  **Checked-out branch is `final-pipeline`, not `phaseB` as the task file says.**
  `scripts/build_final.py` exists only on `final-pipeline` (71 commits ahead of `phaseB`).
  Told the user on 2026-12-29; work stays on `final-pipeline`, no commit, no push.
- Task file (the spec): `~/swarm_task1/MODEL_AGENT_PROMPT.md`
- Folder for run outputs, plots, scratch scripts: `~/swarm_task1/model_runs/` (outside the git repo).
  Created 2026-12-29 after the user's "start"; so far the user has approved only `model_runs/eda/` (plots, under 10 MB).
- Python: `~/.local/share/mise/installs/python/latest/bin/python3`

## Session log

### 12:05:32 (2026-12-29) AGENT — session start
- Read `MODEL_AGENT_PROMPT.md` in full. User rules taken from it: very short plain replies ending
  with ONE question; never delete files without asking; never commit or push without a yes;
  long runs must not write to /tmp; at most 4 parallel jobs; do not copy the datasets (disk ~11 GB free).
- No sibling-agent artifacts for this task (`.science-copilot/context/tasks/75b408/` held only `tmp/`).
- Persistent-memory search returned nothing about this project.

### 12:05:32 RUN — env check (no install)
- Interpreter: `~/.local/share/mise/installs/python/latest/bin/python3` → Python 3.14.6
- Entry-points: numpy==2.4.6 OK, pandas==3.0.5 OK, matplotlib==3.11.1 OK, scipy==1.18.0 OK,
  scikit-learn==1.9.0 OK, torch==2.13.0 OK (all resolve to site-packages)
- Also present: pyarrow==25.0.0, pyyaml==6.0.3, torchaudio==2.11.0. Missing: seaborn (not needed, not installed).
- Device: `torch.backends.mps.is_available() == True`; conv2d forward+backward on MPS OK;
  complex64 `torch.stft` (n_fft 256, hop 64) on MPS OK → output (256, 4684) for 300,000 samples.
- `torch.get_num_threads()` = 6.
- **Import trap:** `import swarmrf` in this interpreter resolves to `~/swarm-rf-dataset/src/swarmrf`
  (a different worktree, branch `member3/b2-shadowing`), NOT `wt_run/src`. The training script must not
  import `swarmrf` implicitly; if it needs it, put `wt_run/src` first on `sys.path`.
- `science-copilot task context` is not a valid subcommand in the installed CLI (choices: init, spawn, retrieve).

### 12:05:32 RUN — label-level look (CSV files only, no IQ read)
See **EDA findings**.

### 12:06:36 AGENT — reply to the user
Reported: env ready, 3 findings (baseline numbers, cross-folder leak, branch). Proposed the signal look:
"Read about 2,500 examples. Nothing is copied. About 5 minutes. A few plots (under 10 MB) go in a new folder,
`~/swarm_task1/model_runs/eda/`. OK to start?"

### 12:09 USER
"start" (approves the signal look only).

### 12:09–12:15 RUN — signal-level look
- Peeked at 4 train examples (2 folders) to learn the scale; read `synthesis.py`, `traffic.py`, `protocol/messages.py`
  for the waveform: bits → QPSK → RRC (β 0.35, 20 samples per symbol), unit power, no extra framing in the waveform
  beyond the protocol's own 13-chip Barker preamble (26 bits = 13 symbols = 260 samples at the start of each packet).
- Wrote `model_runs/eda/signal_look.py`; quick check with `--limit 24` (96 examples, 0.4 s), then the full run:
  `cd ~/swarm_task1/model_runs/eda && python3 signal_look.py > signal_look.log` → exit 0, 2,500 examples, 9.0 s, 4 threads.
- One fix between the quick check and the full run: STFT power is divided by the window energy so every dB value is
  power per sample (before the fix the STFT values were 19.8 dB higher than the sample power).
- Outputs in `model_runs/eda/` (3.7 MB in total): `spectrogram_examples.png`, `zoom_resolution.png`,
  `reference_detectors.png`, `signal_scores.csv`, `signal_summary.json`, `signal_look.log`, plus the quick-check
  leftovers `signal_scores_quick.csv` and `signal_summary_quick.json` (35 KB; not deleted, the user's rule is to ask first).
- The test split was not read: `signal_scores.csv` has 0 rows with split = test (asserted in the script too).

### 12:19:06 AGENT — reply to the user
Posted the signal-level findings and asked ONE question: measure how the look-alike bursts differ from the message,
or move on to choosing the model.

## Grounding findings
_No literature reviewed yet._

## EDA findings

### Label-level pass (2026-12-29, from `labels.csv`, `insertion_log.csv`, `metadata.json`, `validation_report.md`, catalogs)

Counts match the task file's table. `iq/` file count equals the label row count in every folder; ids are unique.

| Folder | Background (catalog `condition`) | Rows | Positives | Partial | Pairs | train n/pos | val n/pos | test n/pos |
|---|---|---|---|---|---|---|---|---|
| `test_sample/out_countryside` | Bluetooth (`0110`) + Bluetooth+Wi-Fi (`1110`) | 5,964 | 385 (6.5%) | 7 | 15 | 3,600 / 238 | 1,164 / 78 | 1,200 / 69 |
| `test_sample/b6_blue6` | Bluetooth (`0110`) | 1,200 | 75 (6.2%) | 2 | 3 | 400 / 25 | 400 / 25 | 400 / 25 |
| `test_final/base` | Wi-Fi (`1010`) | 1,200 | 77 (6.4%) | 0 | 3 | 400 / 24 | 400 / 27 | 400 / 26 |
| `test_final/countryside` | Wi-Fi (`1010`) | 1,200 | 77 (6.4%) | 0 | 3 | 400 / 24 | 400 / 27 | 400 / 26 |

- **Splits are by recording in every folder:** no recording name appears in two splits (checked `rec_a`/`rec_b` per split).
- **Message SNR (`msg_snr_db`, positives with one packet):**
  - `out_countryside`: n=371, min 2.1, p10 6.8, median 15.1, p90 24.1, max 42.7 dB
  - `b6_blue6`: n=74, min 2.8, p10 4.4, median 10.6, p90 21.0, max 41.0 dB
  - `test_final/base`: n=74, all exactly 20.0 dB (fixed SNR)
  - `test_final/countryside`: n=74, min −3.1, p10 −1.2, median 9.4, p90 16.8, max 32.4 dB
  - `msg_snr_db` is not a number for positives with 2–3 packets (14 / 1 / 3 / 3 rows); take per-packet SNR from `insertion_log.csv` for those.
- **Message shape (insertion_log):** length 0.203–0.256 ms (median 0.227 ms = 13,620 samples); `freq_shift_hz` within about ±46 kHz,
  so the message always sits at the centre of the band (0 Hz baseband). Config: QPSK, `sps` 20 (3 Msym/s), RRC roll-off 0.35.
  Types: POSITION_REPORT is the most common, then BEACON; ACK / TASK_ASSIGN / COLLISION_WARNING are rare.
- `num_packets` among positives is almost always 1 (371 of 385 in `out_countryside`).
- `overlaps_band` is True in only 3 / 0 / 1 / 1 rows, so it cannot support a false-positive breakdown by itself.
- `num_drones_active`: mostly 2 (e.g. 4,765 of 5,964 in `out_countryside`); 0 in 55 / 9 / 72 / 72 rows.
- `test_final/base` and `test_final/countryside` use the **same 6 recordings, same 3 pairs, same split**; only the message power model differs.

### Baseline numbers actually in the files (balanced accuracy of the built-in logistic regression)

| Folder | Cross-check mean ± 95% t-interval (pairs) | val (n / pos) | test (n / pos) |
|---|---|---|---|
| `test_sample/out_countryside` | 50.9% ± 2.3% (15) | 48.7% (1,161 / 78) | 49.3% (1,199 / 69) |
| `test_sample/b6_blue6` | 48.6% ± 10.8% (3) | 48.7% (400 / 25) | 49.9% (399 / 25) |
| `test_final/base` | 56.0% ± 12.4% (3) | 47.4% (400 / 27) | 48.7% (400 / 26) |
| `test_final/countryside` | 51.6% ± 7.7% (3) | 45.6% (400 / 27) | 48.8% (400 / 26) |

- **Differs from the task file**, which says "about 57% on the Wi-Fi sets". The reports give 56.0% for `base` and 51.6% for
  `countryside` (cross-check), and 48.7–48.8% on the test split. `MODEL_RESULTS.md` must use the file numbers.
- The baseline drops `interdrone_partial` rows before scoring (`validation.py` → `keep = ~df["interdrone_partial"]`).
  To compare like with like, the new model's scoring should drop them too.
- Baseline features (`validation.py::_features`): mean power in dB, power std, spectral flatness of a 256-point Welch
  spectrum, share of samples above 3× the median power, peak-to-average power. Model: StandardScaler + LogisticRegression(class_weight="balanced").

### Flags for the coder
1. **Cross-folder leak between the two Bluetooth sets.** `b6_blue6` (catalog `catalog_blue6.csv`) is built from six
   `*_0110_00` source files that are also in `out_countryside`'s catalog (`catalog.csv`). Recording ids are
   `<model>#<k>` = k-th catalog row of that model (`assembly.recording_ids`), or plain `<model>` when it appears once,
   so the SAME source file has DIFFERENT names in the two folders, and 5 of the 6 are in different splits:
   | Source file | `out_countryside` name → split | `b6_blue6` name → split |
   |---|---|---|
   | AIR_0110_00 | DJI_Air_2S#1 → test | DJI_Air_2S → train |
   | DIS_0110_00 | Parrot_Disco#1 → train | Parrot_Disco → val |
   | INS_0110_00 | DJI_Inspire_2#1 → train | DJI_Inspire_2 → val |
   | MIN_0110_00 | DJI_Mavic_Mini#1 → train | DJI_Mavic_Mini → train |
   | MA1_0110_00 | DJI_Mavic_Pro#1 → val | DJI_Mavic_Pro → test |
   | MAV_0110_00 | DJI_Mavic_2#1 → val | DJI_Mavic_2 → test |
   Training on both folders with each folder's own `split` column would put one recording in train and test.
   The label files alone cannot reveal this (names differ, `metadata.json` has no source file names).
   → Do not train on these two folders together. The script should refuse folders whose recording→split maps disagree,
   and read `../catalog*.csv` when present to check source files.
2. Wi-Fi sets vs Bluetooth sets share no source file (`*_1010_*` vs `*_0110_*` / `*_1110_*`), so Wi-Fi → Bluetooth is a clean robustness test.
3. Test sets are small: 69 positives (`out_countryside`), 25–26 on the three small sets. One missed message moves recall by about 4 points on the small sets.
4. `swarmrf` import trap (see Session log).

### Signal-level pass (2026-12-29, `model_runs/eda/signal_look.py`, train + val rows only, test split not read)

Sample: every non-partial train + val positive, plus random train + val negatives (seed 0), 4 worker threads.
Units: dB of power per sample (|x|², ADC full scale 1.0). "Quiet level" = 10th percentile over time of the STFT frame power
(256-point Hann STFT, hop 64, averaged over all 256 bins). All numbers below are stdout of the run (`signal_look.log`,
`signal_summary.json`) or computed from `signal_scores.csv`.

**IQ baseline (dtype, shape, finite, scale)**

| Dataset | Read n / pos (splits) | dtype, length, finite | Mean power dB p10 / p50 / p90 | Quiet level dB p10 / p50 / p90 | max abs(x): p50 / max | Share of time 10 dB above quiet: p10 / p50 / p90 |
|---|---|---|---|---|---|---|
| `out_countryside` | 1,000 / 316 (train 746/238, val 254/78) | complex64, 300000, all finite | −6.1 / 3.3 / 11.2 | −24.8 / −21.4 / −9.6 | 7.7 / 82.8 | 0.12 / 0.30 / 0.56 |
| `b6_blue6` | 500 / 50 (train 245/25, val 255/25) | complex64, 300000, all finite | −6.4 / 1.1 / 5.7 | −24.6 / −22.0 / −21.6 | 6.9 / 97.5 | 0.09 / 0.28 / 0.52 |
| `test_final/base` | 500 / 51 (train 253/24, val 247/27) | complex64, 300000, all finite | −20.1 / −4.9 / 5.0 | −34.8 / −32.2 / −30.3 | 5.4 / 16.6 | 0.03 / 0.39 / 0.81 |
| `test_final/countryside` | 500 / 51 (train 246/24, val 254/27) | complex64, 300000, all finite | −18.5 / −4.5 / 5.0 | −34.8 / −32.1 / −28.7 | 5.6 / 16.6 | 0.04 / 0.36 / 0.80 |

**Where the logged message sits and how far it stands out** (positives only; description, never a model input)

| Dataset | Packets measured | Centre band (abs f ≤ 2 MHz) power inside the packet, over that band's own 10th-percentile level, dB p10 / p50 / p90 | Median of (that − logged `msg_snr_db`) | Packets where the band next to it (2.6–5 MHz) is > 3 dB above its own quiet level |
|---|---|---|---|---|
| `out_countryside` | 316 of 316 | 19.9 / 27.9 / 35.5 | +13.2 dB | 8.2% |
| `b6_blue6` | 50 of 50 | 18.5 / 23.0 / 34.9 | +13.4 dB | 4.0% |
| `test_final/base` | 51 of 51 | 28.3 / 31.7 / 33.2 | +11.7 dB | 47.1% |
| `test_final/countryside` | 51 of 51 | 8.4 / 18.4 / 23.0 | +11.5 dB | 47.1% |

- The +11.5 to +13.4 dB offset is consistent with the logged SNR being set against the floor power of the whole 60 MHz
  (`realism/chain.py` lines 71–82: message power = `floor_power` × 10^(snr/10)), while the message occupies about 4 MHz
  (10·log10(60 / 4.05) = 11.7 dB). Not verified further than reading those lines.
- Every positive read had at least one packet in `insertion_log.csv` (0 positives without a logged packet).

**Three fixed reference detectors** (hand-set, nothing trained; train + val; NOT a test result).
`energy` = rise of the centre-band energy over its own median; `contrast` = centre band against the 2.6–5 MHz band next to it;
`symrate` = strength of the 3 MHz symbol-rate line in the squared envelope of the low-passed signal. Each is averaged over one
packet length (0.227 ms) and the maximum over the example is the score. PR AUC is re-weighted to the true train + val prevalence.

| Dataset (n / positives; prevalence) | `energy` ROC AUC / PR AUC | `contrast` ROC AUC / PR AUC | `symrate` ROC AUC / PR AUC | Negatives whose `contrast` score is above the median positive's |
|---|---|---|---|---|
| `out_countryside` (1,000 / 316; 6.64%) | 0.520 / 0.070 | 0.681 / 0.123 | 0.518 / 0.074 | 33.9% of 684 |
| `b6_blue6` (500 / 50; 6.26%) | 0.555 / 0.074 | 0.681 / 0.102 | 0.551 / 0.068 | 31.3% of 450 |
| `test_final/base` (500 / 51; 6.38%) | 0.609 / 0.079 | 0.962 / 0.446 | 0.488 / 0.064 | 2.7% of 449 |
| `test_final/countryside` (500 / 51; 6.38%) | 0.562 / 0.073 | 0.812 / 0.219 | 0.476 / 0.061 | 6.5% of 449 |

`contrast`, share of messages found at a threshold that gives 5% false alarms on the sampled negatives, by logged SNR:
- `out_countryside`: below 5 dB 0.067 (n=15); 5–10 dB 0.000 (n=70); 10–15 dB 0.013 (n=77); 15–20 dB 0.041 (n=97); 20 dB and above 0.754 (n=57); all 0.155 (n=316)
- `b6_blue6`: all 0.080 (n=50); 20 dB and above 0.231 (n=13)
- `test_final/base`: 0.804 (n=51, all at 20 dB)
- `test_final/countryside`: all 0.098 (n=51); 20 dB and above 0.750 (n=4)

**What the plots show** (16 whole examples in `spectrogram_examples.png`, 4 zooms in `zoom_resolution.png`)
- In all four sets the message is a block about 4 MHz tall and about 0.23 ms long at 0 Hz.
- Pooled to 128 × 128 (39 µs and 469 kHz per pixel) it is about 6 time pixels × 9 frequency pixels: still visible, fine texture gone.
- Bluetooth sets (`out_countryside`, `b6_blue6`): other short bursts sit at the same centre frequency, about 4–5 MHz tall,
  about 0.08–0.2 ms long, brighter than the message. They are in examples with and without a message. Their source
  (drone link or interference) is not determined. Seen by eye in the plotted examples only; the 34% / 31% overlap
  numbers above are the only measurement so far.
- Wi-Fi sets (`test_final/*`): a thin line at 0 Hz (inside the message band), a wide raised band from about −18 to +18 MHz
  that switches on and off, and one long narrow burst at the centre in the plotted no-message example.

**Speed**
- 2,500 examples in 9.0 s with 4 threads = 277 examples/s (read 1.8 ms; numpy STFT + the three detectors 12.6 ms per example).
- `torch.stft` (256 / 64), batch of 16: 2.46 ms per example on CPU, 0.83 ms per example on MPS.
- At 277 examples/s the 9,564 examples on disk take about 35 s to turn into spectrograms.
- A 128 × 128 float16 picture is 32 KB: 0.31 GB for 9,564 examples, 1.15 GB for 36,000.

**Flags for the coder (added by the signal-level pass)**
5. Look-alike bursts at the centre on the Bluetooth sets: a third of the no-message examples score as high as a typical
   message on the centre-band contrast. Anything that takes a maximum of energy over the example carries little signal there.
6. Time detail: at 128 time pixels the message is about 6 pixels long and a 0.08 ms burst about 2.
7. Level differs by about 10 dB between backgrounds (quiet level −21 / −22 dB on the Bluetooth sets, −32 dB on the Wi-Fi sets;
   max abs(x) up to 97.5 against 16.6). Relevant to input scaling and to the Wi-Fi → Bluetooth test.
8. The message is always at the centre (within ±46 kHz, ±2.03 MHz wide); the other 52 MHz of the band never holds it.
9. A thin line at 0 Hz sits inside the message band on the Wi-Fi sets.
10. Logged SNR understates how far the message stands out in its own band by about 12–13 dB.
11. The `symrate` score as built (maximum over the example) is at chance (ROC AUC 0.48–0.55).
12. Speed allows spectrograms on the fly; a feature cache on disk is optional (sizes above).

## Locked design decisions
- `output_format: py` — from the task file (deliverable `scripts/train_model.py --data <folder> [--data ...] --out <folder>`).
- `env: existing interpreter` — `~/.local/share/mise/installs/python/latest/bin/python3` (Python 3.14.6, torch 2.13.0, MPS). From the task file ("PyTorch 2.13 with MPS available"); no venv, no installs (disk ~11 GB free).
- `eda_backend: local` — from the task file ("Work on this Mac").
- `training_backend: local` — from the task file ("Work on this Mac", MPS).
- `target: interdrone_present` (binary) — from the task file.
- `inputs: IQ only` — from the task file; every other column is label/metadata, analysis only.
- `split: use the split column as given (by recording)` — from the task file.
- `metrics: balanced accuracy, ROC AUC, PR AUC, each with n and positives` — from the task file.
- `selection: choose everything on val, report test once; plus leave-pair-out cross-check with mean ± 95% interval` — from the task file.
- `imbalance: class weights or balanced sampler` — from the task file (which of the two is still open).
- `max_parallel_jobs: 4`, `no writes to /tmp`, `no dataset copies`, `no delete / commit / push without a yes` — from the task file.

## Required libraries
_No libraries identified yet._

## Trained models
_No models trained yet._

## HPO results
_No HPO runs yet._

## Open issues / flags
- Branch mismatch: task file says `phaseB`, worktree is on `final-pipeline` (reported to the user 2026-12-29).
- Baseline mismatch: task file says ~57% on the Wi-Fi sets; files say 56.0% and 51.6% (reported to the user 2026-12-29).
- Cross-folder leak between `out_countryside` and `b6_blue6` (reported to the user 2026-12-29).
- Look-alike bursts at the centre on the Bluetooth sets (reported to the user 2026-12-29); how they differ from the
  message (length, width, brightness) is not measured yet. Offered to the user as a follow-up check.
- Leftover quick-check files in `model_runs/eda/` (`signal_scores_quick.csv`, `signal_summary_quick.json`, 35 KB): ask before deleting.
- Open questions for later steps: where run outputs go (`~/swarm_task1/model_runs/` exists; only `eda/` approved so far),
  spectrogram input (whole band at 128 × 128 or centre crop with finer time steps), feature cache or on the fly,
  input scaling, class weights vs balanced sampler, training-plot library, all model hyperparameters.

## Code structure
Under `~/swarm_task1/` (nothing in the git repo `wt_run` has been touched):
- `model_runs/eda/signal_look.py` — read-only signal look on train + val: IQ baseline, where the logged packet sits,
  three fixed reference detectors, spectrogram plots, STFT timing. `--limit N` for a quick check; at most 4 threads.
- `model_runs/eda/signal_scores.csv` — one row per example read (2,500), scores and packet measurements.
- `model_runs/eda/signal_summary.json` — per-dataset summary and timing.
- `model_runs/eda/spectrogram_examples.png`, `zoom_resolution.png`, `reference_detectors.png` — the plots.
- `model_runs/eda/signal_look.log` — stdout of the full run.

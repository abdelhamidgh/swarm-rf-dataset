# 2026-12-16 — Uneven converter boxes off by default (review of PR 28, Member 1)

The review found that the cause of the real noise's amplitude shape is broader than "uneven
boxes near zero": the real receivers have **fixed missing codes across their whole range**
(counted in the raw files: e.g. codes 12 and 16 rarely used in Inspire 2, Mavic Pro and Mavic 2,
repeating up to 100-700 codes out). The "value at zero used about 1%" is one of them, sitting
next to the recording's mean. The local boxes cannot copy that (they cover +-8 steps and
stretch with the noise level, while the real codes stay fixed), and they add a learnable clue:
with them, a message moves the noise floor around it.

Agreed split: the 12-bit rounding step (`realism.receiver.quantize`) owns all converter
behaviour, per recording in absolute codes; the noise model stays out of it.

1. **`fit_noise(..., boxes=False)` by default**: the default model is again the version-2
   behaviour (even boxes, `q_pre_gain` 1, no extra spectrum matching). The boxes stay as an
   experimental opt-in (`scripts/fit_noise_model.py --uneven-boxes`; it replaces
   `--no-uneven-boxes`), described as such in the docstrings, the fit report and the data card.
2. **Fair baselines**: a model fitted with boxes now keeps its spectrum from before the box
   correction (`info["psd_even"]`), and `noise_model.even_box_copy` makes the even-box version
   from it. `even_copy()` (diagnose_detection.py) and `without_new_parts()` (validate_noise.py)
   use it; they used the box-corrected spectrum, which left the "old" model 0.7-1.4 dB low in
   the quiet parts of the band. A box model saved before `psd_even` existed stops with a clear
   error ("refit without --uneven-boxes").
3. **A test for the shortcut** (`test_a_message_does_not_move_the_noise_floor`): on fake noise
   from a converter with a narrow and with a wide zero box, a QPSK message (`generate_packet`)
   at 0 / 10 / 20 dB SNR moves the default model's floor outside its band (10-25 MHz) by at most
   0.1 dB (seen: within 0.02 dB); the same with the boxes must move it by more than 0.3 dB
   (seen: -0.44 to -0.59 dB narrow, +0.58 to +0.68 dB wide; the review simulated -0.4 to -0.6
   and +0.5 to +0.8). Also: a default fit has no boxes; `even_box_copy` gives exactly the
   spectrum of a fit without boxes. The nine box tests now ask for the boxes explicitly.
4. **Wording**: with the boxes, the held-out kurtosis match is a consistency check (the fit
   copies the code counts), not independent evidence; Test A still tells real from fitted
   noise about 92% of the time, an open limit of the noise model. The three diagnose scripts
   carry a note that their "rare value near zero" finding is superseded.
5. **Not in this PR** (a question to the reviewer): with fitted noise and `adc_bits` both on,
   the 12-bit step rounds the whole stream and `add_noise` rounds each example again through
   the noise model's `finish()` (on a grid tied to the noise level); a real receiver rounds once.
   A guard belongs on the quantize side (e.g. the config refusing the combination).

# 2026-12-11 — Level 1 noise: model version 3, uneven converter boxes (Member 1)

1. **Why.** A classifier still told real quiet noise from fitted noise by its amplitude shape
   (test A, 99%). Real noise has flatter tails than Gaussian in most recordings (excess
   kurtosis of I about -0.7 to -0.9 on Inspire 2, Mavic Pro and Mavic 2, -0.25 on AIR_0010_01
   and DIS_0010_01) and spikier ones on the Mavic Mini (+0.6 to +0.7); the model gave 0.
2. **Cause.** `scripts/diagnose_amplitude.py`: no steady tones; every 3.75 MHz sub-band is
   Gaussian, only the full band is not, so the cause sits on single sample values, and it is
   strongest where the converter step is coarse. `scripts/diagnose_levels.py`: the converter
   does not cut its range into equal boxes. In the Inspire 2, Mavic Pro and Mavic 2 recordings
   the value at zero is used about 1% as often as even rounding would give and its neighbours
   far more; the Mavic Mini shows the opposite. Plain even rounding gives a kurtosis of about 0.
3. **Model.** `fit_noise()` measures, for I and Q, how often the real quiet noise uses each
   converter value near zero (up to +-8 steps, where there are enough samples) and sets box
   edges that give the model's own noise exactly those shares. The level of the noise before
   rounding (`q_pre_gain`) is set so that the boxes further out come out even, which keeps
   strong signals on the right scale; there `finish()` rounds evenly as before. The noise
   power after rounding still matches the asked SNR (tested within 0.1 dB). The level may
   only change where the measured boxes decide nearly every sample (coarse steps); with fine
   steps (Air 2S AIR_0010_00, Parrot Disco DIS_0010_00) it stays, or the power would drift
   (a first version gave DIS_0010_00 0.46 dB too little noise).
4. **Spectrum.** Uneven boxes add much more rounding noise than the even floor the fit takes
   out of the spectrum (on the coarse recordings the noise before rounding is at about 0.8 of
   the level), which flattened the model's spectrum: test A's spectrum group rose from 87% to
   97% and the detector's spectral-flatness feature shifted. The fit now corrects the
   spectrum shape over a few rounds until the finished noise shows the measured spectrum
   (on a fake converter: 0.14 dB -> 0.07 dB mean difference; even boxes: unchanged).
5. **File format.** Model version 3 adds `q_boxes` and `q_pre_gain`. Version 1 and 2 files
   still load and round with even boxes. `fit_noise_model.py --no-uneven-boxes` gives the
   version-2 rounding. The fit report shows the boxes and the held-out kurtosis, real and
   model; the data card names the uneven boxes only when they are in use.
6. **Tests.** A fake converter with a narrow (or wide) box at zero: the edges come back, the
   model copies its kurtosis and keeps the power; an even converter gives even boxes; strong
   signals are rounded as before; the spectrum shape is kept; fine steps keep the power;
   saving and loading; version-2 files; data card.
# 2026-12-11 — Review fixes for the band-signal cut (Member 1)

1. **A band on (nearly) all the time.** The floor the band cut compares with was the mean of
   the quietest 20% of blocks, so a band on more than about 90% of the quiet time was not
   cut and the recording passed as clean. Now: the floor is found in two passes (the
   quietest 5% of blocks, then the quietest of the blocks not marked), and once the band is
   known each block is judged by its average excess over the whole band, split into an off
   and an on group where they are clearly apart. On test noise a band 3, 6 or 10 dB above
   the noise is cut correctly at 50%, 90% and 95% on-time (before: missed at 95% for 6 dB,
   at 90-95% for 3 dB); plain noise and whole-band level changes are not cut.
2. **On all the time.** No floor inside a recording can find a band that is never off. The
   recordings share one receiver (the six DJI drones' noise spectra agree within about
   0.5 dB), so `fit_noise_model.py` now compares each fitted spectrum with the other
   recordings' (`spectrum_blocks`) and warns, in the console, the fit report and the model
   file, where one stands more than 3 dB above the others over 2 MHz or more. On the real
   spectra: none flagged after the cut; the old models fitted with the band left in are
   flagged at -6.1 to +3.3 MHz (INS_0010_03) and +5.2 to +16.4 MHz (MA1_0010_01).
3. **Guards in the fit.** A warning when band signals take more than `--warn-band-cut` (85%)
   of the quiet time; a recording with less than `--min-clean-ms` (10 ms) of clean quiet time
   is skipped with a message instead of failing.
4. **Same cleaning everywhere.** The fit stores its cut settings in the model file
   (band_cut, band_db, event_cut, event_db); `validate_noise.py` and `diagnose_wobble.py`
   clean the real noise with those settings (`clean_like_fit`). Models without them count as
   fitted with the defaults.
5. **No stretch on both sides.** The cuts now report which quiet stretch each piece came from.
   The fit's two halves share out whole stretches (each to the half with less noise so far, so
   the halves stay about equal), and test A's folds keep a stretch's pieces together, so neighbouring slices of one stretch no longer land in both. The cuts keep the
   pieces in their original order.
6. **Thin evidence.** The validation report gives each recording's number of test-A pieces and
   stretches and marks fewer than 50 pieces (or 10 stretches) as weak evidence; the fit report
   notes that models on less than 50 ms of clean noise rest on few stretches.
7. **Removed** `validate_noise.py --test-b-noise clean`: it gave about 55% detection at -10 dB,
   where there is nothing to detect, and its cause was not found. Test B uses the real noise as
   recorded.
8. **New check** `scripts/diagnose_burst_band.py`: whether the band shows only with the bursts in
   Level 1 examples (Level 0 keeps each drone's samples where its mask is on, and Level 1 fills
   the gaps with clean noise), and how much the noise floor rises during bursts (the recorded
   noise stays inside them). On test data with a band running through narrow bursts it shows
   both: band present in 0.1% of the gaps but 46% of the burst windows, and the floor 3.1 dB
   higher during bursts at the recording's own noise level (2.8 dB at +20 dB SNR, 0.5 dB at
   +10 dB).
9. **Tests:** the band cut at 50/90/95% on-time and 3/10 dB; a band on all the time caught by
   comparing recordings; order and origin of the pieces; the split by stretch; the checks
   using the model's own settings.
10. **Second review round.** A recording flagged as "band may be on all the time" is now left out
   of the pooled model and shows "flagged" instead of a held-out "yes" (before: still pooled,
   leaving a 1.6 dB bump in that band on test data). The comparison between recordings scales
   its widths to the sample rate (unchanged at 60 MS/s). `diagnose_burst_band.py` has a control:
   a synthetic band that is on all the time, of the same width and edge contrast as the real
   one, is added to the recording at a free place, and the real band's share is divided by how
   often the control is found (a burst on or near a band edge hides it). On test data with a
   band on 80% of the time the corrected shares are 80% in quiet time and 82% in bursts
   (uncorrected 80% / 68%).
   On the real recordings, with the control (found in 99% of quiet and 82-89% of burst windows
   there), the wide bands mostly switch off while the drone transmits: band on in quiet / burst
   time, corrected, INS_0010_02 77% / 24%, INS_0010_03 77% / 14%, MA1_0010_00 31% / 11%,
   MA1_0010_01 83% / 31%. In the Level 1 examples these bands appear in 0.2-0.4% of the gaps and
   6-26% of the burst windows (slivers at the mask edges). The edge test cannot see the narrow
   1-4 MHz bands of the Air 2S and Mavic 2 reliably (control found in under 90% of quiet time),
   so no correction is given for them; the script now says so. The validation's skip message
   now gives the clean piece count.

# 2026-12-11 — Level 1 noise: fit only on the true receiver noise (Member 1)

1. **Why.** Two Inspire 2 and Mavic Pro recordings showed a power that jumps between two
   levels in their "quiet" time. Spectrograms (`scripts/spectrogram_quiet.py`) showed the high
   level is a flat-topped signal about 10 MHz wide (INS_0010_03 about -6 to +4 MHz, on about
   77% of the quiet time; MA1_0010_01 about +6 to +18 MHz, about 74%), most likely the drone's
   own video downlink. The narrower 2-4 MHz bands found later on the Air 2S, Mavic 2 and Mavic Mini
   look too narrow for video (possibly a control or telemetry link); none of them is confirmed.
   The burst detector marks only the strong, narrow hopping bursts as
   active, so this signal was in the gaps and the noise models partly copied it.
2. **New step.** `noise_model.remove_band_signals()` cuts out the moments when part of the
   spectrum is switched on: a band at least 2 MHz wide more than 3 dB above the recording's
   floor, after each moment's own overall level is taken out (so a change of the whole band,
   wobble or gain, is never cut). It reports the share of time cut and the band in MHz.
3. **Fit.** `scripts/fit_noise_model.py` runs it first, before the other-radio packet cut.
   It now reads up to `--raw-ms` (1000 ms) of quiet time and fits on up to `--max-ms`
   (400 ms) of what is left, so recordings with a long video link still have enough noise.
   The fit report has new columns for the band-signal cut. `--keep-band-signals` and
   `--band-db` give the old behaviour or another threshold.
4. **Checks.** `scripts/validate_noise.py` and `scripts/diagnose_wobble.py` clean the real
   noise the same way, so model and real noise are compared like with like.
   Test B still uses real noise as recorded by default (`--test-b-noise clean` is
   experimental: it gave about 55% detection at -10 dB, where there is nothing to detect).
7. **Results on the 12 recordings**, rerun after the review fixes below (`--raw-ms 600`, checks
   with `--skip-ms 600`). All 12 pass the held-out check (fit and held-out halves now share out
   whole quiet stretches), and no recording is flagged as having a band on all the time. Band
   signals cut, share of the quiet time read: Inspire 2 86-89% (-6.7 to +4.6 MHz), Mavic Pro
   25% and 94% (+5.5 to +17.7 MHz), Mavic 2 32% and 84% (-17.0 to -15.1 MHz), Air 2S 46-47%
   (-21.7 to -17.9 MHz), Mavic Mini 28-29% (-2.9 to -1.1 MHz), Parrot Disco 2-3% (no band).
   Some models rest on little clean noise: MA1_0010_01 18 ms, Inspire 2 33-41 ms, MAV_0010_01
   48 ms. The two-level wobble is gone from the models: the 90th percentile of the real wobble on
   clean unseen noise is 0.025-0.058 on 11 recordings, matched by the models (0.029-0.072).
   MA1_0010_01 has too little clean unseen time; the wobble check falls back to noise with the
   band and shows 0.45 there. The validation covers 10 recordings: both Mavic Pro recordings
   have under 20 one-ms pieces of clean unseen noise. Test A (signals cut out, mean over the 10):
   spectrum 91%, I/Q balance 66%, amplitude shape 99%, power changes 62%, 0 Hz spike 66%,
   converter steps 93%. Test B (real noise as recorded): largest fitted - real gap 7.8 points
   at +5 dB, mean +0.8 (v2: 5.7 and about +1.0); training on fitted and testing on real noise
   changes the score by -0.5 points on average.
5. **Not changed.** The burst detector and the gaps used in the examples (Level 0) are
   unchanged; the video link is still in the real gaps. That is a team decision.
6. **Tests.** A switching band is cut and its band reported; whole-band level changes and
   plain noise are kept.
# 2026-12-11 — Phase A skeleton: shared interface for parallel work (Member 3)

Plan: `docs/PHASE_A_PLAN.md` (11–19 Dec). Validation protocol: `docs/validation/README.md` (V1–V5).

- New package `src/swarmrf/realism/`, one file per member: `measure.py`, `gates.py` (M1),
  `transmit.py`, `receiver.py` (M2), `loudness.py`, `chain.py`, `params.py` (M3), `background.py` (M4).
  Steps that are not built yet raise NotImplementedError naming their owner when switched on.
- New settings (config + default.yaml), **all off by default**: `background_mode`, `snr_mode`,
  `msg_snr_db`, `freq_shift_ppm`, `receiver_flaws_dir`, `apply_receiver_flaws`, `adc_bits`,
  `adc_full_scale`. `background: recorded` still works (= `background_mode: both_real`).
- One hook for every message (`realism.chain.MessageChain`, used by synthesis and traffic):
  frequency shift → loudness → receiver flaws, with its own random stream. ADC rounding on the total
  after insertion (`adc_bits`).
- Measurement file format (`realism.params`, one JSON per recording) + a dummy folder
  `configs/realism/dummy/` (example values only).
- New label columns `msg_snr_db` (per counted message; `none` / `unknown`) and `overlaps_band`
  (empty until the band times exist). Insertion log adds `freq_shift_hz` (and `msg_snr_db` when known).
- Checked: with the defaults, builds on the real recordings (both traffic modes, and
  `background: recorded`) are **bit-identical** to main (labels except the 2 new columns, insertion
  log except the new columns, all 400 IQ files). Member 4's audit PASSES on the demo build.
- Tests: `tests/test_realism_skeleton.py` (23). When you build your step, remove it from `NOT_BUILT`
  there and add its V1 test. 380 pass.

---

# 2026-12-09 — Review fixes for PR #26 (Member 1)

1. **`FittedNoise.finish()` at zero noise power.** With converter steps on and power 0 the
   step was 0 and the rounding divided by it, giving NaN everywhere. It now returns the
   example unchanged when there is no noise (the grid is tied to the noise level).
2. **Data card.** It claimed both version-2 parts (0 Hz offset and hump, converter steps)
   whenever either was in use. It now names only the parts the models really have, and says
   which part is missing when a model was fitted with `--no-dc` or `--no-steps`.

Tests: 5 new (zero-power rounding; the data card for each of the four on/off cases).

# 2026-12-01 — Level 1 noise: model version 2, 0 Hz parts and converter steps (Member 1)

1. **Why.** A real-vs-fitted check (`scripts/validate_noise.py`, on quiet time the models never
   saw) found that a classifier tells version-1 fitted noise from real noise mainly by the
   0 Hz spike and the converter (ADC) steps, and that detection in fitted noise was about
   3 dB easier than in real noise. `scripts/diagnose_noise.py` measured both parts.
2. **0 Hz.** The fit now measures a constant offset (plus its spread between stretches) and
   the narrow hump around 0 Hz at 14.6 kHz resolution (+-470 kHz kept); `generate()` adds
   both. The inserted messages sit at 0 Hz, so this is the part that overlaps them.
3. **Converter steps.** The fit finds the regular value grid (step as a share of the noise
   rms, and its position for I and Q). `finish()` rounds the WHOLE noisy example onto it,
   as a receiver rounds signal plus noise; `add_noise()` calls it, so the pipeline and the
   sweep use it with no other change. The measured spectrum already holds the rounding
   noise (step^2/12 in I and in Q), so it is taken out of the fitted spectrum and the
   rounding adds it back once.
4. **Compatible.** Model files are version 2; version-1 files still load and behave as before
   (no offset, hump or rounding). `--no-dc` and `--no-steps` in the fit script give
   version-1 style models. The fit report lists the offset, hump peak and step per recording.
5. **Data card.** The fitted-noise limits now depend on the model version used; version 2
   no longer claims the 0 Hz spike and steps are missing. The earlier sentence that the
   coarse steps explain the flatter tails (negative kurtosis) is dropped: rounding Gaussian
   noise onto ~15 values keeps its kurtosis near 0, so the cause is still open.
6. **Not included.** Other radios' short packets are still cut out before fitting.

Tests: 8 new (model parts, save/load, version-1 files, rounding grid, SNR with rounding,
fit recovers known values, switches, data card). All earlier tests still pass.
# 2026-11-24 — Level 1 noise: Task A write-up (Member 4)

- `docs/level1_noise/noise_model_validation.md`: Task A (is the fitted noise like the real noise?) is covered by the held-out check in `scripts/fit_noise_model.py` (PR #18). No new code. The page explains the check and its limits, the results (3 of 4 per-recording models match; MA1_0010_01 misses on wobble only; the pooled model fails on all four, so per-recording models are used), the stricter packet cut that was tested and not adopted, the known gaps, and what the check cannot show.

---

# 2026-11-21 — Level 1 noise: PR-20 review fixes (Member 4)

1. **Test that could not fail, replaced.** `test_fitted_noise_is_really_different_from_white_noise`
   passed even if the sweep ignored the model. New test
   `test_the_sweep_really_adds_the_models_noise` (one file and folder): a lopsided model
   (Q at half of I) must give added noise with std(Q)/std(I) = 0.5; white noise gives 1.0.
2. **Detection cut-off.** "2 points or less" now starts at the point from which every lower
   point is 2 or less (fitted: -15 dB, not 0 dB).
3. **Rise after the dip.** A lower SNR counts as a rise when its mean is above the highest seed
   of the dip. Now reported for both curves (white: -5, -10 dB; fitted: -10 dB).
4. **Report layout.** Blank line after every table; the two noise types are compared with the
   measured numbers instead of a placeholder sentence.
5. **Figure.** Halfway labels no longer overlap; short legend, with the seeds/control note on
   one line under the figure.

Tests: 337 pass (1 test replaced by 2, 5 new). Each fix was undone once on purpose to check
a test fails.
# 2026-11-21 — Level 1 noise: review notes and no local paths (Member 1)

1. **No local paths in shared files.** `noise_sweep.py` stores only the dataset's folder
   name in `sweep_summary.json`, and `plot_noise_sweep.py` names the sweep folders without
   their path in `sweep_report.md`. The committed report's line 3 is fixed by hand (it
   still showed a folder from a teammate's computer). Because the dataset is now stored by
   name only, `check_comparable` also compares the labels' fingerprint (`labels_sha1`).
2. **Fitted-noise limits in the data card** (reviewer notes on PR #18), only when
   `noise_type` is `fitted`: the model leaves out any receiver spike at 0 Hz, where the
   messages sit; the wobble changes in 0.06 ms steps; the noise is Gaussian, while the real
   quiet parts are coarsely quantised (only about 13 ADC steps: 13 distinct I values in 2M
   quiet samples, reviewer note 2), which explains their flatter tails, and hold other
   radios' packets (cut out before fitting).
3. **`noise_model_path` comment** (config.py, default.yaml): a relative path counts from
   the folder you run from, so fit and build from the same folder.

Tests: 4 new (summary and report keep folder names only; different labels are refused;
the data card lists the limits for fitted noise only). Each fix was undone once on purpose
and a new test failed. 325 pass.

---
# 2026-11-20 — Traffic: average rate kept at the sourced rate (Member 3)

Found by the SITL/MAVLink validation research: RFC 5148 jitter only shortens each
interval (0–25%), so applied to the nominal period the AVERAGE rate was 1.14 Hz
(BEACON) and 5.7 Hz (POSITION_REPORT), not the sourced 1 Hz and 5 Hz.

- `traffic.periodic_times()`: RFC 5148's MESSAGE_INTERVAL = period / (1 − jitter/2)
  (1.143 s / 0.229 s). Intervals are still only shortened, by at most 1/4, and the
  average is now exactly 1 Hz / 5 Hz, as an autopilot sending at that rate would show.
- Real recordings, `configs/simple_beacon_position.yaml`, seed 7: 24 messages
  (19 POSITION_REPORT + 5 BEACON; was 27 = 22 + 5), channel busy 0.27%, 24 of 400
  examples hold a message. TRAFFIC_SPEC and the traffic report updated.
- Tests: new average-rate test (1 Hz and 5 Hz, within 1% over 2000 s); the jitter
  test uses the new interval. The ACK test no longer expects an ACK for a command in
  the last 50 ms of the 2 s scene (the ACK would fall after the end of the
  recording; the new timing hit this edge case). 290 pass.

---

# 2026-11-19 — Level 1 noise: fitted background in the sweep (Member 4, step 2)

1. **`scripts/noise_sweep.py` 1.2: `--noise fitted`.** Uses PR #18's background
   models. With a folder of models (`--noise-model-path noise_model --catalog
   corpus_catalog.csv`) each example uses its own pair's two recordings' models and
   draws one of the two per example, exactly as the pipeline does
   (`pair_noise_models`). One `.json` file (e.g. `pooled.json`) is used for every
   example. `sweep_summary.json` records `noise_model_path` and
   `noise_models_used` (how many examples used each model). Refused with a clear
   message: no model path, a folder without `--catalog`, a catalog that does not
   hold the dataset's recordings.
2. **In-band SNR only for white noise.** The +11.7 dB conversion assumes a flat
   noise spectrum. The fitted background is not flat, so `snr_inband_db` is left
   empty for fitted sweeps, and the figure's top axis says "(white noise only)".
3. **`scripts/plot_noise_sweep.py`: one shortcut control per noise type.**
   `--control` takes several folders and matches each to the main sweep with the
   same noise type (order does not matter; a control without its main sweep, or
   two controls for one type, are refused). Each control gets its own dashed line,
   table and verdict. The Limits line about the noise now describes the fitted
   model when it was swept.
4. **The control dataset is not rebuilt:** the same `dataset_control` is swept
   again with `--noise fitted --ref-power 1.0`.
Tests: 12 new (6 sweep, 6 plot), 3 updated. 331 pass. Each new rule was broken on
purpose once to check a test fails.

---

# 2026-11-15 — Level 1 noise: labels and tests (Member 3)

Member 3's tasks in the *Level 1 Noise Team Plan*.

1. **Noise columns in `labels.csv`:** `noise_type` (`none` / `awgn`) and
   `noise_snr_db` (empty when no noise, so a Level 0 row never shows an SNR that
   was not applied). `metadata.json` already stored both (it saves the whole config).
2. **Noise never changes the answers, in both traffic modes:** `tests/test_noise_labels.py`
   builds the same demo dataset with noise off and on (0 dB), for `per_gap` and
   `simulated` (with ACKs and resends in the log), and checks that the labels
   (except the two noise columns) and the insertion log are identical, while every
   saved example did change. Member 1's labels test now compares rows without the
   two new columns and checks their values.
3. **Sweep with simulated traffic:** Member 4's `scripts/noise_sweep.py` (branch
   `member4/noise-sweep`) runs on a simulated-traffic dataset unchanged. On the demo
   corpus only 5 test examples hold a message, so the scores jump around: the
   example-length decision is needed before this sweep means anything. Not run on
   the real recordings (only 2 here; the sweep needs 4).

Checked: Member 4's audit still passes on a clean demo build with the new columns.
It fails with noise on (`saved IQ mismatch`, it expects exact clean samples): see
the notes for Member 4. Tests: 3 new, 1 updated. 259 pass.

---

# 2026-11-14 — Level 1 noise sweep and plot (Member 4, Tasks B and C)

- **`scripts/noise_sweep.py`** (Task B): takes a CLEAN built dataset
  (`noise_type: none`), adds noise in memory at each SNR point and noise seed
  with the pipeline's own `add_noise`, and trains and tests the baseline
  classifier (`validation.py`) at the same SNR (matched condition). Nothing extra
  is written to disk. Writes `sweep_results.csv` (one row per noise type, SNR,
  seed) and `sweep_summary.json`. A clean row (no added noise) must match
  `validation_report.md`, which checks the set-up. Also: an in-band SNR column,
  `--pilot` (coarse +20 to −40 dB run), `--score-on heldout`, and a warning when
  fewer than 20 scored examples hold a message. Refuses datasets built with noise.
  The fitted background model plugs in through `make_noise_model()` once merged.
- **`scripts/plot_noise_sweep.py`** (Task C): reads one or more sweep folders (one
  per noise type) and writes `noise_sweep.png/.pdf` (balanced accuracy and AUC
  against SNR, seed min–max band, clean and chance lines, in-band SNR on the top
  axis), `sweep_table.md`, and `sweep_report.md` (set-up, key numbers, a DRAFT
  interpretation for the team, limits). Refuses to mix sweeps from different datasets.
- **Shortcut control** (reviewer request): `noise_sweep.py --ref-power` and `plot_noise_sweep.py --control` compare the sweep with the same dataset rebuilt with invisible messages (`msg_power: 1e-6`). Accuracy above chance there does not come from the messages.
- **Results** on the 4 real recordings (AWGN, 11 points × 5 seeds; control with invisible messages, 3 seeds) in `docs/level1_noise/`: real message detection of +18.5 points at +20 dB, shrinking with noise, gone from −25 dB. Small residual shortcut: the control averages 53.4% over the noisy points (≈3 points above chance), most likely from the drone-burst/gap structure; the dataset fix is to give examples without a message the same gap structure. The 0 dB dip is not caused by the shortcut (control flat there); it is a quirk of the baseline, not investigated further. The control’s no-noise row is not valid at Level 0 (exact-zero gaps).
- **SNR definition:** message power (`msg_power`) over the total added noise power
  across the whole sampled band, as in `noise.py`. Inside the message's own band
  the SNR is 11.7 dB higher at 60 MS/s.

**Tests:** 31 new (`tests/test_noise_sweep.py`, `tests/test_plot_noise_sweep.py`); 319 pass.

---

# 2026-11-07 — Traffic review fixes (Member 3)

Five review comments, all fixed:
1. **No ACK storm:** COLLISION_WARNING now goes to the one drone at risk (unicast,
   TCAS-style), so only that drone ACKs and a resend goes only to it.
2. **position_hz labeled consistently:** config.py and default.yaml now say
   "PX4 GLOBAL_POSITION_INT, 5 Hz, NORMAL mode (sourced)", like the docs.
3. **Same numbers in both docs:** TRAFFIC_SPEC and the report show one run
   (`configs/simple_beacon_position.yaml`, seed 7): 22 POSITION_REPORT + 5 BEACON.
4. **Ids defined once:** traffic.py imports `BROADCAST_ID`, `GCS_ID` from the protocol.
5. **Real ACK payload:** ACKs are built with `make_ack()` (ref_msg_type, ref_seq_no,
   result, time_boot_ms = ms since the recording start). The log adds `payload_hex`.

Tests: 2 new (warning to one drone only; the on-air ACK names what it answers). 232 pass.

---

# 2026-11-07 — Protocol v3.3: Stage A, ACK fields and addressing (Member 2)

From *Protocol_Remaining_Updates* (6 Nov), Stage A, items 1 and 2.

- **Addressing:** `BROADCAST_ID = 0`, `GCS_ID = 255`, drones 1–254 (MAVLink
  convention), now in `messages.py` and exported by `swarmrf.protocol`.
  Invalid ids and a broadcast sender raise `ValueError` (v3.2 silently did
  `id & 0xFF`, so 256 became 0 = broadcast).
- **ACK payload** (2 → 7 bytes): `[ref_msg_type][ref_seq_no][result][time_boot_ms]`.
  Result codes are MAVLink `MAV_RESULT` values (`AckResult`). New `make_ack()`
  and `Message.ack_fields()`. Malformed ACKs are rejected even with a correct CRC.
- ACK repeats 21 → 13: the ACK lasts 0.231 ms (1386 bits), inside the 0.20–0.26 ms window.
- `make_random_message(ACK)` now builds a well-formed ACK, so `synthesis.py` and
  `traffic.py` keep working unchanged.

**Tests:** 74 new in `tests/test_protocol.py`; 230 pass.

**Follow-up for `traffic.py` (Member 3):** import `BROADCAST_ID` / `GCS_ID` from
`swarmrf.protocol` instead of defining them, and build ACKs with `make_ack()` so
the on-air ACK carries the `ref_*` values that are now only in the log. A test
already checks that the two sets of ids stay equal.

---

# 2026-11-06 — Traffic rules: simulation Stage B (Member 3)

From *Protocol_Remaining_Updates* (6 Nov), items 3–6. Stage A (ACK fields and
addressing in `messages.py`) is left to Member 2; the protocol files are unchanged.

- New `src/swarmrf/traffic.py` + `docs/TRAFFIC_SPEC.md`. Opt-in:
  `traffic_mode: simulated` (default stays `per_gap`, which Member 4's audit checks).
- Timers (BEACON 1 Hz, POSITION_REPORT 5 Hz, ±25% jitter), random events
  (TASK_ASSIGN, COLLISION_WARNING), ACK replies, 250 ms timeout, up to 3 resends (same seq_no).
- Flat swarm on one shared channel: drones 1, 2 and the GCS (255); 0 = broadcast.
- Channel access setting: `mac: tdma` (slots rotate 1, 2, 255) or `csma`
  (listen, random back-off). Never two messages on air; only inside silent gaps.
- ACK references (`ref_msg_id`, `ref_seq_no`, `ref_msg_type`) are in the log; the
  on-air ACK payload gets them with Member 2's Stage A.
- Labels name the GCS and broadcast (`GCS`, `ALL`) in `interdrone_links`.
- Timer jitter follows RFC 5148: each interval shortened by 0–25%, never lengthened.
- Simple scenario (supervisor: start simple): `configs/simple_beacon_position.yaml`,
  BEACON 1 Hz + POSITION_REPORT 5 Hz between the two drones (MAVLink / PX4, verified).
  Report: `docs/MEMBER3_TRAFFIC_REPORT.md`.

**Tests:** 10 new (`tests/test_traffic.py`); 156 pass. Member 4's audit still PASSES (default mode).
Real data, default rates: 27 messages in 2 s, channel busy 0.30%.

**Open:** Member 4's audit does not support `simulated` mode yet; example length
(5 ms examples rarely hold a message at realistic rates); event rates and ACK
timings are placeholders.

---

# 2026-11-01 — Supervisor's rule: recordings overlap, messages take turns (Member 3)

- Merged `main` (Member 1's overlap mode). Assembly now uses `overlap_overlay`:
  the recordings stay as recorded and may overlap; `tdma_overlay` is no longer used.
- Drone activity labels come straight from `mask1` / `mask2` (no slot map).
- TDMA for inter-drone MESSAGES only: `slot_ms` (2 ms) slots alternate drone 1 /
  drone 2 from sample 0. A message must sit inside a gap AND inside its sender's
  slot; the slot owner is the sender. New skip reason `outside_slot`; insertion
  log adds `slot_index` and `slot_owner`.
- New setting `background`: `zero` (Level 0, exact silence) or `recorded`.
- Demo uses `sps = 2` (its corpus is 2 MS/s) so messages fit a 2 ms slot.
- Tests: 25 pass (2 new: messages never leave their sender's slot; `outside_slot`
  when a message can't fit the slot). Real data: 594 gaps, 225 messages
  (120 / 105), sender = slot owner for all, 190/400 pieces with both drones active.

---

# 2026-10-30 — Clean message insertion (Member 3)

Part of the one-week clean-pipeline plan (`docs/WEEK_PLAN.md`): the pipeline adds
**no noise**; noise becomes a separate, later stage on top of the validated output.

**Removed (all were noise or impairments):**
- Added background noise (the old `variant: hard` mode).
- Random message loudness (SNR from -3 to 15 dB per message).
- Carrier frequency drift (up to ±500 Hz per message).

**Changed:**
- Every message is inserted at one fixed power, `msg_power` (default 1.0;
  recordings are normalized to average power 1.0).
- Settings: removed `snr_min_db`, `snr_max_db`, `variant`, `noise_frac`; added `msg_power`.
- Labels: `interdrone_snr_db` replaced by `interdrone_msg_types` (which message types are inside).
- Insertion log: stores `msg_power` and each gap's natural `gap_background_power`
  (measured only, for the later noise stage).

**Improvements (review):**
- Both drones send: a random drone sends each message to the other one, with
  its own sequence number. New labels: `interdrone_links` (e.g. `A->B`); new
  log fields `src_id`, `dst_id`, `seq_no`. Before, every message went 1 -> 2.
- Every gap without a message records why: `not_selected`, `gap_too_short`, `did_not_fit`.
- `drones_active` is documented as the drone-to-CONTROLLER link (inter-drone
  activity is in the `interdrone_*` labels). Name kept so validation code doesn't break.
- Random-bit packets now have a fixed 0.2 ms length (removed code that read a
  setting that did not exist).

**Kept:** QPSK + RRC waveform, 40% of gaps get a message, 0.1 ms edge margin,
random seeded position, 50% overlap rule for labels.

**Tests:** new `test_clean_insertion_adds_nothing_but_messages` proves nothing changes
outside the messages and every message has exactly the fixed power; new tests cover both directions, sequence numbers, skip reasons
and the links label. 15/15 pass. Real Mavic Air + Mavic Pro data: 95 messages
(48 from drone 1, 47 from drone 2), all at power 1.0.

**Open question for the team:** QPSK vs GFSK modulation (GFSK would change the
protocol's message lengths; decide with Member 2 after this week).

---

# 2026-10-09 — Pipeline bug fixes (found by M. Ghabboun)

Implements the 8 fixes from "Pipeline bug fixes" (Oct 9). Each has a regression test in `tests/test_pipeline.py`.

1. **Reproducible output** — per-pair seed uses `zlib.crc32`, not `hash()` (which changed every Python run).
2. **No train/test leakage** — recordings are split first; pairs only within a split. Repeated models get `#1`, `#2`. Needs >= 4 recordings for train/test, >= 6 for train/val/test.
3. **Packet slivers** — a packet counts only if >= `min_packet_overlap` (50%) is inside the example; smaller pieces set `interdrone_partial`. New column `interdrone_overlap_frac`.
4. **Max SNR** — `interdrone_snr_db` is the highest SNR among counted packets; new `num_packets`.
5. **Real activity** — from each drone's Stage-1 mask inside its own slots; new `drone_a_active_frac` / `drone_b_active_frac`; active if >= `min_active_frac` (2%).
6. **SNR label** — hard-mode noise is added before packets; each packet is scaled against the background measured in its gap (logged as `noise_power`). Old easy-mode labels were off by ~12 dB in our test.
7. **No duplicate trials** — cross-check tests each pair once with a model trained on pairs sharing no recording; t-distribution interval. `val_trials` removed.
8. **Honest scoring** — trains on `train`, scores `val`/`test`; verdict uses balanced accuracy and ROC AUC (too-easy if AUC >= 0.99); report shows plain accuracy next to always-"no"; class weighting; partial examples excluded.

Also merged `src/run_all.py` + requirements (mo2325). Demo corpus now has 8 recordings so the split and cross-check run.

---

# Phase 2 — fixes and cleanups by Member 3

Reviewed Member 1's and Member 2's Phase-2 code, fixed two real bugs, and tidied
the repo. All changes verified with the existing self-tests plus new stress checks.

## Bug 1 — decoder could not tell two message types apart (and crashed)
**Where:** `task-1-phase-2/message_schema.py` (`parse_on_air_bits` / `deserialize`)

BEACON and POSITION_REPORT produced the **identical on-air length** (1224-bit
body), so the decoder could not distinguish them by length. When it tried the
wrong interpretation, `deserialize` raised `IndexError` (message-type byte >= 5),
which `parse_on_air_bits` did not catch — so it crashed.

Measured on 5000 clean, error-free packets **before**: 2977 correct, 126
mis-typed, 1897 crashed/failed (~40% unusable). **After:** 5000/5000 correct.

**Fix:**
- POSITION_REPORT now uses **10 repeats (not 9)** so every message type's on-air
  length is unique (duration 0.232 ms, still inside the validated 0.2-1.0 ms band).
- `deserialize` raises a clean `ValueError` for an unknown type byte.
- `parse_on_air_bits` catches `(ValueError, IndexError)`.
- `PROTOCOL_SPEC.md` table updated to match.

## Bug 2 — SNR label did not reflect the real signal-to-noise ratio
**Where:** `task-2-phase-2/modulator_and_injector.py` and
`task-3/code+documentation/01_member_C_pipeline.py`

`local_noise_floor()` measured power in the 2000 samples **just before the gap**,
which is usually the drone's active burst — not noise. So the logged `snr_db` was
"SNR vs the neighbouring drone burst," not vs the noise floor. A packet logged at
14 dB came out at power ~51 while the true floor was ~0.056.

**Fix:** compute one consistent noise-floor power up front (a fixed fraction of the
active signal power) and scale every packet's SNR against that **same** floor that
gets added to the stream. Verified: reference floor now matches the measured
mid-gap power, so `snr_db` is meaningful.

## Cleanups
- **De-duplicated `message_schema.py`.** `task-2-phase-2/message_schema.py` is now a
  thin shim that re-exports the single canonical copy in `task-1-phase-2/`, so the
  two can no longer drift apart.
- **`insert_prob` aligned to 0.4** (matching `PROTOCOL_SPEC.md`) in both the injector
  default and the Member-C pipeline default + its README.
- **Double-noise guard.** The injector now has an `add_noise_floor` flag so it is not
  applied twice when Member 3's pipeline also adds a floor.
- **Repo tidy.** Team plans and diagrams moved into `docs/`; README expanded with the
  repo layout and roles.

## Still open (needs team decision)
From `PROTOCOL_SPEC.md` "Open Decisions": preamble length, whether to spread message
durations for graded difficulty, and CRC-8 sufficiency.

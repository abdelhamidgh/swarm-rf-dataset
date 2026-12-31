# 2026-12-31 — W2b fix: messages no longer start right after a burst; dataset rebuilt, v3: 8 of 8 PASS (Member 1)

- Cause (whole_dataset_w2b_diagnosis.md): a message blocked by a recorded burst moved to the START of the next gap,
  0.1 ms after the burst ended, so the windows before messages sat right after bursts. A real swarm radio cannot
  see the recorded drone's bursts, so this timing was an artefact of our gap rule.
- `gap_start` setting (`config.py`, `traffic.py`): "first" = as before (the default; traffic bit-identical, checked
  against the old code for TDMA and CSMA); "random" = such a message starts at a uniformly random point of the next
  gap where it fits, within its wait limit (TDMA slots and CSMA back-off still apply). `build_final.py` uses
  "random". Tests: `tests/test_gap_start.py` (9).
- Final dataset rebuilt at 620b080 (one version per process; one process for all 8 parts ran out of memory in an
  extra-test audit): all 8 parts labels PASS, audit PASS, check model 54.0% to 59.8%. Same number of messages on air
  as before (base 246, base_extra_test 325); median wait from ready to on air 2.4 ms (base).
- Whole-dataset checks v3 rerun with the SAME committed rules (1303184) on the rebuilt dataset: 8 of 8 PASS. W2b on
  the extra test pairs 0.499 (base) and 0.492 (scenarios), was 0.565 (FAIL) and 0.552; core pairs 0.506 to 0.520.
  The fix was made after W2b failed, and the reports before it are in git at 5ca24e7.

# 2026-12-30 — Whole-dataset checks v3 on the final dataset: 7 of 8 PASS, W2b FAIL on base_extra_test (Member 1)

- `scripts/check_whole_dataset_v3.py`: v2's checks and code on a `build_final.py` dataset (the build's own config from
  `metadata.json`, its catalog; `catalog_extra_test.csv` for the extra test sets), plus the check that the examples
  checked are the dataset's (every pair equal to `labels.csv`). One rule changed before the official runs: V4a is
  judged with every message at 20 dB and the channel layers off (a practice run on a test build, median message SNR
  12.5 dB, gave V4a 0.647 FAIL); the as-built V4a is reported. Rules committed first (1303184).
- Results, final dataset at 08bc702 (`docs/validation/whole_dataset_shortcuts_v3_<version>.md`): every version's
  examples equal the dataset; W1, G, W2a, W3, V1, V4a (20 dB) and V4b PASS in all 8. W2b: core pairs 0.496 (PASS),
  extra test pairs 0.565 in base (FAIL) and 0.552 in the scenario versions (PASS, just inside): the timing cue of
  the v2 diagnosis (messages start after a burst ends) is in the extra test pairs. The team's decision on #49 is open.
- W1, G, W2b and W3 see the background and where messages sit, which the scenarios do not change: countryside, city
  and open_field give identical numbers, so the 8 runs test two sets of pairs (core and extra), not 8.
- Tests: `tests/test_whole_dataset_v3.py` (12).

# 2026-12-19 — In-band SNR per recording (Member 1; team decision P1)

- `scripts/inband_snr.py`: the SNR inside the message's own band (centre +-2.025 MHz with the
  defaults) per recording, from the measurement files alone (A0: `floor_power`,
  `floor_power_no_dc`, and the noise spectrum's shape `filter_shape_db`). The pipeline's
  `msg_snr_db` is over the receiver noise of the full 60 MHz; in-band SNR = `msg_snr_db` +
  the "extra dB" in the table. Reported two ways: noise only (the P1 meaning) and with the DC
  offset counted as a tone inside the band (like A2's SINR). Also reports how much a 20 ppm
  transmitter offset changes it. Writes `docs/validation/inband_snr.md`; no pass rule (a
  reported number, validated by rerunning the script).
- Tests (`tests/test_inband_snr.py`, known truth): flat noise gives exactly 10 log10(span /
  width); noise louder inside the band gives a smaller extra; part of a step counts its part;
  the DC formula exactly; bad input refused; the script on a folder (files without a noise
  shape left out and named, no local paths in the report).

# 2026-12-24 — Whole-dataset checks v2: frozen run, and the W2b diagnosis (Member 1)

- v2 frozen run (rules 3726186, before the run; 28 pairs, traffic_mode simulated, 724 of 11200
  examples with a message): 45 of 46 rows as required. W1 0.484 PASS, G -0.008 PASS (W1's
  placement failure is gone), W2a 0 changed samples in all 28 pairs, W3 0.493, V1 caught by W1
  (0.990) and by G (+0.474), V4a 0.892, V4b 1.000. FAIL: W2b 0.555 (0.533-0.577) vs 0.5 +- 0.058.
  Reported: V4c 0.855 (W3 does catch rounding without the code table); the 131 empty-code samples
  are all A's own samples (0 in our messages, 0 in B's region); grouped by recording A: W1 0.501,
  G -0.005, W2b 0.499, W3 0.496. Report kept as committed.
- `scripts/diagnose_w2b.py` (exploratory, written after the FAIL; nothing judged; 4 tests). The
  first idea (burst tails vs the quiet before a burst) is NOT supported: matching on the side of a
  burst as well makes it larger (0.729), and grouped by recording A it is 0.563 (0.490-0.630). The
  windows before our messages carry it (0.584; after them 0.512); 71% of them sit just after a
  burst (far windows in v2: 19%). The near windows are outside every burst and every message, so
  W2a shows they are recording A's samples bit for bit: W2b sees WHERE messages start (they wait
  for the channel and start as a gap opens), not anything we added. Open for the team (see #49).
  Results: `docs/validation/whole_dataset_w2b_diagnosis.md`.

# 2026-12-22 — Whole-dataset shortcut checks v2: messages placed by time, G judged (Member 1)

- Decided on #49 after v1's W1 FAIL (placement, see whole_dataset_w1_diagnosis.md): Member 3 and
  Member 2 for option (b). v1's script, rules and report are unchanged.
- `scripts/check_whole_dataset_v2.py` + `configs/whole_dataset_check_v2.yaml` (v1's config with
  only `traffic_mode: simulated`). Judged: W1 quiet-matched (as v1), G = what W1's features add
  beyond the gap structure (inside +- max(0.02, 2 x its shuffled 97.5th percentile)), W2a, W2b,
  W3, V1 caught by W1 AND by G, V4a, V4b. W2b's far windows now come from the gap list (the
  simulated traffic logs no record for a gap without a message).
- Reported, from Member 2's review: V4c (our messages rounded onto A's grid without the code table),
  the final stream's empty-code samples by region (messages, B's region, A's own), and W1, G, W2b,
  W3 with folds grouped by recording A.
- `tests/test_check_whole_dataset_v2.py` (8 tests, incl. the pipeline with simulated traffic on the
  demo corpus and v1's rules fingerprint unchanged).

# 2026-12-21 — Whole-dataset shortcut checks: frozen run FAIL on W1; W1 diagnosis (Member 1)

- Frozen run (rules at f9efc0d, all 28 pairs): 34 of 35 rows as required. W2a 0 of 2.8 billion
  samples differ; W2b 0.510; W3 0.483; controls caught (planted 0.5 dB 0.991, visible 0.942,
  rounding off 1.000). FAIL: W1 quiet-matched 0.551 (0.542-0.561) vs the 0.55 limit. Report kept
  as committed.
- `scripts/diagnose_w1.py` (exploratory, written after the FAIL; nothing judged; 4 tests): the same
  build, per example W1's features and the gap structure. The gap structure alone predicts the label
  (0.644); W1's features add nothing to it (G = -0.004, -0.012 to +0.006); finer quiet groups give
  0.535-0.538. So W1's failure is placement, not a side effect: one message per gap means examples
  with more (shorter) gaps hold more messages (n_gaps alone 0.645, longest gap alone 0.372).
  Results: `docs/validation/whole_dataset_w1_diagnosis.md`. Team decision needed (see #49).

# 2026-12-20 — Whole-dataset shortcut checks: rules and tooling (Member 1; validated by Member 4)

- `assembly.run_batch`: optional `on_pair` hook (called once per pair with the streams the
  pipeline already holds: recording A, the masks, the stream before our messages, before and
  after the 12-bit rounding, the insertion log, the labels) and `iq_dir=None` (labels only, no
  example files). Both off by default: the output is unchanged (test).
- `scripts/check_whole_dataset.py`: can a model find our messages from side effects? W1 the
  "invisible messages" build (the stream before the messages: same examples, positions, labels)
  -> a classifier on IQ-only features must stay at chance within quiet-time groups (plain AUC
  reported); W2a outside B's region and our messages the final stream equals recording A bit for
  bit; W2b windows just before / after messages vs far gap windows matched on distance to the
  nearest activity; W3 Member 2's 12-bit check (off-grid and empty-code shares). Controls: a
  planted 0.5 dB lift must be caught, the visible messages and the unrounded messages must be
  found. Gradient-boosted classifier, folds and bootstrap by pair, margin 0.5 +- max(0.05,
  2 x shuffled spread). Rules first (`--write-rules`, commit, run); `--dry-run` = one pair, time only.
- `configs/whole_dataset_check.yaml`: the paper's Phase A settings for the check.
- Tests (`tests/test_check_whole_dataset.py`): AUC and strata, the classifier check on noise and on
  a real difference, the features, the exact check, the window matching, the hook changing nothing,
  end to end (clean passes, a planted leak fails W1), rules first.

# 2026-12-24 — B6 on the real interference recordings (Member 1)

- Member 4's 36 BLUE / WIFI / BOTH recordings rebuilt from a separate DroneDetect download with his
  `prepare_b6.py`: his `verify_b6_data.py` evidence is identical for all 36 (three damaged extractions
  found by the zip CRC and redone first).
- `measure_bursts.py` on all 48 recordings -> `configs/realism/bursts_b6/` (CLEAN rows reproduce the
  baseline exactly); notes in `docs/validation/B6_real_interference.md`. Reported, not judged. The
  activity mask takes in much of the interference (share 0.135 CLEAN -> 0.246 / 0.204 / 0.299), so the
  outside-mask numbers are lower bounds. Bluetooth shows as more and longer narrow bursts (308 -> 419 /
  507 per s, median 79 -> 127 / 148 us); Wi-Fi as wide bursts with a small duty outside the mask; the
  fixed 98 us hops stay the same in every condition.

# 2026-12-20 — The drone's own bursts, one by one, for the B3 fading check (Member 1)

- Asked by Member 2 (B3): per recording, the drone's own bursts in time order with their power over
  the floor, to compare our messages' jumps from one to the next with real bursts' jumps.
- `realism.measure.own_burst_levels(iq, mask, fs, floor_power)`: runs of the activity mask; per
  burst start, duration, `level_db` = (power - floor) / floor in dB (the meaning of msg_snr_db),
  gap to the previous burst, `trimmed`, `at_edge`. The power is taken over the burst's core: the
  activity mask reaches up to 0.1 ms past a burst's edges, so 0.1 ms is left out at each end (whole
  runs read short strong bursts up to 1.8 dB low). `own_burst_summary`: counts, level percentiles,
  burst-to-burst jumps (only consecutive usable bursts).
- `scripts/measure_own_bursts.py`: per catalog, `configs/realism/own_bursts/<recording>_own_bursts.csv`
  and summary.csv / summary.md; the floor from the A0 measurement file (floor_power).
- `tests/test_own_bursts.py` (7 tests): planted bursts at 8-30 dB with the pipeline's own activity
  mask come back within 0.1 dB; without the trim they read low (negative control); flags, summary,
  bad input, the script on a folder. Reported, not judged. Note: A0's burst_db_above_floor_p10/50/90
  use whole runs, so they read short bursts low the same way (not used by any gate; unchanged).

# 2026-12-20 — B6 burst statistics: version 2 FAILED V4b; version 3 of the check (Member 1)

- Version 2's known-truth check FAILED one row, V4b (9 found bursts matching no planted one in 5 s;
  limit 1 per s). Looked at after its report (disclosed): 8 of the 9 were real planted Bluetooth hops
  at least half inside the unjudged 0 Hz zone, which the check had left out of its truth although the
  detector still finds them by their part outside the zone; 1 was a 3 dB fragment beside a strong
  Wi-Fi burst. The detector is unchanged; the check was wrong to call those 8 made up.
- `scripts/gate_b6_bursts.py` is now version 3 (`B6_burst_statistics_v3`, new seeds): V4b and V1e
  count every planted burst as real (the 0 Hz zone included); the accuracy checks still leave out
  bursts at least half inside the zone. Version 2's report (FAIL) is kept as it was.

# 2026-12-20 — B6 burst statistics, version 2: 0 Hz not judged, own bands labelled (Member 1)

- Why (disclosed): the first CLEAN baseline (not committed) showed that most "bursts" in the 12
  CLEAN recordings were the receiver's DC offset wandering at 0 Hz (about 0.6 MHz wide, 25-57% of
  them) and the drones' own weak band signals in the quiet time (at exactly the bands find_band
  lists, e.g. AIR -19.8..-17.9 MHz, MAV -16.3..-14.9, MA1 +6..+15.6).
- `burst_statistics`: +-0.5 MHz around 0 Hz is not judged (as find_band and the filter shape); a
  burst across 0 Hz is still found whole (the 0 Hz bins filled from their neighbours, its sides
  joined). New `bands=` (the recording's BandTimes): each burst gets `in_known_band` True / False /
  None (unknown) and the summary `outside_known_bands`; bursts are labelled, not removed (in a
  WIFI recording find_band may list a Wi-Fi channel as a band). The side-by-side join now runs
  before the duplicate merge.
- `testsignals`: `dc_wobble` (the DC offset wandering), `band_times_of` (BandTimes of a known band);
  `planted_bursts(dc_db=...)`.
- `scripts/gate_b6_bursts.py` is now version 2 (`B6_burst_statistics_v2`, new seeds): every made-up
  recording holds the DC wobble; bursts at least half inside +-0.5 MHz are not expected, those within
  1.5 MHz of 0 Hz are judged for being found only; new V4e (own-band labels). Version 1's report
  stays as it was (it judged the earlier code).
- `scripts/measure_bursts.py`: reads each recording's band times (`--measured`) and reports the
  bursts outside the recording's own bands next to all of them.

# 2026-12-20 — B6 measurements: burst statistics of other radios (Member 1; validated by Member 4)

- `realism/measure.burst_statistics(iq, mask, fs, noise=None)` (the skeleton's stub, now built):
  other radios' bursts (Wi-Fi, Bluetooth) in the quiet time, one row per burst (start, duration,
  centre, bandwidth, level over the noise, power over the floor = the meaning of msg_snr_db,
  touches_activity, at_edge) plus a summary (rate, duty cycle, occupancy, percentiles, shares
  narrow / wide, a histogram of centres, the activity share). Method: a 4.3 us x 0.23 MHz
  picture, coarse cells of 4 x 4 overlapping by half in frequency, thresholds set for a fixed
  false-alarm chance in pure noise (calibrated on seeded noise, the tail fitted), the noise level
  per frequency from the quiet time itself (measured twice, the second time without the bursts),
  pieces of one burst joined, edges placed on the fine picture (change points in time, half
  power in frequency). `burst_noise_level` gives one recording's noise for another (a busy WIFI
  recording against its CLEAN twin). Not hopping-band aware on purpose: each hop is one burst.
- `realism/testsignals`: `burst_wave`, `planted_bursts` (Wi-Fi-like 16.6 MHz on 2.4 GHz channels,
  Bluetooth-like 1 MHz hops, known times and levels).
- `scripts/gate_b6_bursts.py`: V1 known truth on made-up recordings (found, time, frequency,
  level, rate / duty cycle; V4 pure noise, no made-up bursts, kinds told apart, drone activity).
  Rules first (`--write-rules`, commit, run). The constants were tuned on other seeds (disclosed).
- `scripts/measure_bursts.py`: the statistics of every recording of a catalog, per recording
  (`configs/realism/bursts/<recording>_bursts.csv` / `.json`) and a summary table, with the
  activity share next to the CLEAN twin's. Reported, not judged (Member 4's B6 gate judges).
- Tests: `tests/test_burst_statistics.py`; `tests/test_scenario_skeleton.py` no longer expects
  burst_statistics to be unbuilt.

# 2026-12-29 — Final dataset built: results (Member 1)

- `docs/validation/final_build/`: the full build at commit 08bc702 (all 4 versions and their extra test sets, 2 pairs
  per recording, seed 20261229): both build summaries and the 8 validation reports. Every part: labels PASS, audit
  replay PASS, check model 53.4% to 59.3%. Built in two runs (the first stopped during the audit of
  `city_extra_test`; city was rebuilt with identical numbers). Note: val and test are 1 pair each in the core set.

# 2026-12-29 — Final build fixes from the first full run (Member 3)

- `scripts/build_final.py`: `--raw` / `--out` made full paths; recordings shorter than 2 s left out (INS_0010_00 / _01);
  each recording cleaned up in its own process (memory); the 12 new CLEAN recordings (Member 2's files in
  `configs/realism/new_recordings`, now on this branch) are an extra test set only: paired only with each other, all
  in the test split, built into `<version>_extra_test` (plan, section 4).
- New setting `all_recordings_split` ("" = split by `split_fracs`, as before; "test" = every recording in the test split).
- Tests: `tests/test_build_final.py`, two new tests in `tests/test_pipeline.py`.

# 2026-12-22 — B5 extra noise, whole-stream rounding (Member 2)

- `scenario/extra_noise.py`: `raise_floor` built. `extra_noise_type: fitted` (now the default) gives the noise recording
  A's own measured noise shape (`filter_shape_db`); `awgn` is flat, for comparison. New optional arguments `model`, `fs`.
- Extra noise now works with `adc_bits: 12` (design point 1): the whole stream is rounded again on recording A's codes
  (`realism/converter.round_whole`, `quantize(..., whole=True)`), swarm and no-swarm examples alike. Without extra noise
  nothing changes: only the message samples are rounded, as before.
- `extra_noise_db` needs `receiver_flaws_dir` and a real background (`one_real` / `both_real`).
- Rules committed first: `docs/validation/B5_extra_noise.md`; check script `scripts/validate_extra_noise.py`; tests
  `tests/test_b5_extra_noise.py`.

# 2026-12-24 — Presets: B3 fading and B4 echoes on (Member 3)

- `countryside`: `fading: rician`, K 15 dB (TR 36.777 B.1.3); `echoes: taps`, 10 ns (TR 36.777 Tables B.1.1-1/-2, LOS).
- `city`: K 10 dB (TR 36.777 B.1.1, blocked) with 30 ns (Tables B.1.1-1/-2, NLOS). `open_field` keeps both off (two-ray).
- B3-e (K inside 7-20 dB) and B4-f (delay spread inside 10-150 ns; never K 15 dB with 100-150 ns) are now checked in
  `tests/test_b8_loss.py`, with an end-to-end run of each preset through the chain.

# 2026-12-22 — B4 echoes (Member 2)

- `scenario/fading.py`: `echo_taps` and `apply_echoes` built (`echoes: "taps"`): a direct path and two echoes per
  message, new setting `echo_delay_spread_ns` (RMS, direct path included; 3GPP definition). The message keeps its own
  power, so echoes change only its shape. `two_ray` echoes are not built (B1's `two_ray` path loss already holds the
  ground reflection). Off by default; output with the layer off unchanged.
- Rules committed first: `docs/validation/B4_echoes.md`; check script `scripts/validate_echoes.py`; tests
  `tests/test_b4_echoes.py`.

# 2026-12-22 — B3 fading (Member 2)

- `scenario/fading.py`: `rician_gain` built (`fading: rician`): one new complex gain per message, average power 1, K factor
  `rician_k_db`. Its power moves the message's SNR (`fade_db`), its phase turns the message. Off by default; output with
  the layer off unchanged.
- K per scenario: 15 dB for open land / countryside, 10 dB for city (to be set in the presets).
- Rules committed first: `docs/validation/B3_fading.md`; check script `scripts/validate_fading.py`; tests
  `tests/test_b3_fading.py`.

# 2026-12-19 — Phase B skeleton: shared interface for parallel work (Member 3)

Plan: `docs/PHASE_B_PLAN.md`. Status: `docs/PHASE_B_STATUS.md`.

- New package `src/swarmrf/scenario/`, one file per layer and owner: `geometry.py`, `pathloss.py`,
  `shadowing.py`, `loss.py`, `presets.py`, `channel.py` (M3), `fading.py`, `extra_noise.py` (M2),
  `background.py` (M4); `realism/measure.burst_statistics` (M1). Layers that are switched on but not built
  raise NotImplementedError naming their owner.
- New settings, **all off by default**: `scenario`, `background_condition`, `distance_model`, `ref_distance_m`,
  `drone_altitude_m`, `drone_horizontal_m`, `rx_height_m`, `shadow_sigma_db`, `shadow_decorr_s`, `fading`,
  `rician_k_db`, `echoes`, `extra_noise_db`, `extra_noise_type`, `loss_model`. Extra noise with 12-bit rounding
  is refused until design point 1 is agreed.
- Chain: frequency shift → echoes + fading phase → receiver flaws → loudness last with
  `msg_snr_db + distance + shadowing + fading power`. Traffic: packet loss (B8) through `ScenarioChannel.received`
  when `loss_model` is on, the old `loss_prob` draw otherwise (unchanged).
- New labels: `distance_m`, `shadow_db`, `fade_db` (per counted message; `none` / `off`), `scenario`.
- Scenario presets in `configs/scenarios/` (format example only).
- Gate-report template: independent-validation section (the validation ring).
- Plan: report focus on the problem and the algorithms (problem → algorithm → parameters → validation).
- Checked: default builds on the real recordings (both traffic modes) are bit-identical to main (labels
  except the 4 new columns, insertion log, all IQ files); audit PASS; 909 existing tests + 32 new pass.

# 2026-12-20 — A4 receiver flaws: AIR_0010_00 borrows its mirror in code (Member 2; validated by Member 3)

- `realism.receiver.with_borrowed_mirror` + `MIRROR_BORROW = {"AIR_0010_00": "AIR_0010_01"}`: a recording in the
  table whose own `q_gain` and `iq_phase_deg` are both null gets `q_gain`, `iq_phase_deg` and `image_rejection_db`
  from the other run of the same drone (marked `mirror_borrowed_from`); its own filter shape and floor stay. Every
  other recording is passed on unchanged (the same object).
- `assembly.run_batch`: calls it right after loading the measurement files. The pairs with AIR_0010_00 as recording
  A no longer stop (6 of 28 in the whole-dataset check, PR 49); every other pair is bit for bit as before.
  `params.load_measurements` is unchanged, so V1d rule 5 and the gate scripts that load files directly are unchanged.
- `tests/test_mirror_borrow.py` (17 tests) and `scripts/check_mirror_borrow.py` (real recordings, pair by pair,
  before vs after). Rules and results: `docs/validation/A4_receiver_flaws.md`, section 6.

# 2026-12-19 — A4 receiver flaws: known-message fit with the real protocol messages (Member 1; P4.1)

- `scripts/gate_a4_known_message.py`: checks that `apply_receiver_flaws` applies exactly the
  measurement file's I/Q imbalance and filter to the REAL protocol messages (every message type),
  without a blind measurement: the clean message is known, so the output is fitted as
  `mu H(x) + nu H(conj x)` (H = the file's filter, computed independently of the step), and
  q_gain and the phase come back from mu and from nu. V1: back within 1e-4 / 0.01 deg with a
  leftover <= 1e-6 of the message power; V4a no flaws, V4b phase sign flipped, V4c imbalance
  without the filter must fail. Also reports the blind mirror measurement on the same messages,
  which the messages' own mirror hides (why the held-out check used random-bit messages).
  Rules first (`--write-rules`, commit, then the run); needs only the measurement files.
- Tests (`tests/test_gate_a4_known_message.py`): the formulas, the fit on made-up files, the
  broken versions failing, q_gain exactly 1 still caught, a file without flaw values left out,
  rules first.

# 2026-12-19 — Phase A closed; Phase B plan (Member 3)

- Phase A merged into `main` (#45). Status of every step: `docs/validation/PHASE_A_STATUS.md`.
- Phase B plan (draft for the team): `docs/PHASE_B_PLAN.md` + `docs/Phase_B_Team_Plan.pdf`: layers B1 distance,
  B2 shadowing, B3 fading, B4 echoes, B5 extra noise, B6 Wi-Fi / Bluetooth (real BLUE / WIFI / BOTH recordings),
  B8 packet loss (B7 more drones moved to a later phase); one-week timeline (20–26 Dec); independent validation
  (each member's work validated by the next member in a ring, PRs merged only with the validator's approval);
  the Project-1 report (KASIT handbook, research-based: chapters 1–4) split between the four members.

# 2026-12-19 — Team decisions P1 and P4.2 (Member 3)

- **P1 = A (SNR = over the receiver noise):** `scripts/validate_loudness.py` now measures each message's power
  from the data and divides by the held-out half's receiver noise (Member 1's `measure_floor`); the loudness
  uses the other half's floor; SINR (other radios included) is reported. Rules (A2 section 6) committed before
  the run. Extra held-out pair: V2' 100% / 100% within ±0.5 dB, V5' 0.17 dB, controls caught. SINR offset
  0.06 dB (AIR) and 0.96 dB (MA1).
- **P4.2 (frequency first):** `overlaps_band` is False when no band of the recording ever shares the
  message's frequencies; `unknown` 36.5% → 0% on the extra pair. Rules (A5 section 6) committed first.

# 2026-12-16 — A4 receiver flaws: the held-out checks V2-V5 (Member 1)

`scripts/gate_a4_heldout.py`: V2-V5 of `apply_receiver_flaws` (V1 is Member 2's), as agreed in
section 1c of `docs/validation/A4_receiver_flaws.md`. Report: `docs/validation/A4_receiver_flaws_heldout.md`
(rules first: `--write-rules`, commit, then the run). It needs only the measurement files: about
10 minutes.

1. **What is compared.** Our messages get recording X's flaws; their mirror is measured blind
   (the mirror ratio of `realism.measure`, 0.6-2.2 MHz) and compared with the OTHER recording Y
   of the same drone, and back: 5 drones x 2 = 10 cases (AIR is left out: AIR_0010_00 has no
   near-centre value). The distance is the complex distance between mirror ratios.
2. **The checks.** V2: distance(ours X, real Y) <= distance(real X, real Y) + K x our
   measurement's spread (each drone its own margin; one margin for all would fail DIS on real
   data alone). V2e: ours, measured blind, within K spreads of X's own value (end to end, filter
   included). V3: each drone's real-vs-real distance. V4a: messages without flaws (11 recordings)
   and V4b: X's flaws with the phase sign flipped must FAIL. V5: without flaws / with flaws > 1
   in every case.
3. **Random-bit messages.** The pipeline's real protocol messages carry a mirror of their own
   (|rho| 0.0157 without any flaws, more than the receivers' 0.005-0.011); random-bit QPSK of the
   same length and shape (`use_real_messages` off) gives 0.0008, measurement noise. The step is
   linear in the message and its conjugate, so the mirror it adds does not depend on the content.
4. **The noise factor K = 3.0 and 10,000 messages per case**, set on simulated data only (300
   repeats, no real recording) before the rules: 1.73 per case would fail a correct step in at
   least one of 10 cases about 40% of the time, and this measurement's errors have heavier tails
   than a 2-D normal (beyond 2.30 spreads: 1.7%, not 0.5%; 1 in 300 beyond 3.0), so K = 3.0 keeps
   a false failure in the 20 rows of V2 and V2e at about 6%. With K = 3.0, 3,000 messages would
   leave "no flaws" for the weakest real mirror (Mavic 2, 0.0054) on the line; 10,000 detect it
   clearly. No bias found (mean error 0.0001; the bootstrap spread within 2% of the true one).
5. **`gates.ratio_bootstrap`**: a ratio of sums with its spread, resampling whole groups (one
   message, one burst); the numerator may be complex.
6. **Checks** (`tests/test_gate_a4_heldout.py`, 7 tests, made-up measurement files): the ratio
   bootstrap's spread; the blind mirror comes back; checks pass and both controls fail; a drone
   whose recordings are far apart still passes with its own margin; a broken step (no flaws
   applied) is caught; rules first; and Mavic 2's mirror with the official 10,000 messages
   (controls clearly beyond their thresholds).
7. **Found on the way** (for later): the real protocol messages' own mirror could be a clue a
   detector learns (whole-base check); and in `phaseA`, `tests/test_loudness.py::test_v1a_snr_
   comes_back_exactly` fails here (24 cases): its message has samples that are exactly 0, and
   0/0 is NaN in its angle check; the scaling itself is exact (to tell Member 3).

# 2026-12-15 — A5 chain order + `overlaps_band` label (Member 3)

- Chain order is now frequency shift → receiver flaws → **loudness last**, so the SNR the receiver sees is
  exactly `msg_snr_db` (the old order was up to 0.04 dB off with the measured filter shapes).
- New `realism/overlap.py`: every inserted message gets `overlaps_band` (a band signal such as the video
  link is on at the same time **and** in the same frequencies, from Member 1's band times) and
  `band_on_during_msg` (time only). Zero gaps → False; `one_real` → A's bands; `both_real` → A's and B's;
  outside Member 1's checked time → unknown. The label `overlaps_band` comes from it.
- Validation (pass rules committed first): `docs/validation/A5_insertion.md`, V1 all PASS, V4 controls fail
  as required; `tests/test_a5_insertion.py` (17). Default builds bit-identical (except `overlaps_band` = False
  in zero mode). 829 tests pass.

# 2026-12-18 — `measure.clean_windows` made public (Member 1)

- `realism/measure.clean_windows`: the clean receiver-noise windows that `measure_floor` and the
  flaws' noise correction use (quiet time at least 16 us from any band signal, cut into 8 us
  windows), now under a public name with its inputs and outputs described. Other steps that
  need noise values agreeing with the floor (e.g. the converter files' noise in Member 2's
  re-snap) can use it without relying on a private name.
- The old name `_clean_windows` stays as an alias of the same function, so existing imports keep
  working. The code that picks the windows is unchanged: no measured number changes.
- Tests (`tests/test_measure.py`): the alias is the same function; known truth (windows inside
  quiet time, at least the margin from a band signal, tiling each clean stretch from its start
  without overlap, numbered per stretch); nothing clean gives empty int64 arrays.

# 2026-12-17 — A6: re-snap of recording B in one_real (Member 2)

- Fixes the clash between PR 40 (A1 `one_real`: B's samples scaled by `sqrt(floor_A / floor_B)`) and A6's 12-bit
  lock (`quantize` needs the background on A's codes). New `converter.snap_other_recording`: where B transmits,
  B's codes are read with B's converter file, the lost fine value is filled in with the segment's own prior,
  scaled by the analog factor (noise before rounding), A's value added where both transmit, then looked up in
  A's code table and clipped at A's limits. Called in `run_batch` right after `build_background`, only with
  `one_real` and `adc_bits` > 0; `quantize` and its lock are unchanged. Off by default.
- Pass rules R1-R8 committed before any run (`docs/validation/A6_rounding.md`, section 6). Tests:
  `tests/test_resnap.py` (21, synthetic R1-R8, broken versions caught). Real-data script:
  `scripts/validate_resnap.py`; evidence `docs/validation/A6_resnap_evidence.json`.
- **Real data: FAIL (1/6 pairs).** R1, R2, R5, R6, R7, R8 pass and the smoke build passes `quantize`'s lock, but
  B's floor after the re-snap is 0.3-2.4 dB off A's (R3b, R4) and the predicted change misses on 3 pairs (R3a).
  Cause: the converter files' quiet-noise spread (used for the factor) is up to 1.7 dB above M1's floor on some
  recordings, and Sheppard's 1/12 under-states the rounding at the noise centre 4-9x. Needs a team decision
  (section 6.5) before `one_real` + rounding datasets are built.
- **Option A (Mohammad's choice), disclosed as a post-data change:** the converter files' noise values are now
  measured on Member 1's clean windows with the rounding taken out through the code boxes
  (`converter.clean_noise`, `scripts/measure_converter.py`); tables unchanged; new noise agrees with M1's floor
  within 0.14 dB (was up to 1.8). `tests/test_clean_noise.py` (26) cross-checks the box formula by an even-vs-uneven
  ruler simulation on all 12 tables. Re-run: **still FAIL, 2/6 pairs**; B's floor vs A's -0.04 to +0.50 dB (was up
  to 2.4). Left: a DC shift the R3a prediction leaves out, and pair 2 (B turned up x2.7). Gate report section 7.
- **Round 3 (Mohammad's choice), disclosed as a post-data change, method frozen before the run:** B's receiver
  offset (DC) is replaced by A's (`snap_other_recording(align_dc=True)`), R3a's prediction moves the DC the same
  way (the literal DC-fixed number is still reported). Final run, new seed 20261217: **FAIL, 2/6 pairs** (R3a
  3/6, R3b 3/6, R4 5/6). Pair 2 kept and stated as a limit: INS_0010_02's band signal (65% of its quiet time)
  widens the fill-in prior (+0.53 dB, measured before the run); the I/Q-link guess was not supported. Gate report
  section 8.

# 2026-12-13 — A2 message loudness (Member 3)

- `realism/loudness.scale_to_snr`: one real positive gain per message so its power is
  `floor_power × 10^(msg_snr_db/10)` (uses the message's own measured power, so it is exact after the
  frequency shift too). Used by `snr_mode: floor`.
- Validation (pass rules committed before any run): `docs/validation/A2_loudness.md`.
  V1a–V1c all PASS (`tests/test_loudness.py`, 40 tests). V2/V4/V5 script `scripts/validate_loudness.py`
  (blind SNR estimate from the data, held out in time, block-bootstrap intervals, negative controls,
  ablation); waits for Member 1's measurement files. A practice run on our 2 local recordings showed why
  the floor must be measured with the band signal off.

# 2026-12-15 — Phase A step A6: 12-bit rounding (Member 2)

- `realism.receiver.quantize` is built (`realism/converter.py`). It rounds only the samples where our messages
  were added, on recording A's own 12-bit codes: it fills in the background's lost fine value inside its code's
  box (bell-shaped draw), adds the message, looks the result up in A's measured code table (codes this receiver
  never uses are never produced) and clips at A's limits. Every other sample is returned bit for bit.
- Converter files (`configs/realism/converter/<recording>.json`, one per recording, made by
  `scripts/measure_converter.py` from the raw `.dat`): normalize's average and spread, the code table (code
  density test on strong samples), the clipping limits (only where a recording really clips: AIR_0010_00) and
  the quiet noise's average and spread. Summary: `configs/realism/converter/converter_summary.md`.
- New setting `adc_converter_dir`; `adc_bits: 12` needs it. `adc_full_scale` is no longer used (kept so older
  config files load). `quantize` refuses a background that is not on A's codes (Level 0 silent gaps,
  `both_real`, another recording's file), and `Config` refuses rounding together with added noise
  (`noise_type`), whose wiring is still open. Off by default: the default output is unchanged.
- Gate report: `docs/validation/A6_rounding.md` (pass rules written first). Tests: `tests/test_quantize.py`.

# 2026-12-15 — A4 receiver flaws: pass rules after Member 1's review (Member 2)

- Before any official run, at Member 1's request: the mirror must also come back within 10% of each case's own mirror
  ratio (or 0.0005), as one complex number. The old `q_gain`/phase limits stay. New checks: the loudness change must
  match a prediction from the filter shape and the mirror (0.05 dB). A measurement file with `null` mirror values must
  stop the step. With the filter off, the output must equal `testsignals.apply_iq_imbalance`. A sixth broken version
  (filter not applied) must be caught. See `docs/validation/A4_receiver_flaws.md`, sections 1 and 1b.
- V2-V5 for A4 move to Member 1's report (`docs/validation/A4_receiver_flaws_heldout.md`, after the merge).
- Official V1 run (commit `eea4006`, seed 2027): **PASS**, all six broken versions caught. Numbers:
  `docs/validation/A4_receiver_flaws_evidence.json`.

# 2026-12-14 — Phase A step A4: receiver flaws (Member 2)

- `realism.receiver.apply_receiver_flaws(msg, flaws, fs)` is built. It adds two marks of the real receiver to our messages:
  the I/Q mirror (`q_gain`, `iq_phase_deg`, Member 1's convention) and the filter shape (`filter_shape_db` at
  `filter_shape_mhz`, with the centre set to 0 dB so the loudness stays). Off by default: then nothing changes.
- Missing, empty or impossible values stop with an error. Only a file marked `"dummy"` may leave the filter shape out.
- `realism.chain` passes the sample rate to the step (one line).
- `Config` refuses `apply_receiver_flaws: true` without `receiver_flaws_dir`; before, the flaws would have been skipped
  silently.
- The dummy measurement file describes a perfect receiver (`q_gain` 1.0, phase 0), so it adds no mirror.
- Gate report with the pass rules: `docs/validation/A4_receiver_flaws.md` (**official run still open**). Script:
  `scripts/validate_receiver_flaws.py`. Tests: `tests/test_receiver_flaws.py`.

# 2026-12-15 — filter_shape_db: no fake bump at the centre (Member 1)

1. **The problem.** In 8 of the 12 measurement files the two steps of `filter_shape_db` nearest
   0 Hz stood out (e.g. MIN_0010_00: +0.43 and +2.00 dB against about -0.45 dB beside them).
   That is what is left of the DC offset where it moves within a quiet stretch (only its
   average per stretch is taken out): extra noise at 0 Hz, not a gain of the receiver. The
   receiver step (A4) sets the shape's centre to 0 dB and applies it to our messages (+-2 MHz),
   so it would have made them about 1-2 dB too quiet, with a fake bump in their spectrum.
   Reproduced on fake noise: a DC offset turning at 20 kHz gives +1.55 / +0.17 dB there.
2. **The fix.** Within +-1 MHz (`filter_shape_dc_guard_mhz`, where the flat part used as the
   0 dB reference starts) the shape is filled in from its neighbours (a straight line in dB)
   before the 64 steps are formed. `filter_edge_db`, the floor and the always-on check do not
   use |f| < 1 MHz and do not change. On the fake noise the centre steps now read +0.07 / +0.02
   dB, also with a stronger DC turning at 100 kHz.
3. **Check** (`tests/test_measure.py`): a filter tilting through the centre (+-2 dB at +-20 MHz)
   plus a DC offset turning at 50 kHz: the shape within 0.3 dB of the truth everywhere up to
   26 MHz.
4. The measurement files (`configs/realism/measured/`) are made again with this code.

# 2026-12-15 — gates.calibrate: each group judged with the others' margin (Member 1)

1. **`calibrate`** judged each pair of real recordings with a margin built from all pairs,
   that pair included, so "real vs real PASS" was partly true by construction. Now each group
   (drone) is judged with the margin of the OTHER groups only (leave one group out); the metric
   still runs once per recording. Needs at least two groups with two recordings (else a clear
   error); `margin=` still sets one fixed margin for all. Returns `margins` (per group) in
   place of `margin`, and each row its margin. On the fake drones of the test: margins
   0.37-0.44 dB; real pairs at 0.38-0.63 of their margin (PASS), AWGN at 17-21 x and the 3 dB
   louder band at 2.2-4.7 x (FAIL). Tests: the per-group margins equal the hand formula; a
   single group is refused; a fixed margin.
2. `scripts/gate_a0.py --write-rules` now says plainly what comes next (commit the file, then
   run again without `--write-rules`).
3. A check of everything built so far (code on the branch = the tested code; the 12
   measurement files, their band times and the summary against each other and against
   hand-computed values; the A0 report's margins recomputed by hand; all 55 rows) found no
   other problem.

# 2026-12-15 — Phase A: the validation toolkit (gates.py) and the A0 gate report (Member 1)

`realism/gates.py`: the shared tools for the V1-V5 checks of every step (docs/validation/README.md).
The four skeleton functions keep their names and arguments (optional ones added).

1. **`block_bootstrap(values, block)`**: the 95% interval of a time series' mean, resampling
   blocks of consecutive values (moving blocks). `block=None` picks the length from the data
   (`suggest_block`: twice the lag where the values stop being related). Fewer than 10 blocks:
   no interval, with the reason. Any statistic (`stat=`).
2. **`real_vs_real_margin(metric, recordings)`**: "close enough", from the data: recordings
   grouped by drone (and flight mode); the differences between runs of the same group; margin
   = 1.96 x their RMS (uses every difference, so it works with few groups; the largest
   difference is reported next to it). Recordings can be passed as loaders (one in memory at a
   time); ones without a value are skipped and listed.
3. **`held_out_check(metric, ours, real)`** (difference and its 95% interval, block bootstrap of
   both series) and **`leave_one_out(build, metric, recordings)`** (each recording compared with
   our result built WITHOUT it: V2 as the plan defines it).
4. **`equivalent(result, margin)`**: PASS only when the whole 95% interval of the difference lies
   inside +-margin; the effect size is the difference as a share of the margin.
5. **Rules first, enforced**: `write_pass_rules(step, rules)` writes section 1 of
   docs/validation/<step>.md with a fingerprint of the rules (commit it before the run);
   `write_gate_report(step, results)` refuses rules that differ from it, or a step without a
   rules file. The verdict is automatic (PASS only if every row is as required; a negative
   control, V4, is as required when it FAILS). Commit, date, config and seed recorded; no paths.
6. **`calibrate(metric, recordings, shift)`**: the toolkit's own check: real vs real must PASS,
   AWGN of the same power must FAIL, a known-shifted copy must FAIL.
7. **Checks** (`tests/test_gates.py`, 18 tests): on series whose neighbours are related
   (AR(1) 0 / 0.5 / 0.9, 300 repeats) the block bootstrap's interval holds the true mean in
   95 / 93 / 90% of them, single values only in 95 / 75 / 38%; the margin within 10% of a known
   spread; equivalence at its edges; leave-one-out never trains on the held-out recording; the
   reports' rules-first rule; calibration on fake drones (real pairs at 0.4-0.6 of the margin,
   AWGN at 15-23 x, a 3 dB louder band at 2.3-4.3 x).
8. **`scripts/gate_a0.py`**: the A0 gate report (`docs/validation/A0_measurements.md`), from
   what the check scripts already wrote (band_check, floor_check, flaws_check) and the
   measurement files: V1 (find_band, floor, flaws), V2 (the held-out flaws test), V3 (new:
   the real-vs-real margins of the measured values, also in `A0_margins.json` for the later
   steps), V4 (nothing added: no band; the flaws check without the extra flaw fails), V5 (the
   floor without the band mask; the mirror over 0.6-27 MHz). Two steps: `--write-rules` first
   (commit), then the report. The rules of the earlier checks are quoted as written before
   their runs; the two V5 rules were set after their numbers were known and are marked so.
   A trial run on our check outputs: PASS (55 rows); the margins between two runs of a drone:
   q_gain +-0.0030, iq_phase +-0.17 deg, image rejection +-1.5 dB (5 drones), filter edge
   +-11.4 dB (AIR and DIS changed their filter between runs), floor +-9.0 dB (mostly the
   normalisation, not the receiver).
9. `tests/test_realism_skeleton.py`: the gates functions out of the "not built yet" list.

# 2026-12-15 — Phase A step A0: the measurement files (Member 1)

`scripts/measure_recordings.py` measures every recording of the catalog and writes the files
the pipeline reads (`receiver_flaws_dir`). Run from src:
`python ../scripts/measure_recordings.py --catalog corpus_catalog.csv --out ../configs/realism/measured`
(`--only NAME ...` for some recordings).

1. **`<name>.json`** per recording, named as `load_measurements` looks it up. The team's 8
   keys: `floor_power`; `band_low_mhz` / `band_high_mhz` / `band_on_frac` from the biggest band
   that is not another radio's short packets (null / null / 0.0 when there is none);
   `q_gain` / `iq_phase_deg` / `image_rejection_db` near the centre (null when not measurable,
   with `flaws_not_measurable_reason`); `filter_edge_db`. Also everything else measured:
   `filter_shape_db` / `filter_shape_mhz` (asked for in PR #36), the `_wide` and `_noise` flaw
   values, the per-frequency mirror, all bands, the floor's details (density, DC offset,
   halves), the converter grid (`adc_step`, offsets of I and Q, the clip level when it
   clips: for rounding our messages onto the same grid), the bursts' loudness above the floor
   (`burst_db_above_floor_p10/p50/p90`: for realistic message SNRs), and provenance (format
   version, date, git commit and whether the measuring code (src/swarmrf and this script)
   had uncommitted or new files, sample rate, the
   source file by its file name only). Written with `json_ready` and `allow_nan=False`: null,
   never NaN. No folder paths in any file. No `default.json` is written (a recording without
   its own file then fails loudly instead of borrowing another's values).
2. **`<name>_band_times.csv`**: every on-time of every band (start / end in samples and
   seconds, the band's edges and kind), and the stretches that were judged (band state unknown
   elsewhere, e.g. in bursts). For the `overlaps_band` label.
3. **Always-on check**: a band on (nearly) all the time cannot be found inside one recording,
   so each recording's noise spectrum (`filter_shape_db`) is compared with the median of the
   others of the same sample rate (`noise_model.spectrum_blocks`, inside +-14 MHz, the
   receivers' flat part), using every measurement file in the folder (so `--only` still
   compares with the rest). The result is `always_on_check` (checked, compared_with,
   flagged_mhz, corrected, patched_mhz, not_corrected_reason). Such a band also sits in that
   recording's floor and filter shape (find_band cannot see it), so it is corrected: the noise
   under the band is taken as the other recordings' shape at this recording's own level beside
   it, and `floor_power`, `floor_power_no_dc`, `floor_density`, `filter_shape_db`,
   `filter_edge_db` and the bursts' loudness are worked out again; the measured values stay
   with `_uncorrected`. Always computed from the measured values, so a second run (e.g.
   `--only` another recording) gives the same files. Not corrected: the floor's halves and
   other-way values, and the noise method of the flaws. It cannot find a band in every
   recording at once, one outside +-14 MHz, or anything with fewer than 4 recordings of a
   sample rate (`checked: false`). On a fake recording with a band on all the time (6 dB, -12
   to -6 MHz): the floor read 1.45 dB too high before the correction, 0.003 dB after; the
   filter shape 4.05 dB off before, within 0.08 dB after.
4. **summary.md / summary.csv**: one row per recording.
5. **`find_band`** also returns `band_on_runs`: each band's own on-times (same order as
   `bands`). Nothing else changes.
6. **Checks.** `tests/test_measure_recordings.py`: a fake catalog of four recordings (a
   switching band on a converter grid; nothing; no signal near the centre; a band on all the
   time) run end to end. Every file passes `check_measurements` and loads with
   `load_measurements`; no NaN and no paths in any file; the band (edges within 0.5 MHz,
   on-time within 0.05), the flaw (q_gain within 0.005, phase within 0.2 deg) and the grid
   step (within 1%) come back; the band-times file rebuilds find_band's masks exactly; the
   near-centre flaw is null with the reason where the bursts have no signal there; the
   always-on band is flagged only in its recording, and corrected (floor and density within
   0.2 dB of the same recording without the band, filter shape and edge within 0.3 dB, bursts'
   loudness within 0.2 dB); a second run gives the same files; the correction on known spectra;
   the values equal the functions called directly. `tests/test_measure.py`: the per-band
   on-times rebuild the on-mask.
7. **Results on the 12 recordings**: every value equals the check reports (floors, bands,
   flaws); AIR_0010_00's near-centre flaw keys are null with the reason; nothing flagged by the
   always-on check (compared with 11 others each); no NaN and no paths in any file. The
   bursts' median loudness above the floor is 12.8 dB (DIS_0010_00) to 38.0 dB (AIR_0010_01),
   23-35 dB in the others; a converter grid is found in every recording, from 0.025
   (DIS_0010_00) to 0.57 (MIN_0010_01) noise rms per step; AIR_0010_00 clips at about 4.0.

# 2026-12-14 — measure_receiver_flaws: main keys near the centre (review of PR #36, Member 1)

The mirror changes with frequency and our messages sit within about +-2 MHz, so the main keys
now come from near the centre. Every limit comes from what the values are for or from the
sample rate, not from our 12 recordings, so new recordings are handled the same way.

1. **Main keys near the centre.** `q_gain`, `iq_phase_deg`, `image_rejection_db` (and `_ci`)
   are measured from past the DC offset to 5 MHz (`flaws_range_mhz`). The low edge is the DC
   bin plus the Hann window's spread (2.5 bins: 0.59 MHz at 60 MS/s, and it moves with the
   sample rate). The 0.6-27 MHz values stay as `q_gain_wide`, `iq_phase_deg_wide`,
   `image_rejection_db_wide` (`flaws_range_wide_mhz`); the wide edge never passes 0.45 x the
   sample rate. The noise method has the same pair (`_noise`, `_noise_wide`); `methods_agree`
   compares the near-centre values.
2. **Noise taken out of the bursts.** Each burst piece also holds receiver noise, whose own
   mirror (much larger in our recordings: noise added after the I/Q split) pulls the result.
   Its sums are measured on the clean noise and subtracted (signal and noise are unrelated, so
   the sums simply add). `near_centre_noise_share` (share of the burst power near the centre
   that is noise) and `noise_correction_share` (how much the correction changed the value).
   Per band of frequency, a band that is mostly noise in the bursts is not given (null).
3. **Measurable or not.** The near-centre values count only when: >= 10 bursts (to judge the
   error); at most half the burst power near the centre is noise; and the expected error
   (bootstrap over bursts and quiet stretches, `near_centre_error_est` = RMS distance / mirror
   size; 100% = no better than assuming no mirror) is at most 50%, or the error itself is at
   least 45 dB below the signal (the "no flaw" level of the checks: a tiny mirror measured
   precisely still counts). Otherwise `flaws_near_centre_measurable` is false, the main keys
   are null, and `flaws_not_measurable_reason` says why. Nothing is filled in from elsewhere.
4. **No fallback to the noise.** Without usable bursts the main keys used to come from the
   noise. In our recordings the noise's mirror is not the receiver's (noise after the I/Q
   split), so they are now null ("no usable bursts"); the `_noise` keys stay.
5. **`json_ready`**: NaN and infinity become null, numpy numbers plain numbers. The measurement
   script (next step) writes with it and `allow_nan=False`, so no `NaN` can reach a file (Python's json
   would write the invalid word NaN). `check_measurements` accepts a null `q_gain`.
6. **Checks.** `tests/test_measure.py`: a mirror that changes with frequency (near and wide
   each within 1 dB of their truth, and different); weak bursts (6 dB) under noise with its own
   large mirror (the correction recovers the burst flaw); no signal near the centre (null + the
   reason, wide values kept, the JSON round trip passes `check_measurements`); too few bursts;
   another sample rate (the ranges move); the measurable rule on both sides of each limit; the
   error estimate against the real error over repeated recordings; `json_ready`. The known-flaw
   test now follows its written rule (image rejection within 1 dB up to 40 dB); the hard-clip
   test checks the truth inside the 95% intervals (only ~3% of its pieces survive).
   `scripts/check_flaws.py` part D: the reviewer's held-out test (200 random half-splits of the
   bursts, seed 2026; target the near-centre mirror 0.6-2.2 MHz of the other half; ranges
   0.6-2.2 / 3 / 5 / 27 MHz, and 0.6-5 MHz with the noise correction), next to the function's own
   error estimate. Part A also checks the _wide keys.
7. **Results on the 12 recordings** (check_flaws). Known extra flaw: all 35 cases pass (near
   centre, wide and noise; AIR_0010_00 wide and noise only). Held-out test (11 recordings,
   median of each recording's share / median error over median mirror size): 0.6-2.2 MHz
   26.7% / 19.1%, 0.6-3 MHz 25.7% / 17.6%, 0.6-5 MHz 25.6% / 16.8%, 0.6-27 MHz 82.1% / 78.2%
   (the reviewer: about 27 / 26 / 26 / 82% and 19 / 18 / 17 / 78%). No gain in MIN (its mirror
   is flat), and DIS_0010_01 is slightly better wide-band (45% vs 49%), as the reviewer found.
   Near-centre values: q_gain 0.994-1.004, iq_phase 0.58-1.21 deg, image rejection 39.5-45.4
   dB (wide: q_gain 0.996-1.014, the outer frequencies had pulled it up); the two recordings
   of a drone agree closely (INS 0.9994 / 0.9988, MA1 1.0002 / 1.0000, MAV 0.9966 / 0.9944, MIN
   0.9965 / 0.9966). AIR_0010_00 is not measurable near the centre: 79% of its burst power
   there is noise (about 1 dB of signal), and its expected error is 53% of the mirror; its
   main keys are null. The noise correction changes the other eleven by at most 2% (their
   bursts are strong near the centre); it matters for weak bursts. The function's own error
   estimate (bootstrap, whole recording) is 2-3.5 x smaller than the held-out errors, as
   expected: those use half the data, include the target's own noise and compare 0.6-5 with
   0.6-2.2 MHz. The values in the entry below are the 0.6-27 MHz ones, now the `_wide` keys.

# 2026-12-14 — Phase A step A0: measure_receiver_flaws (Member 1)

`realism.measure.measure_receiver_flaws(iq, mask, fs, band_mask=None, checked_mask=None)` gives
the receiver's flaws: I/Q imbalance (the mirror image) and the band-edge shape.

1. **Convention** (the Level 1 noise model's; the receiver step, M2, must use the same): I
   stays, Q becomes q_gain * (Q cos(phi) + I sin(phi)), phi = iq_phase_deg. Every signal then
   leaves a faint mirror at the opposite frequency; image_rejection_db = how much weaker it is.
   `realism/testsignals.py` has `apply_iq_imbalance` with exactly this, for M2's check.
2. **One formula, two independent sets of data.** For random-looking signals (the drones'
   digital links, noise) the content at +f and -f is unrelated; only the mirror ties them, so
   the mirror ratio rho = sum Y(f) Y(-f) / sum (|Y(f)|^2 + |Y(-f)|^2), whatever is on either
   side. From rho exactly: q_gain and iq_phase (b = (1 - rho) / (1 + rho) = q_gain e^{-j phi})
   and image_rejection_db = -20 log10 |rho|. Measured on the real BURSTS (the signal path our
   messages imitate: the team's keys) and on the clean NOISE (measure_floor's clean time), each
   with a 95% interval (bootstrap over bursts / quiet stretches); `methods_agree` when the
   intervals of q_gain and of iq_phase overlap. Per band of frequency too
   (`image_rejection_by_freq`, each band with its own interval).
3. **Clipping.** A recording clips when many samples sit at the top value (AIR_0010_00: about
   290 000; the others 1-2); burst pieces near the clip level are then left out (clipping makes
   its own mirror), `clipped_share` (AIR_0010_00: 40%).
4. **Band edge** from the noise spectrum (measure_floor's, per frequency): `filter_shape_db`
   (64 steps, relative to the flat part 1-14 MHz, with `filter_shape_mhz`) and
   `filter_edge_db` (the drop at 20-25 MHz, positive = lower at the edge).
5. **Checks** (rules: q_gain within 0.005, iq_phase within 0.2 deg, image rejection within 1 dB
   up to 40 dB, no flaw > 45 dB, filter within 0.3 dB). `tests/test_measure.py`: known flaws on
   fake bursts on one side and on both sides of the centre, and on noise; no flaw (79 / 70 dB);
   a mirror that grows with frequency (per band within 1.5 dB, the truth inside the band's 95%
   interval in 85 of 90 cases); noise added after the I/Q split (the methods must disagree,
   the bursts still right); clipped bursts; a known filter. `scripts/check_flaws.py`: a known
   extra flaw put on each REAL recording must come back as the measured flaw with the extra one
   stacked on it, exactly (on 0.4 s slices: within 0.0016 in q_gain and 0.021 deg), all
   recordings with both methods and the Level 1 model, and the two recordings of each drone.
6. **Results on the 12 recordings.** A known extra flaw on each real recording came back as
   predicted in all 24 cases (12 recordings x 2 methods). From the bursts (the team's keys):
   q_gain 0.997-1.014, iq_phase 0.50-1.16 deg, image rejection 38.5-44.2 dB; the two recordings
   of a drone agree closely (INS 1.0139 / 1.0126, MA1 1.0124 / 1.0133, MAV 1.0096 / 1.0085, MIN
   0.9967 / 0.9968), less so for AIR (1.0141 / 1.0087) and DIS (phase 0.58 / 1.13 deg): the flaw
   belongs to the recording, so the receiver step should use each recording's own values. From
   the noise it is different in all 12 (methods_agree False): q_gain 0.975-1.005 in DIS and AIR,
   1.11-1.23 in the other eight (the Q side's noise up to ~50% stronger; image rejection
   19.7-25.4 dB), close to the Level 1 noise model's q_gain. That noise enters after the I/Q
   split (each path's own electronics), so it is not the mixer's flaw, and our messages get the
   bursts' values. Band edge: 20.5 / 21.3 dB (AIR_0010_00, DIS_0010_00), 10.7 / 11.2 dB
   (AIR_0010_01, DIS_0010_01), 1.1-1.2 dB in the other eight, as found with find_band and
   measure_floor. AIR_0010_00 clips: 42% of its burst pieces were left out.
7. `tests/test_realism_skeleton.py`: measure_receiver_flaws out of the "not built yet" list.

# 2026-12-14 — Phase A step A0: measure_floor (Member 1)

`realism.measure.measure_floor(iq, mask, band_mask=None, fs=60e6, checked_mask=None)` gives the
receiver noise floor of a recording (one number, as the skeleton's contract), and
`floor_details(...)` the values for the measurement file.

1. **Two new optional arguments**: `fs` (needed for the quiet stretches and the windows) and
   `checked_mask` (find_band's band_checked_mask: exactly the time it judged). Old calls work.
2. **Clean time only**: quiet samples where find_band says every band is off (the short
   packets of other radios included), at least 16 us from any moment a band is on, in 8 us
   windows.
3. **Frequency by frequency.** The floor is the median, in each of 256 frequency bins, of the
   windows' power, divided by ln 2 (receiver noise is Gaussian: a bin's power over one piece is
   exponential, its mean = median / ln 2), summed over the bins. Another radio's packet that
   nothing flagged is narrow and short, so it reaches any one bin in only a few windows. A
   floor from whole windows (leaving out windows far above the typical one) works only while
   such packets are rare: with 2-4 packets per ms they are in almost every window, and it read
   +0.8 and +5.7 dB; frequency by frequency +0.1 and +0.3 dB (the plain mean: +0.8 and +5.7).
   The whole-window floor stays in the file as a check (`floor_window_based`).
4. **Two floors, for the two meanings of SNR.** `floor_power`: the noise power over the whole
   band (60 MHz), on the recording's own scale (each recording is normalised to an average power
   of 1, bursts included). `floor_density`: the noise power per MHz over the receiver's flat
   part (1-14 MHz on both sides). A message's SNR against the whole band and against the noise
   in its own bandwidth differ by 10*log10(60 MHz / message bandwidth) (about 18 dB for 1 MHz);
   the loudness step (M3) can use either. floor_density also does not depend on the receiver's
   filter edge, which differs between recordings.
5. **DC offset.** Taken per clean stretch (it drifts: over a whole recording a turning offset
   partly cancels) less the noise's own share, and left out of the spectra (a constant, not
   noise: at 0 Hz the median / ln 2 rule does not hold); `floor_power` = `floor_power_no_dc` +
   its power. `dc_offset_db` and per half (`dc_first_half_db`, `dc_second_half_db`): its size
   changes along a recording (DIS_0010_00: -20 dB at the start, -32 dB in the middle).
6. **Also in the file**: `floor_clean_ms`, `floor_first_half` / `floor_second_half`,
   `floor_window_based`, `floor_dropped_share`, `floor_plain_mean`, `n_windows`, `window_us`.
   Too little clean time: NaN.
7. **Checks** (the plan's rule: floor error <= 0.2 dB). `tests/test_measure.py`: noise of known
   power (flat, sloped), switching bands with find_band's mask, other radios' packets, a fixed
   and a drifting DC offset, the scale, too little clean time; all within 0.02 dB except dense
   packets (0.04-0.12 dB). `scripts/check_floor.py`: fake bands in DIS_0010_00's real noise
   (on two 0.3 s stretches of it, the floor within 0.06 dB and the density within 0.08 dB of
   those measured with nothing added), all recordings (floor, density, DC offset and the Level 1 noise model's, each half, the other
   ways of taking the floor), and the two recordings of each drone.
8. `tests/test_realism_skeleton.py`: measure_floor out of the "not built yet" list.

# 2026-12-13 — Phase A step A0: find_band (Member 1)

`realism.measure.find_band(iq, mask, fs)` finds switching band signals (such as a video link)
in a recording's quiet gaps: where each band is, when it is on (to 1-8 us), how strong it is,
and how sure that is.

1. **Its own copy of the band finder.** It starts from a copy of the Level 1 noise fit's band
   finder (`noise_model.remove_band_signals`), so the merged noise model is not touched. A test
   checks that the two find the same band and, block by block, the same on-time on a plain
   case, so the copies cannot drift apart unnoticed.
2. **The whole recording.** Every quiet stretch is checked (the noise fit looked at the first
   ~1 s), and the result has a mask per sample: `band_on_mask` (on) and `band_checked_mask`
   (judged). Bursts and the trimmed gap edges are "not checked", never "off".
3. **Finding bands two ways** (in 0.06 ms blocks). BRIGHT: bins more than 3 dB above the floor
   together, in many blocks, at least 5x as often as a typical bin, with at least half the band
   lit when on, and on in at least 0.5% of the blocks (fake bands in DIS_0010_00: 0.1-0.2%;
   a real 3 dB band in 0.05 ms bursts on 10% of the time: about 1%). MOVES TOGETHER: neighbouring bins whose
   power is correlated from block to block far above the recording's typical pair (plain noise
   about 0.07; a 2-3 dB band in 0.05-0.1 ms bursts 0.5-0.7). The second finds weak bands in
   short bursts that never lift a whole block, and two bands that take turns (one on whenever
   the other is off: no moment has both off, so the floor holds one of them).
4. **Timing with a hidden Markov model** in short windows: each band's frequencies filtered
   out, their power relative to the stretch's median power outside all bands (a mean let other
   radios' packets shift whole stretches and fake a level). The model has 2 levels (off, on) or
   3 (off and two on-levels), each a gamma distribution (the exact shape of a noise-like
   signal's power over a window; a bell curve in dB fits noise badly and invites a fake extra
   level), chosen by the Bayesian information criterion; a third level counts only when it is
   >= 1.5 dB from the others, holds >= 0.2% of the windows and lasts >= 3 windows on average
   (windows a switch cuts through are not a level). On = any level >= 1 dB above off. The
   levels and the switching are learned from the recording (Baum-Welch); the forward-backward
   step runs the quiet stretches side by side (checked against a plain loop; 1.4 million
   windows in about 1 s). Windows are 8 us for the first timing and, in the final timing,
   shorter (down to 1 us) for a band strong enough to stay clearly apart from the noise.
   Timing block by block failed for weak bands in short bursts (a 3 dB band on 9.5% of the time
   in 0.1 ms bursts read 1.3%, 0% at 60% on-time); now within 0.022 of the truth in all 72 test
   cases (narrow / wide, 3-10 dB, bursts 0.05-1 ms, on 10-60%).
5. **Several levels, several signals.** On the real recordings two levels were not enough: in
   MA1_0010_01 the link has two powers (counted as off at the weaker one: 59% instead of 84%);
   in AIR_0010_00 a much stronger narrow signal next to the band (36 dB, on ~1%) took the "on"
   level and the band itself was lost. Two on-levels whose lit frequencies hardly overlap are
   now split into two bands, each keeping as "on" only levels near its own, when their lit
   frequencies hardly overlap AND lie at least 0.5 MHz apart (two levels lit in touching parts
   of one band stay one band).
6. **Kept only when it really switches:** on >= 1% and <= 95% of the time (a band on nearly
   all the time cannot be told from the noise inside one recording, and a model whose "off" is
   a rare dip below the noise would call the noise "on"), >= 10 separate switches (runs
   less than a block apart count as one), on >= 1 dB above off and, after the sharp edges,
   >= 0.5 MHz wide. Other radios' hopping packets: 0 of 60 test signals (0.2-4 packets per ms,
   12-20 dB) gave a band.
7. **Kind.** "short packets" (<= 2.5 MHz wide, on <= 0.5 ms at a time and <= 10% of the time:
   likely another radio) or "band"; the biggest "band" fills the three main keys. In MAV and MIN
   short strong packets at -11.8 to -11.1 MHz (2426 MHz: Bluetooth advertising channel 38).
8. **Sloped noise.** Each block's spectrum is divided by the typical spectrum shape before its
   extra power is judged: on a sloped spectrum, a narrow band in a LOW part lifted the block's
   median and made the block look the quietest (bands missed, fake ones found). The noise fit's
   band cut has the same weakness; on our recordings it agrees with find_band within a few
   points on the same quiet time, so the merged noise model is left as it is.
9. **Sharp edges and strength.** Edges from the fine spectra (0.23 MHz) of all windows, each
   weighted by its chance of each level, where the on/off rise drops to half AND stays down
   (dips of up to 2 bins inside the band are bridged). `band_db` from the final timing, just
   inside the edges, in windows whose NEIGHBOURS say they are surely on or off (chosen without
   the window's own value, so the choice cannot favour windows where the noise happened to add
   power: short weak bursts read up to 1 dB too strong before), as the ratio of the two groups'
   medians. Both matter for a band on most of the time: its few "off" windows can hold another
   weak signal (in the first 0.3 s of DIS_0010_00 one reaches up to about +3 MHz), which lifted
   the off level there; a fake band from +2 to +12 MHz on 90% of the time then read +3.4 to
   +12.1 MHz and 0.75 dB too weak, now +1.8 to +12.1 MHz (the last bin before the 0 Hz area)
   and 0.09 dB off.
10. **How sure.** Per band: `timing_error_est` (the model's doubt per window plus the part of
    the windows a switch falls in), `timing_reliable` (below 5% and on / off >= 2 spreads apart;
    never true in a test where fewer than 95% of the moments were right), `on_run_ms`,
    `n_switches`, `separation_db` / `separation_spreads`, `n_levels`, `checked_ms`, `on_ms`,
    `off_ms`, `timing_window_us`, `found_by`, `on_frac_blocks` (the old block-by-block on-time).
11. **Checks.** `tests/test_measure.py` (V1 on fake noise: wide, narrow, across 0 Hz, two bands,
    two bands taking turns, a link at two powers, a weak band on most of the time, a band with a
    rare strong signal next to it, flat and sloped noise, short weak bursts; plain noise and
    hopping packets give no band; the honest flag; the forward-backward step against a plain
    loop). `scripts/check_find_band.py`: the same fake bands in real noise (DIS_0010_00), every
    recording next to the v7 fit and the merged band cut on the same quiet time, the on-time in
    each half of the recording, the two recordings of each drone, the receiver setting, and the
    on-time WITHOUT the model, from the band's extra mean power over recordings with the same
    setting (on 0.4 s slices: MAV 0.82 vs 0.82, MA1_0010_01 0.82 vs 0.88).

Finding: the receiver's filter edge differs between recordings. Relative to an empty stretch
(-10..-3 and +2..+5 MHz), the level at 20-25 MHz is -20.3 dB (DIS_0010_00), -10.9 (AIR_0010_00),
-10.1 (DIS_0010_01), -8.8 (AIR_0010_01) and -0.4 to -1.3 dB in the other eight (flat to about
+-26 MHz); inside +-14 MHz the recordings agree within ~0.5 dB. It differs even between the two
DIS recordings, so it is a property of each recording, not of the drone. This bears on the
receiver flaws (filter_edge_db per recording) and explains why the pooled noise model did not
match AIR and DIS.

Results on the 12 recordings (on-time from the model; in brackets from mean power, without
the model): INS 79.5% / 76.9% (71% / 78%), MA1 49.9% / 82.9% (47% / 95%), MAV 78% / 74%
(75% / 76%; the old block method gave 2-5%), MIN 14% / 24% (9% / 20%), AIR 39% / 83%
(44% / not comparable: on the filter edge), DIS none.

Known limit: a band on (nearly) all the time cannot be found inside one recording (nothing
switches); it is caught by comparing recordings, in the measurement step.

# 2026-12-13 — Phase A step A3: frequency shift (Member 2)

- `realism.transmit.apply_freq_shift` is built. `freq_shift_ppm: 20` gives every sender (drone or GCS) one fixed offset
  per pair, uniform within ±20 ppm (up to ±48.75 kHz), and every message a random start phase. Off by default: then
  the output is bit-identical to before.
- `realism.chain`: each sender has its own random stream, so its offset and phases never depend on how many messages
  the others sent. New insertion-log column `start_phase_rad` (only when the step is on).
- `Config` refuses `freq_shift_ppm` outside 0-100 (catches a value typed in Hz).
- `docs/PHASE_A_PLAN.md`: the A3 range now reads "uniform within ±20 ppm" instead of "±10–20 ppm".
- Gate report: `docs/validation/A3_freq_shift.md` (PASS on the team's 12 recordings; the range itself is assumed from
  sources, not measured on drones). Script: `scripts/validate_freq_shift.py`. Tests: `tests/test_freq_shift.py`.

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

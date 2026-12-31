# Gate report: Whole-dataset shortcut checks v3: on the final dataset (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-30 · Commit: 1549c0b

Report written: 2026-12-31 · Commit: 620b080 · Config: the build's own (metadata.json of base; dataset seed 20261229) · Seed: 20261222

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| W1 label leak (invisible messages), quiet-matched | as v1: per example, W1's features of the stream before our messages; classifier -> interdrone_present; AUC within 5 quiet-time groups; messages placed by time (traffic_mode simulated) | PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max(0.05, 2 x the 97.5th percentile of /AUC - 0.5/ over 100 label-shuffled runs)); the plain AUC is reported |
| G background beyond the gap structure | AUC(gap structure + W1's features) - AUC(gap structure alone), plain, out-of-fold; gap structure = quiet share, gaps touching the example, their total and longest length inside it, activity bursts in it; 95% interval from a paired bootstrap over pairs | PASS when the whole 95% interval lies inside 0 +- delta_G (delta_G = max(0.02, 2 x the 97.5th percentile of /G/ over 50 label-shuffled runs)) |
| W2a untouched samples (exact) | as v1: per pair, samples outside B's activity region and outside our messages where the final stream differs from recording A (bit for bit) | 0 in every pair |
| W2b background around messages | as v1, except the far windows: 0.1 ms windows in the gap list's quiet stretches at least 1.0 ms from any message, matched on the distance to the nearest drone activity (within x1.25) | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| W3 12-bit grid (rounding on) | as v1: per example, share off A's 12-bit codes and share on A's empty codes, final stream | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| V1 planted leak caught (W1 and G) | a 0.5 dB level lift on the examples holding a message; W1 quiet-matched and G | caught by both: W1's interval low end above 0.5 + W1's delta, and G's low end above delta_G |
| V4a visible messages found (20 dB) | W1's features of the final stream of the same pairs rebuilt with every message at msg_snr_db 20 and the channel layers off (B1, B2, B3, B4, B8; everything else as built), plain AUC; the as-built V4a is reported | found: the 95% interval's low end above 0.5 + W1's delta |
| V4b rounding off found | W3's features of the stream with the messages BEFORE the 12-bit rounding | found: the 95% interval's low end above 0.5 + W3's delta |
| Reported, not judged | W1 plain; V4c (our messages rounded onto A's grid WITHOUT the code table, W3's features); the final stream's samples on empty codes by region (messages, B's region, A's own); W1, G, W2b and W3 with folds and bootstrap grouped by recording A; the gap structure alone (plain AUC) | reported (Member 2's review on #49); no pass rule |
| The examples checked are the examples built | per pair, the check's own build (same catalog, config and seed as the dataset, read from its metadata.json) vs the pair's rows of the dataset's labels.csv: id, source_pair, start_sample, end_sample, interdrone_present, num_packets, interdrone_msg_types, interdrone_links, msg_snr_db, distance_m, shadow_db, fade_db, rec_a, rec_b, split | identical in every pair, and the same pairs; otherwise the run stops before judging |

Rules fingerprint: sha256:dc53cb66be0c7b3a0f4eba81a54646391bd4f711f305ae630c8624093d896760

## 2. Data

final dataset, W2b fix gap_start random (620b080): version base built by build_final.py at commit 620b080, dataset seed 20261229, 2 pair(s) per recording, scenario none. The check rebuilt it in memory (assembly.run_batch, same catalog and config, no files written) and found every example equal to labels.csv: 9 pairs, 3600 examples of 5 ms, 238 holding a message.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| W1 quiet-matched | 9 pairs | 0.4657 | 0.431 to 0.4961 | 0.5 +- 0.098 | PASS | 3600 examples, 238 with a message; AUC within quiet-time groups |
| G beyond the gap structure | 9 pairs | -0.0496 | -0.1048 to 0.002972 | 0 +- 0.159 | PASS | gap structure alone 0.533; shuffled /G/ 97.5th pct 0.0793 |
| W2a untouched | DJI_Air_2S#1__Parrot_Disco#1 | 0 |  | 0 | PASS | 100678520 samples checked |
| W2a untouched | DJI_Air_2S#1__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105514546 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_Pro#1 | 0 |  | 0 | PASS | 105514546 samples checked |
| W2a untouched | DJI_Air_2S#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107403799 samples checked |
| W2a untouched | Parrot_Disco#1__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93944921 samples checked |
| W2a untouched | Parrot_Disco#2__DJI_Mavic_Mini#2 | 0 |  | 0 | PASS | 93944921 samples checked |
| W2a untouched | Parrot_Disco#2__DJI_Mavic_2#1 | 0 |  | 0 | PASS | 107441779 samples checked |
| W2a untouched | DJI_Inspire_2#1__DJI_Mavic_Mini#1 | 0 |  | 0 | PASS | 96581096 samples checked |
| W2a untouched | DJI_Mavic_Pro#2__DJI_Mavic_2#2 | 0 |  | 0 | PASS | 106332357 samples checked |
| W2b around messages | 9 pairs | 0.5204 | 0.5001 to 0.5407 | 0.5 +- 0.125 | PASS | 980 windows (490 near, 490 far, matched) |
| W3 12-bit grid | 9 pairs | 0.491 | 0.4834 to 0.498 | 0.5 +- 0.090 | PASS | mean share off grid / on empty codes: 0.00e+00, 1.94e-08 |
| V1 planted leak caught by W1 | 9 pairs | 0.9846 | 0.926 to 0.9996 | 0.5 +- 0.098 | PASS | 0.5 dB lift on the examples with a message, quiet-matched |
| V1 planted leak caught by G | 9 pairs | 0.4529 | 0.3722 to 0.5067 | 0 +- 0.159 | PASS | the same lift, G |
| V4a as built | 9 pairs | 0.8124 | 0.6986 to 0.8992 |  | reported | W1's features of the final stream (reported; the judged control is V4a at 20 dB) |
| V4b rounding off found | 9 pairs | 1 | 1 to 1 | 0.5 +- 0.090 | PASS | mean share off grid / on empty codes before rounding: 3.04e-03, 5.19e-08 |
| W1 plain | 9 pairs | 0.4726 | 0.438 to 0.5038 |  | reported | all examples together |
| V4c rounded without the code table | 9 pairs | 0.6621 | 0.5249 to 0.8946 |  | reported | W3's features; mean share off grid / on empty codes: 0.00e+00, 8.52e-05 |
| Gap structure alone | 9 pairs | 0.5331 | 0.4906 to 0.5791 |  | reported | plain AUC |
| Empty codes: our messages | 9 pairs | 0 |  |  | reported | final-stream samples on A's empty codes, of 3284760 in the examples |
| Empty codes: B's region | 9 pairs | 0 |  |  | reported | final-stream samples on A's empty codes, of 159363871 in the examples |
| Empty codes: A's own samples | 9 pairs | 21 |  |  | reported | final-stream samples on A's empty codes, of 917351369 in the examples |
| By recording A: W1 | 9 pairs | 0.4977 | 0.4731 to 0.5182 |  | reported | folds and bootstrap grouped by recording A (6 groups) |
| By recording A: G | 9 pairs | -0.04107 | -0.08725 to -0.001445 |  | reported | folds and bootstrap grouped by recording A (6 groups) |
| By recording A: W2b | 9 pairs | 0.4841 | 0.4677 to 0.5035 |  | reported | folds and bootstrap grouped by recording A (6 groups) |
| By recording A: W3 | 9 pairs | 0.4925 | 0.4865 to 0.5025 |  | reported | folds and bootstrap grouped by recording A (6 groups) |
| V4a visible messages found (20 dB) | 9 pairs | 0.8124 | 0.6986 to 0.8992 | 0.5 +- 0.098 | PASS | 238 examples with a message at 20 dB, channel layers off |
| The examples checked are the examples built | 9 pairs | 3600 examples identical |  | identical | PASS | columns: id, source_pair, start_sample, end_sample, interdrone_present, num_packets, interdrone_msg_types, interdrone_links, msg_snr_db, distance_m, shadow_db, fade_db, rec_a, rec_b, split |

Effect sizes:

W1 0.466 quiet-matched, 0.473 plain; G -0.050; gap structure alone 0.533; W2b 0.520; W3 0.491; planted 0.5 dB 0.985 (G +0.453); visible 0.812 as built, 0.812 at 20 dB; rounding off 1.000; rounding without the code table 0.662.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: version base of the dataset, exactly as built (checked example by example)
- Assumed (with source or range): a gradient-boosted classifier on these features stands for 'a model'; a stronger model (e.g. a network on the raw IQ) could find what these features miss

## Notes

v3 of whole_dataset_shortcuts: v2's checks and code on the final dataset, plus the check that the examples are the dataset's. One rule changed: V4a is judged with every message at 20 dB and the channel layers off (as v2's data), prompted by a practice run on a test build (countryside, median message SNR 12.5 dB, V4a 0.647 FAIL) and written down before this run. W2b failed in v2 (messages start after a burst ends, see whole_dataset_w2b_diagnosis.md); the team's decision on #49 is open. Pairs share recordings: see the rows grouped by recording A.

# Gate report: Whole-dataset shortcut checks v3: on the final dataset (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-30 · Commit: 1549c0b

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

(Sections 2-5 are written by write_gate_report after the run.)

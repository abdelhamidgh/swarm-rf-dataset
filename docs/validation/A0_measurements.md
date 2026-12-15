# Gate report: A0 measurements (find_band, measure_floor, measure_receiver_flaws)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-15 · Commit: 7487adb

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1 known truth: find_band | fake bands in the real noise of DIS_0010_00 (11 cases) and nothing added (check_find_band part A) | edges within 0.5 MHz, on-time within 0.05, moments right >= 95% at >= 6 dB (>= 90% below), strength within 0.5 dB, timing_reliable never true below 95% right; nothing added: no band (written before the run: tests/test_measure.py) |
| V1 known truth: measure_floor | the floor with fake bands vs the floor alone, DIS_0010_00 (6 cases; check_floor part A) | every floor and floor_density within 0.2 dB of the floor alone (written before the run) |
| V1 known truth: measure_receiver_flaws | a known extra flaw (q_gain 1.03, 2.0 deg) on each real recording, measured back (check_flaws part A; near centre, wide band and noise) | q_gain within 0.005 and iq_phase within 0.2 deg of the exact stacked prediction (written before the run) |
| V2 held-out real: measure_receiver_flaws | the near-centre mirror (0.6-2.2 MHz) of half the bursts predicted from the other half, 200 random splits (check_flaws part D); median over the measurable recordings of each recording's RMS error / RMS mirror size | as written before the run: 0.6-3 and 0.6-5 MHz clearly better than 0.6-27 MHz; read here as: the median share of 0.6-5 MHz at most half that of 0.6-27 MHz |
| V3 real-vs-real margin | two runs of the same drone (configs/realism/measured): floor (dB), floor density (dB per MHz), DC offset (dB), band on-time, q_gain, iq_phase_deg, image_rejection_db, filter_edge_db, the bursts' median loudness above the floor (dB) | margin = 1.96 x RMS of the differences (gates.real_vs_real_margin); each from >= 4 drones, else marked too few (FAIL). The margins are A0's output for the later steps: no pass rule on their size |
| V4 negative control: find_band | find_band on the real noise with nothing added (check_find_band part A) | 'a band is found' must FAIL |
| V4 negative control: measure_receiver_flaws | the V1 flaws check WITHOUT the extra flaw: the measured flaw vs the prediction with it (check_flaws parts A and B) | must FAIL (outside 0.005 / 0.2 deg) for every recording and method |
| V5 ablation: measure_floor | the floor without find_band's band mask vs the floor (check_floor part B) | higher by more than 0.2 dB (the floor's tolerance) in at least one recording (set after check_floor had run: see the notes) |
| V5 ablation: measure_receiver_flaws | the mirror measured over 0.6-27 MHz instead of near the centre, in the V2 test | median share larger than near the centre's (set after check_flaws had run: see the notes) |

Rules fingerprint: sha256:e3b03eb8728b0252b20492aae85b372761d8033d7100175f29c5d8a712111e1b

(Sections 2-5 are written by write_gate_report after the run.)

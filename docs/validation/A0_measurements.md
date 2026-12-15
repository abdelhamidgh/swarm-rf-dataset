# Gate report: A0 measurements (find_band, measure_floor, measure_receiver_flaws)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-15 · Commit: 7487adb

Report written: 2026-12-15 · Commit: 36b0775 · Config: default.yaml (measurement scripts' defaults) · Seed: check_flaws: 0 (bootstrap), 2026 (splits)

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

## 2. Data

12 recordings (AIR_0010_00, AIR_0010_01, DIS_0010_00, DIS_0010_01, INS_0010_02, INS_0010_03, MA1_0010_00, MA1_0010_01, MAV_0010_00, MAV_0010_01, MIN_0010_00, MIN_0010_01), 60 MS/s, 2.00 s each; 2 runs of each of 6 drones. Known truth (V1) on the real noise of DIS_0010_00 (find_band, floor) and on every recording (flaws). Held out (V2): half of each recording's bursts, 200 random splits. Margins (V3) from the measurement files of configs/realism/measured.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| V1 find_band | DIS_0010_00 + nothing added | no band |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + +2.0 to +12.0 MHz, 10 dB, on 60%, bursts 1.0 ms | found +1.76 to +12.07, on 0.5808 (truth 0.58) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + +2.0 to +12.0 MHz, 6 dB, on 30%, bursts 1.0 ms | found +1.76 to +12.07, on 0.284 (truth 0.2812) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + +2.0 to +12.0 MHz, 6 dB, on 90%, bursts 1.0 ms | found +1.76 to +12.07, on 0.8951 (truth 0.9008) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -17.0 to -15.0 MHz, 8 dB, on 30%, bursts 1.0 ms | found -16.99 to -14.88, on 0.3456 (truth 0.3452) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -2.9 to -1.1 MHz, 8 dB, on 30%, bursts 1.0 ms | found -2.93 to -1.05, on 0.376 (truth 0.3717) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -5.0 to +5.0 MHz, 6 dB, on 60%, bursts 1.0 ms | found -5.04 to +5.04, on 0.5904 (truth 0.5892) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + +2.0 to +12.0 MHz, 3 dB, on 60%, bursts 1.0 ms | found +1.76 to +12.07, on 0.5689 (truth 0.5667) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -17.0 to -15.0 MHz, 0 dB, on 30%, bursts 0.1 ms | found -16.99 to -15.12, on 0.2862 (truth 0.2882) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -17.0 to -15.0 MHz, 0 dB, on 10%, bursts 0.05 ms | found -16.99 to -15.12, on 0.0992 (truth 0.1) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + -17.0 to -15.0 MHz, 3 dB, on 30%, bursts 0.1 ms | found -16.99 to -15.12, on 0.3108 (truth 0.31) |  | see rule | PASS |  |
| V1 find_band | DIS_0010_00 + +2.0 to +12.0 MHz, 0 dB, on 30%, bursts 0.1 ms | found +1.76 to +11.84, on 0.3026 (truth 0.2978) |  | see rule | PASS |  |
| V1 measure_floor | DIS_0010_00 + +2.0 to +12.0 MHz, 10 dB, on 60%, bursts 1.0 ms | floor -0.006 dB, density -0.015 dB |  | 0.2 dB | PASS |  |
| V1 measure_floor | DIS_0010_00 + +2.0 to +12.0 MHz, 6 dB, on 90%, bursts 1.0 ms | floor +0.060 dB, density +0.079 dB |  | 0.2 dB | PASS |  |
| V1 measure_floor | DIS_0010_00 + -17.0 to -15.0 MHz, 8 dB, on 30%, bursts 1.0 ms | floor -0.008 dB, density -0.011 dB |  | 0.2 dB | PASS |  |
| V1 measure_floor | DIS_0010_00 + -5.0 to +5.0 MHz, 6 dB, on 60%, bursts 1.0 ms | floor +0.003 dB, density +0.005 dB |  | 0.2 dB | PASS |  |
| V1 measure_floor | DIS_0010_00 + -17.0 to -15.0 MHz, 0 dB, on 30%, bursts 0.1 ms | floor +0.006 dB, density +0.006 dB |  | 0.2 dB | PASS |  |
| V1 measure_floor | DIS_0010_00 + +2.0 to +12.0 MHz, 0 dB, on 30%, bursts 0.1 ms | floor +0.006 dB, density +0.007 dB |  | 0.2 dB | PASS |  |
| V1 measure_receiver_flaws | AIR_0010_00 | worst error q_gain 0.0012, phase 0.024 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts, wide; noise |
| V1 measure_receiver_flaws | AIR_0010_01 | worst error q_gain 0.0000, phase 0.002 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | DIS_0010_00 | worst error q_gain 0.0000, phase 0.003 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | DIS_0010_01 | worst error q_gain 0.0000, phase 0.004 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | INS_0010_02 | worst error q_gain 0.0005, phase 0.010 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | INS_0010_03 | worst error q_gain 0.0005, phase 0.010 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MA1_0010_00 | worst error q_gain 0.0003, phase 0.008 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MA1_0010_01 | worst error q_gain 0.0003, phase 0.007 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MAV_0010_00 | worst error q_gain 0.0004, phase 0.008 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MAV_0010_01 | worst error q_gain 0.0002, phase 0.005 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MIN_0010_00 | worst error q_gain 0.0011, phase 0.021 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V1 measure_receiver_flaws | MIN_0010_01 | worst error q_gain 0.0013, phase 0.024 deg |  | 0.005 / 0.2 deg | PASS | methods: bursts; bursts, wide; noise |
| V2 measure_receiver_flaws | median of the measurable | 0.6-5 MHz 25.6%, 0.6-3 MHz 25.7% |  | half of 0.6-27 MHz (41.1%) | PASS | 11 recordings; left out (not measurable): AIR_0010_00 |
| V3 margin: floor (dB) | 6 drones | +-9.016 dB |  | - | PASS | largest difference 9.615 |
| V3 margin: floor density (dB per MHz) | 6 drones | +-9.348 dB |  | - | PASS | largest difference 9.989 |
| V3 margin: DC offset (dB) | 6 drones | +-8.02 dB |  | - | PASS | largest difference 8.015 |
| V3 margin: band on-time | 6 drones | +-0.4438 share |  | - | PASS | largest difference 0.4327 |
| V3 margin: q_gain (near centre) | 5 drones | +-0.00304 |  | - | PASS | largest difference 0.0026; no value: AIR |
| V3 margin: iq_phase_deg (near centre) | 5 drones | +-0.1741 deg |  | - | PASS | largest difference 0.177; no value: AIR |
| V3 margin: image_rejection_db (near centre) | 5 drones | +-1.478 dB |  | - | PASS | largest difference 1.217; no value: AIR |
| V3 margin: filter_edge_db | 6 drones | +-11.35 dB |  | - | PASS | largest difference 10.18 |
| V3 margin: bursts' median loudness above the floor (dB) | 6 drones | +-11.07 dB |  | - | PASS | largest difference 12.15 |
| V4 find_band | DIS_0010_00, nothing added | no band found |  |  | FAIL (as required) | the check 'a band is found' |
| V4 measure_receiver_flaws | AIR_0010_00 | 2 of 2 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | AIR_0010_01 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | DIS_0010_00 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | DIS_0010_01 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | INS_0010_02 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | INS_0010_03 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MA1_0010_00 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MA1_0010_01 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MAV_0010_00 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MAV_0010_01 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MIN_0010_00 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V4 measure_receiver_flaws | MIN_0010_01 | 3 of 3 methods outside |  | 0.005 / 0.2 deg | FAIL (as required) | without the extra flaw |
| V5 measure_floor | all 12 | up to +7.09 dB (INS_0010_03) |  | 0.2 dB | PASS | without the band mask: AIR_0010_00 +0.01, AIR_0010_01 +0.11, DIS_0010_00 +0.00, DIS_0010_01 -0.00, INS_0010_02 +2.37, INS_0010_03 +7.09, MA1_0010_00 +0.39, MA1_0010_01 +3.17, MAV_0010_00 +0.21, MAV_0010_01 +0.22, MIN_0010_00 +0.05, MIN_0010_01 +0.09 |
| V5 measure_receiver_flaws | median of the measurable | 0.6-27 MHz 82.1% vs 0.6-5 MHz 25.6% |  | larger | PASS | 11 recordings; left out (not measurable): AIR_0010_00 |

Effect sizes:

V2: the near-centre mirror predicted with a median error of 25.6% of its size (0.6-5 MHz) vs 82.1% over 0.6-27 MHz (100% = no better than assuming no mirror); per recording (0.6-5 / 0.6-27 MHz): AIR_0010_01 34% / 94%, DIS_0010_00 21% / 57%, DIS_0010_01 49% / 45%, INS_0010_02 12% / 82%, INS_0010_03 12% / 77%, MA1_0010_00 18% / 89%, MA1_0010_01 21% / 102%, MAV_0010_00 27% / 136%, MAV_0010_01 26% / 135%, MIN_0010_00 26% / 26%, MIN_0010_01 26% / 26%.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: noise floor, bands and their on-times, I/Q flaws and filter shape of every recording; the real-vs-real margins (V3)
- Assumed (with source or range): the receivers' flat part (+-14 MHz) has the same shape in every recording (seen: within about 0.5 dB), used by the always-on check; between two runs, differences are spread normally around 0 (for the margin from 6 differences)

## Notes

Two rules were set after their numbers were known, and are marked so: V5 of the floor (check_floor printed the floor without the band mask, with no pass rule) and V5 of the flaws (the reviewer's held-out test was known before the near-centre range was chosen). The V2 rule's 'clearly better' was written before the run; its reading (at most half) is written with this report. All other rules were written before their runs. The V3 margins rest on 6 pairs of runs (6 drones; the near-centre flaws on one drone fewer where a recording has no near-centre value, AIR_0010_00 now): with more recordings per drone they get firmer; rerun this script then. The floor differs between runs mostly with the drone's bursts (each recording is normalised to an average power of 1), so its margin is not a receiver difference.

# Gate report: A4 receiver flaws: V2-V5 (held out, Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-18 · Commit: 0fb5686

Report written: 2026-12-18 · Commit: 1a47999 · Config: default.yaml (use_real_messages off for these messages) · Seed: 20261217

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V2 held out (other recording of the same drone) | complex distance between mirror ratios: ours (10,000 random-bit messages with X's flaws, measured blind, 0.6-2.2 MHz) vs real Y's near-centre value; 5 drones x 2 ways | distance(ours X, real Y) <= distance(real X, real Y) + K x the RMS spread of our measurement (bootstrap over messages); K = 3.0, measured on 300 simulated repeats so that the 20 rows of V2 and V2e together fail a correct step about 6% of the time |
| V2e end to end | ours with X's flaws (apply_receiver_flaws with X's file, filter included), measured blind, vs X's own near-centre value | within K x the RMS spread of our measurement (the same K) |
| V3 real-vs-real | each drone's distance between its two recordings' near-centre mirror ratios | reported, used as the V2 margin of that drone (no pass rule of its own) |
| V4a negative control: no flaws | 10,000 random-bit messages WITHOUT apply_receiver_flaws vs each real recording with a near-centre value (11; AIR_0010_00 has none) | must FAIL: distance - K x its spread > that recording's V2 threshold (for a recording without a partner, AIR_0010_01: the largest real-vs-real distance + K x the spread) |
| V4b negative control: phase sign flipped | X's flaws with iq_phase_deg of the opposite sign (a convention mistake), same V2 cases | must FAIL: distance - K x its spread > the case's V2 threshold |
| V5 ablation | distance without flaws / distance with flaws, per V2 case | larger than 1 in every case |

Rules fingerprint: sha256:cbcc950c06c08c336b7a0ffcd9849768b3e4a3ab80ef2c5066e116348432113b

## 2. Data

12 measurement files (configs/realism/measured); drones compared: DIS, INS, MA1, MAV, MIN (10 V2 cases); left out of V2: AIR (a recording without a near-centre value). Per case 10000 random-bit QPSK messages of the pipeline's length and shape (generate_packet, use_real_messages off), new random numbers (seed 20261217), passed through apply_receiver_flaws with X's file, measured on their own over 0.6-2.2 MHz.

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| V2 | DIS_0010_00 -> DIS_0010_01 | 0.002504 | 0.00128 to 0.003729 | 0.003242 | PASS | real X-Y 0.00202 + noise 0.00122 |
| V2 | DIS_0010_01 -> DIS_0010_00 | 0.002016 | 0.0007894 to 0.003243 | 0.003244 | PASS | real X-Y 0.00202 + noise 0.00123 |
| V2 | INS_0010_02 -> INS_0010_03 | 0.0005176 | 0 to 0.001777 | 0.001804 | PASS | real X-Y 0.00054 + noise 0.00126 |
| V2 | INS_0010_03 -> INS_0010_02 | 0.0008201 | 0 to 0.002037 | 0.001761 | PASS | real X-Y 0.00054 + noise 0.00122 |
| V2 | MA1_0010_00 -> MA1_0010_01 | 0.000985 | 0 to 0.002215 | 0.001792 | PASS | real X-Y 0.00056 + noise 0.00123 |
| V2 | MA1_0010_01 -> MA1_0010_00 | 0.0002104 | 0 to 0.001418 | 0.00177 | PASS | real X-Y 0.00056 + noise 0.00121 |
| V2 | MAV_0010_00 -> MAV_0010_01 | 0.001461 | 0.0002594 to 0.002663 | 0.002312 | PASS | real X-Y 0.00111 + noise 0.00120 |
| V2 | MAV_0010_01 -> MAV_0010_00 | 0.001192 | 0 to 0.002409 | 0.002327 | PASS | real X-Y 0.00111 + noise 0.00122 |
| V2 | MIN_0010_00 -> MIN_0010_01 | 0.0002048 | 0 to 0.00143 | 0.001545 | PASS | real X-Y 0.00032 + noise 0.00123 |
| V2 | MIN_0010_01 -> MIN_0010_00 | 0.0008501 | 0 to 0.002022 | 0.001491 | PASS | real X-Y 0.00032 + noise 0.00117 |
| V2e | DIS_0010_00 | 0.0004877 |  | 0.001225 | PASS | blind vs file value |
| V2e | DIS_0010_01 | 0.0004781 |  | 0.001227 | PASS | blind vs file value |
| V2e | INS_0010_02 | 0.0002467 |  | 0.001259 | PASS | blind vs file value |
| V2e | INS_0010_03 | 0.0004696 |  | 0.001217 | PASS | blind vs file value |
| V2e | MA1_0010_00 | 0.0004239 |  | 0.00123 | PASS | blind vs file value |
| V2e | MA1_0010_01 | 0.0004867 |  | 0.001208 | PASS | blind vs file value |
| V2e | MAV_0010_00 | 0.0003683 |  | 0.001202 | PASS | blind vs file value |
| V2e | MAV_0010_01 | 0.0007903 |  | 0.001217 | PASS | blind vs file value |
| V2e | MIN_0010_00 | 0.0001362 |  | 0.001226 | PASS | blind vs file value |
| V2e | MIN_0010_01 | 0.0005508 |  | 0.001172 | PASS | blind vs file value |
| V3 | DIS (DIS_0010_00 vs DIS_0010_01) | 0.002017 |  | - | PASS | real uncertainty about 0.00258 (RMS) |
| V3 | INS (INS_0010_02 vs INS_0010_03) | 0.0005442 |  | - | PASS | real uncertainty about 0.00077 (RMS) |
| V3 | MA1 (MA1_0010_00 vs MA1_0010_01) | 0.0005617 |  | - | PASS | real uncertainty about 0.00070 (RMS) |
| V3 | MAV (MAV_0010_00 vs MAV_0010_01) | 0.00111 |  | - | PASS | real uncertainty about 0.00069 (RMS) |
| V3 | MIN (MIN_0010_00 vs MIN_0010_01) | 0.000319 |  | - | PASS | real uncertainty about 0.00148 (RMS) |
| V4a | AIR_0010_01 | 0.007006 | 0.005804 to 0.008208 | 0.003219 | FAIL (as required) | no flaws; no partner: largest real distance + noise |
| V4a | DIS_0010_00 | 0.008534 | 0.007332 to 0.009736 | 0.003244 | FAIL (as required) | no flaws |
| V4a | DIS_0010_01 | 0.009881 | 0.008679 to 0.01108 | 0.003242 | FAIL (as required) | no flaws |
| V4a | INS_0010_02 | 0.008938 | 0.007736 to 0.01014 | 0.001761 | FAIL (as required) | no flaws |
| V4a | INS_0010_03 | 0.009401 | 0.008199 to 0.0106 | 0.001804 | FAIL (as required) | no flaws |
| V4a | MA1_0010_00 | 0.007309 | 0.006107 to 0.008511 | 0.00177 | FAIL (as required) | no flaws |
| V4a | MA1_0010_01 | 0.006756 | 0.005554 to 0.007958 | 0.001792 | FAIL (as required) | no flaws |
| V4a | MAV_0010_00 | 0.004659 | 0.003457 to 0.005861 | 0.002327 | FAIL (as required) | no flaws |
| V4a | MAV_0010_01 | 0.005231 | 0.004029 to 0.006433 | 0.002312 | FAIL (as required) | no flaws |
| V4a | MIN_0010_00 | 0.008014 | 0.006812 to 0.009216 | 0.001491 | FAIL (as required) | no flaws |
| V4a | MIN_0010_01 | 0.008311 | 0.007109 to 0.009513 | 0.001545 | FAIL (as required) | no flaws |
| V4b | DIS_0010_00 -> DIS_0010_01 | 0.01936 | 0.01815 to 0.02056 | 0.003242 | FAIL (as required) | phase sign flipped |
| V4b | DIS_0010_01 -> DIS_0010_00 | 0.01889 | 0.01765 to 0.02013 | 0.003244 | FAIL (as required) | phase sign flipped |
| V4b | INS_0010_02 -> INS_0010_03 | 0.0192 | 0.01797 to 0.02044 | 0.001804 | FAIL (as required) | phase sign flipped |
| V4b | INS_0010_03 -> INS_0010_02 | 0.01934 | 0.01809 to 0.02059 | 0.001761 | FAIL (as required) | phase sign flipped |
| V4b | MA1_0010_00 -> MA1_0010_01 | 0.01516 | 0.01391 to 0.0164 | 0.001792 | FAIL (as required) | phase sign flipped |
| V4b | MA1_0010_01 -> MA1_0010_00 | 0.01512 | 0.01389 to 0.01635 | 0.00177 | FAIL (as required) | phase sign flipped |
| V4b | MAV_0010_00 -> MAV_0010_01 | 0.01023 | 0.009022 to 0.01145 | 0.002312 | FAIL (as required) | phase sign flipped |
| V4b | MAV_0010_01 -> MAV_0010_00 | 0.01014 | 0.008951 to 0.01134 | 0.002327 | FAIL (as required) | phase sign flipped |
| V4b | MIN_0010_00 -> MIN_0010_01 | 0.01768 | 0.01649 to 0.01886 | 0.001545 | FAIL (as required) | phase sign flipped |
| V4b | MIN_0010_01 -> MIN_0010_00 | 0.01737 | 0.01618 to 0.01856 | 0.001491 | FAIL (as required) | phase sign flipped |
| V5 | DIS_0010_00 -> DIS_0010_01 | 3.945 |  | > 1 | PASS | without / with flaws |
| V5 | DIS_0010_01 -> DIS_0010_00 | 4.232 |  | > 1 | PASS | without / with flaws |
| V5 | INS_0010_02 -> INS_0010_03 | 18.16 |  | > 1 | PASS | without / with flaws |
| V5 | INS_0010_03 -> INS_0010_02 | 10.9 |  | > 1 | PASS | without / with flaws |
| V5 | MA1_0010_00 -> MA1_0010_01 | 6.859 |  | > 1 | PASS | without / with flaws |
| V5 | MA1_0010_01 -> MA1_0010_00 | 34.73 |  | > 1 | PASS | without / with flaws |
| V5 | MAV_0010_00 -> MAV_0010_01 | 3.58 |  | > 1 | PASS | without / with flaws |
| V5 | MAV_0010_01 -> MAV_0010_00 | 3.907 |  | > 1 | PASS | without / with flaws |
| V5 | MIN_0010_00 -> MIN_0010_01 | 40.58 |  | > 1 | PASS | without / with flaws |
| V5 | MIN_0010_01 -> MIN_0010_00 | 9.428 |  | > 1 | PASS | without / with flaws |

Effect sizes:

V2: our distance to real Y is 12%-77% of each case's threshold. V4a: without flaws the distance is 0.0047-0.0099, 2.0-5.4 x the thresholds.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: the real mirror ratios of every recording (measurement files, A0); our messages' mirror, measured blind after apply_receiver_flaws
- Assumed (with source or range): the mirror the step adds does not depend on the message's content (it is linear in the message and its conjugate), so random-bit messages stand for the protocol messages; the noise factor K = 3.0, measured on 300 simulated repeats of this measurement

## Notes

The V2 match is partly automatic: the messages copy X's measured values, so they sit near X by construction (Member 2's report, section 5). V4 is the real evidence: messages without flaws, or with the phase sign flipped, are clearly further from real recordings. Numbers seen before these rules were written (exploratory): Member 2's run on 14 Dec, and on 16 Dec the real-vs-real distances (MIN 0.00032, INS 0.00054, MA1 0.00056, MAV 0.00111, DIS 0.00202), the blind error with 300 / 1,000 / 3,000 messages (38 / 26 / 15% of Mavic 2's mirror) and the real protocol messages' own mirror (0.0157, random-bit 0.0008). The noise factor K = 3.0 and the 10,000 messages were set on simulated data only (300 repeats, no real recording), before these rules: a factor of 1.73 per case would fail a correct step in at least one of 10 cases about 40% of the time, and this measurement's errors have heavier tails than a 2-D normal. The real values are the measurement files' near-centre values (0.6-5 MHz); ours are measured over 0.6-2.2 MHz, where the messages have their power (the held-out test of measure_receiver_flaws found 0.6-3 and 0.6-5 MHz equally good near the centre).

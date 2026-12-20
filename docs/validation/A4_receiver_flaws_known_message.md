# Gate report: A4 receiver flaws: known-message fit with the real protocol messages (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-19 · Commit: c086466

Report written: 2026-12-19 · Commit: a1126c6 · Config: default.yaml (use_real_messages on: the protocol messages) · Seed: 20261219

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1 known message (real protocol messages) | every protocol message type, 40 messages each, through apply_receiver_flaws with the recording's file (11 recordings with flaw values); per message a least-squares fit y = mu H(x) + nu H(conj x), H from the file's filter shape (computed independently of the step); q_gain and phase recovered from mu and from nu; worst message reported | every message: /q_gain - file/ <= 0.0001 and /phase - file/ <= 0.01 deg (both ways), fit leftover <= 1e-06 of the message power |
| V4a negative control: no flaws | the same messages without apply_receiver_flaws, the same fit with the file's H | must FAIL V1 on every recording (any of the three limits broken) |
| V4b negative control: phase sign flipped | the file's flaws with iq_phase_deg of the opposite sign (a convention mistake) | must FAIL V1 on every recording |
| V4c negative control: imbalance without the filter | q_gain and phase applied, the filter left out | must FAIL V1 on every recording |
| Blind measurement (reported) | the mirror ratio measured blind (A4's method, 0.6-2.2 MHz) on all the real messages, without and with the recording's flaws, vs the file's mirror ratio | reported, no pass rule (shows the messages' own mirror) |

Rules fingerprint: sha256:2c14076b2fc3d8dab9731d8eaf2519cab89dbfa0828daf7f81cef47932912d5f

## 2. Data

12 measurement files (configs/realism/measured); 11 recordings with flaw values; left out: AIR_0010_00 (no near-centre flaw value). Messages: 40 random messages of each protocol type (ACK, BEACON, COLLISION_WARNING, POSITION_REPORT, TASK_ASSIGN), 200 in all, the pipeline's own modulator (QPSK, RRC), new random numbers (seed 20261219).

## 3. Results

| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |
|---|---|---|---|---|---|---|
| V1 | AIR_0010_01 | 1.059e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.1e-09, phase err 5.4e-08 deg, leftover 5.8e-16 |
| V1 | DIS_0010_00 | 1.106e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.1e-09, phase err 5.5e-08 deg, leftover 5.9e-16 |
| V1 | DIS_0010_01 | 9.507e-10 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 9.5e-10, phase err 5.5e-08 deg, leftover 5.8e-16 |
| V1 | INS_0010_02 | 1.092e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.1e-09, phase err 4.5e-08 deg, leftover 5.8e-16 |
| V1 | INS_0010_03 | 1.097e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.1e-09, phase err 5.5e-08 deg, leftover 5.8e-16 |
| V1 | MA1_0010_00 | 1.168e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.2e-09, phase err 5.4e-08 deg, leftover 5.8e-16 |
| V1 | MA1_0010_01 | 9.214e-10 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 9.2e-10, phase err 4.3e-08 deg, leftover 5.8e-16 |
| V1 | MAV_0010_00 | 1.003e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.0e-09, phase err 4.7e-08 deg, leftover 5.8e-16 |
| V1 | MAV_0010_01 | 1.142e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.1e-09, phase err 5.2e-08 deg, leftover 5.8e-16 |
| V1 | MIN_0010_00 | 1.309e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.3e-09, phase err 5.0e-08 deg, leftover 5.8e-16 |
| V1 | MIN_0010_01 | 1.018e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | PASS | worst of 200 messages: gain err 1.0e-09, phase err 5.3e-08 deg, leftover 5.8e-16 |
| V4a | AIR_0010_01 | 0.00323 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 3.2e-03, phase err 0.87 deg, leftover 4.4e-06 |
| V4a | DIS_0010_00 | 0.005401 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 5.4e-03, phase err 1.04 deg, leftover 3.4e-05 |
| V4a | DIS_0010_01 | 0.002248 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 2.2e-03, phase err 1.21 deg, leftover 3.2e-05 |
| V4a | INS_0010_02 | 0.003711 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 3.7e-03, phase err 1.12 deg, leftover 1.6e-05 |
| V4a | INS_0010_03 | 0.005166 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 5.2e-03, phase err 1.18 deg, leftover 2.2e-05 |
| V4a | MA1_0010_00 | 0.001622 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 1.6e-03, phase err 0.93 deg, leftover 2.2e-06 |
| V4a | MA1_0010_01 | 0.003626 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 3.6e-03, phase err 0.87 deg, leftover 1.2e-05 |
| V4a | MAV_0010_00 | 0.005873 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 5.9e-03, phase err 0.59 deg, leftover 4.1e-06 |
| V4a | MAV_0010_01 | 0.009355 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 9.4e-03, phase err 0.61 deg, leftover 7.7e-06 |
| V4a | MIN_0010_00 | 0.00844 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 8.4e-03, phase err 1.00 deg, leftover 2.0e-05 |
| V4a | MIN_0010_01 | 0.009446 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | no flaws: gain err 9.4e-03, phase err 1.05 deg, leftover 1.8e-05 |
| V4b | AIR_0010_01 | 8.385e-10 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 8.4e-10, phase err 1.74 deg, leftover 5.8e-16 |
| V4b | DIS_0010_00 | 1.063e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.1e-09, phase err 2.06 deg, leftover 5.8e-16 |
| V4b | DIS_0010_01 | 1.229e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.2e-09, phase err 2.42 deg, leftover 5.8e-16 |
| V4b | INS_0010_02 | 8.979e-10 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 9.0e-10, phase err 2.21 deg, leftover 5.8e-16 |
| V4b | INS_0010_03 | 1.027e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.0e-09, phase err 2.31 deg, leftover 5.8e-16 |
| V4b | MA1_0010_00 | 1.147e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.1e-09, phase err 1.83 deg, leftover 5.8e-16 |
| V4b | MA1_0010_01 | 1.107e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.1e-09, phase err 1.71 deg, leftover 5.8e-16 |
| V4b | MAV_0010_00 | 1.03e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.0e-09, phase err 1.16 deg, leftover 5.8e-16 |
| V4b | MAV_0010_01 | 1.209e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.2e-09, phase err 1.19 deg, leftover 5.8e-16 |
| V4b | MIN_0010_00 | 1.237e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.2e-09, phase err 1.96 deg, leftover 5.8e-16 |
| V4b | MIN_0010_01 | 1.056e-09 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | phase sign flipped: gain err 1.1e-09, phase err 2.03 deg, leftover 5.8e-16 |
| V4c | AIR_0010_01 | 0.0005789 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 5.8e-04, phase err 0.00 deg, leftover 4.4e-06 |
| V4c | DIS_0010_00 | 0.001835 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 1.8e-03, phase err 0.01 deg, leftover 3.4e-05 |
| V4c | DIS_0010_01 | 0.001279 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 1.3e-03, phase err 0.00 deg, leftover 3.2e-05 |
| V4c | INS_0010_02 | 0.00315 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 3.1e-03, phase err 0.02 deg, leftover 1.6e-05 |
| V4c | INS_0010_03 | 0.004004 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 4.0e-03, phase err 0.02 deg, leftover 2.2e-05 |
| V4c | MA1_0010_00 | 0.001853 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 1.9e-03, phase err 0.01 deg, leftover 2.2e-06 |
| V4c | MA1_0010_01 | 0.003626 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 3.6e-03, phase err 0.02 deg, leftover 1.2e-05 |
| V4c | MAV_0010_00 | 0.002439 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 2.4e-03, phase err 0.01 deg, leftover 4.1e-06 |
| V4c | MAV_0010_01 | 0.003714 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 3.7e-03, phase err 0.02 deg, leftover 7.7e-06 |
| V4c | MIN_0010_00 | 0.004901 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 4.9e-03, phase err 0.02 deg, leftover 2.0e-05 |
| V4c | MIN_0010_01 | 0.006016 |  | gain 0.0001, phase 0.01 deg, leftover 1e-06 | FAIL (as required) | imbalance without the filter: gain err 6.0e-03, phase err 0.03 deg, leftover 1.8e-05 |
| Blind | AIR_0010_01 | 0.0206 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0077); messages alone /rho/ 0.0206 |
| Blind | DIS_0010_00 | 0.02059 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0092); messages alone /rho/ 0.0206 |
| Blind | DIS_0010_01 | 0.02058 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0106); messages alone /rho/ 0.0206 |
| Blind | INS_0010_02 | 0.02057 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0096); messages alone /rho/ 0.0206 |
| Blind | INS_0010_03 | 0.02057 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0101); messages alone /rho/ 0.0206 |
| Blind | MA1_0010_00 | 0.02058 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0080); messages alone /rho/ 0.0206 |
| Blind | MA1_0010_01 | 0.02058 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0074); messages alone /rho/ 0.0206 |
| Blind | MAV_0010_00 | 0.02058 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0054); messages alone /rho/ 0.0206 |
| Blind | MAV_0010_01 | 0.02057 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0059); messages alone /rho/ 0.0206 |
| Blind | MIN_0010_00 | 0.02057 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0087); messages alone /rho/ 0.0206 |
| Blind | MIN_0010_01 | 0.02057 |  | - | reported | /blind with flaws - file/ (file /rho/ 0.0090); messages alone /rho/ 0.0206 |

Effect sizes:

V1: worst gain error 1.3e-09 (limit 0.0001). Blind measurement on the real messages: the messages alone show |rho| 0.0206; with the flaws the blind value is 0.0206-0.0206 away from the file's value, so a blind check with these messages cannot see the step.

## 4. Verdict

**PASS**

## 5. Measured vs assumed

- Measured from the data: the flaw values and filter shape of every recording (measurement files, A0)
- Assumed (with source or range): the filter's value between the file's 64 steps is the linear interpolation in dB (as the step itself does)

## Notes

This replaces nothing in the held-out check (A4_receiver_flaws_heldout.md); it adds that the step applies exactly the file's values to the real protocol messages, whatever they hold. It is an algebra check: the step is linear in the message and its conjugate, so there is no real-vs-real spread (V2, V3, V5 do not apply). The tolerances were set on made-up flaws before these rules (float32 output). Exploratory numbers seen before: the messages' own blind mirror 0.0157 (16 Dec).

## Independent validation

Validated by Ahmad Milhem, 2026-12-19, commit f147d5f, reproduced: yes. Pass rules and mathematical formulation reviewed. All 6 unit tests and 11 recording profiles passed, all 33 negative controls were caught, and the evidence was reproduced exactly.

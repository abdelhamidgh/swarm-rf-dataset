# Gate report: A4 receiver flaws: known-message fit with the real protocol messages (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-19 · Commit: c086466

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| V1 known message (real protocol messages) | every protocol message type, 40 messages each, through apply_receiver_flaws with the recording's file (11 recordings with flaw values); per message a least-squares fit y = mu H(x) + nu H(conj x), H from the file's filter shape (computed independently of the step); q_gain and phase recovered from mu and from nu; worst message reported | every message: /q_gain - file/ <= 0.0001 and /phase - file/ <= 0.01 deg (both ways), fit leftover <= 1e-06 of the message power |
| V4a negative control: no flaws | the same messages without apply_receiver_flaws, the same fit with the file's H | must FAIL V1 on every recording (any of the three limits broken) |
| V4b negative control: phase sign flipped | the file's flaws with iq_phase_deg of the opposite sign (a convention mistake) | must FAIL V1 on every recording |
| V4c negative control: imbalance without the filter | q_gain and phase applied, the filter left out | must FAIL V1 on every recording |
| Blind measurement (reported) | the mirror ratio measured blind (A4's method, 0.6-2.2 MHz) on all the real messages, without and with the recording's flaws, vs the file's mirror ratio | reported, no pass rule (shows the messages' own mirror) |

Rules fingerprint: sha256:2c14076b2fc3d8dab9731d8eaf2519cab89dbfa0828daf7f81cef47932912d5f

(Sections 2-5 are written by write_gate_report after the run.)

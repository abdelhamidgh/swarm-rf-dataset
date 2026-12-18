# Gate report: A4 receiver flaws: V2-V5 (held out, Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-18 · Commit: 0fb5686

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

(Sections 2-5 are written by write_gate_report after the run.)

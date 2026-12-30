# Gate report: B8 packet loss (does the other drone hear the message?)

Owner: Abdelhamid Ghannam (M3) · Validator: Mohammad Maali (M1) · Date: 21 Dec 2026 · Commit: 1b85f16 (rules: 7e14022)
· Tests: `tests/test_b8_loss.py` · Seeds: fixed in the tests (no separate evidence file)

Status: **PASS (21 Dec); validated by M1 on 27 Dec (reproduced, section 6).** Rules written before any run. Builds on B1 (positions) and B2 (shadowing).

## 0. What B8 does
B8 changes only **who hears what** (ACKs, resends, labels), never the recorded IQ. For a message from node A to
node B (`loss_model: a2a_qpsk`, traffic mode `simulated`):

1. **Link SNR** (Es/N0 at B, dB):
   `Es/N0 = P_tx − PL(d_AB) + S_AB + F_AB − (−174 + 10 log10(R_s) + NF)`
   - d_AB from the B1 positions; the GCS stands on the ground at `gcs_position_m` (default (20, 0, 1.5) m). (Change
     to B1 made here: the GCS used to get a random drone position; its messages to the ground receiver now use
     free space, because the aerial B1 models do not apply to a ground-to-ground link.)
   - PL = free space at 1 m + 10 n log10(d), n = `a2a_ple` (default 2.0 = free space).
   - S_AB = B2 shadowing of the link (same σ, the link A–B is the same both ways); F_AB = B3 fading power when on.
   - R_s = fs / sps = 3 Msym/s; NF = `a2a_noise_figure_db`; P_tx = `a2a_tx_power_dbm`.
2. **Packet error rate, exact for our receiver.** One symbol: the I and Q decisions are wrong independently with
   p = Q(√(Es/N0)). Our mapping is **not Gray** (00→1+j, 01→−1+j, 10→−1−j, 11→1−j; M2's note), so in one symbol
   bit b0 is wrong when Q is wrong and bit b1 is wrong when exactly one of I, Q is wrong (b0 error p,
   b1 error 2p(1−p), BER 1.5p − p², Gray would give p). The receiver (`Message.parse_on_air_bits`)
   - accepts the preamble with ≤ 3 wrong bits of 26,
   - majority-votes the 7 header copies and the N body copies (N = 7–15 by type; copies of one bit sit in
     different symbols, so they are independent, but b0 and b1 of one symbol position are not),
   - then checks the CRC-16.

   So P(decoded) = P(preamble ≤ 3 errors) × Π over symbol positions of P(both voted bits right), computed exactly by
   counting the four per-copy outcomes (right / I wrong / Q wrong / both). A wrong voted bit always fails
   (CRC misses 2⁻¹⁶ of them: neglected, stated).
3. **Draw:** received if a uniform draw ≥ PER (own random stream per link and message).

## 1. Parameters and sources (verified from the source text)
| Parameter | Value | Source |
|---|---|---|
| P_tx (e.i.r.p.) | **16 dBm** = min(20 dBm, 10 dBm/MHz × 4.05 MHz occupied) | ETSI EN 300 328 V2.2.2 §4.3.2.2.3 (20 dBm) and §4.3.2.3.3 (10 dBm/MHz); FCC §15.247(b)(3) allows 1 W (not used: EU limit is stricter) |
| NF | **8 dB** (conservative) | Ettus USRP B200/B210 spec "< 8 dB"; AD9361 datasheet 3 dB at 2.4 GHz (range test) |
| A2A path loss | n = 2.0 (free space) | Khawaja et al. COMST 2019: "AA communications is similar to free space"; Liu et al. IEEE Access 7 (2019) 98832: n = 2.27–2.72 at 50–10 m altitude (range test) |
| QPSK per-dimension error | p = Q(√(Es/N0)) | standard coherent QPSK (P_s = 2p − p²) |

Link budget with the defaults: Es/N0 = 37.0 dB at 100 m, 17.0 dB at 1 km. The exact PER is 50% at about 2–4 dB
(depends on the type) and < 0.3% above 8 dB, so **in free space with the legal power a swarm link under ~1 km
almost never loses a packet**; losses come from shadowing and fading (B2, B3) or longer distances. This is a
result to report, not a reason to change the parameters.

## 2. Pass rules (written BEFORE any run)
| Check | Metric | Pass rule |
|---|---|---|
| V1a formula pieces | p, preamble term, voting term vs hand values; BER of our mapping = 1.5p − p² (Monte Carlo, 10⁶ symbols) | \|difference\| < 1e-9 (exact pieces); BER inside its binomial 99.9% interval |
| V1b PER vs the real decoder | for every message type and Es/N0 ∈ {1, 3, 5} dB: 4,000 real messages (`build_on_air_bits`) → our QPSK mapping → AWGN → hard decisions → `parse_on_air_bits` | the decoded share inside the binomial 99.9% interval of 1 − PER (15 cells; all must pass) |
| V1c link budget | Es/N0 at 100 m and 1 km vs hand values | \|difference\| < 0.01 dB |
| V1d traffic | simulated traffic with B8 on and P_tx lowered so that PER ≈ 0.3–0.7 (forced test point) | share of non-ACK messages that are ACKed on the first try inside the binomial 99.9% interval of (1 − PER_msg)(1 − PER_ack); resends > 0 |
| V4 off must fail | the same V1d check with `loss_model: off` (loss_prob 0) | must FAIL (everything heard) |
| V4b wrong mapping must fail | V1b with the PER of a Gray mapping (BER p, independent bits) | must FAIL in at least one cell |
| Range test | PER at 100 m – 2 km for NF 3–8 dB, P_tx 10–20 dBm, n 2.0–2.72 | reported (no pass rule) |
| V5 ablation | — | covered by V4 |

Honest notes, fixed before the run:
- Perfect timing and frequency synchronisation and coherent detection are assumed: a stated limit (it makes losses
  rarer, not more common).
- No interference from other messages: they never overlap by construction (joint silent gaps / TDMA).

## 3. Results
Run on the code after the commit of these rules (`tests/test_b8_loss.py`, `scripts/b8_range_test.py`; seeds in the
tests).
- **V1a:** p, preamble term (brute-force enumeration), voting term (simulation of its definition): pass. BER of our
  mapping over 10⁶ bits at 4 dB = 1.5p − p² (inside 99.9% interval) and **not** p (Gray): pass.
- **V1b:** the exact PER matches the **real decoder** for all 5 message types × Es/N0 1, 3, 5 dB (15 cells,
  4,000 real messages each): pass. **V4b:** the Gray / independent-bits formula fails in at least one cell for every
  type: pass (so M2's non-Gray note matters for the PER, through the correlated bits of one symbol and the 2p(1−p)
  error of bit b1).
- **V1c:** Es/N0 = 37.04 dB at 100 m and 17.04 dB at 1 km (hand values): pass.
- **V1d** (forced test point P_tx = −18 dBm, 40 runs of 2 s, 469 ACKed first tries): 341 acked on the first try,
  formula 333.2 ± 5.5 (z = 1.4, inside 99.9%): pass; 290 resends.
- **V4:** with B8 off: 469 / 469 acked (z = 24.8): fails as it must; 0 resends.
- **Range test** (no pass rule): with free space (n = 2) loss starts beyond 1.5–9 km; with the low-altitude A2A
  exponent n = 2.72 (Liu et al., 10 m altitude) it starts at 220–800 m, inside swarm distances.

| P_tx (dBm) | NF (dB) | n | type | Es/N0 at 100 m (dB) | d at PER 1% (m) | d at PER 50% (m) |
|---|---|---|---|---|---|---|
| 10 | 3 | 2 | BEACON | 36.0 | 2,784 | 4,683 |
| 10 | 3 | 2 | TASK_ASSIGN | 36.0 | 2,763 | 4,056 |
| 10 | 3 | 2.27 | BEACON | 30.6 | 1,084 | 1,713 |
| 10 | 3 | 2.27 | TASK_ASSIGN | 30.6 | 1,078 | 1,510 |
| 10 | 3 | 2.72 | BEACON | 21.6 | 341 | 500 |
| 10 | 3 | 2.72 | TASK_ASSIGN | 21.6 | 339 | 450 |
| 10 | 8 | 2 | BEACON | 31.0 | 1,563 | 2,636 |
| 10 | 8 | 2 | TASK_ASSIGN | 31.0 | 1,556 | 2,284 |
| 10 | 8 | 2.27 | BEACON | 25.6 | 652 | 1,034 |
| 10 | 8 | 2.27 | TASK_ASSIGN | 25.6 | 649 | 909 |
| 10 | 8 | 2.72 | BEACON | 16.6 | 223 | 328 |
| 10 | 8 | 2.72 | TASK_ASSIGN | 16.6 | 222 | 295 |
| 16 | 3 | 2 | BEACON | 42.0 | 5,556 | 9,346 |
| 16 | 3 | 2 | TASK_ASSIGN | 42.0 | 5,515 | 8,095 |
| 16 | 3 | 2.27 | BEACON | 36.6 | 1,993 | 3,151 |
| 16 | 3 | 2.27 | TASK_ASSIGN | 36.6 | 1,983 | 2,777 |
| 16 | 3 | 2.72 | BEACON | 27.6 | 566 | 831 |
| 16 | 3 | 2.72 | TASK_ASSIGN | 27.6 | 564 | 747 |
| 16 | 8 | 2 | BEACON | 37.0 | 3,120 | 5,261 |
| 16 | 8 | 2 | TASK_ASSIGN | 37.0 | 3,105 | 4,557 |
| 16 | 8 | 2.27 | BEACON | 31.6 | 1,199 | 1,897 |
| 16 | 8 | 2.27 | TASK_ASSIGN | 31.6 | 1,194 | 1,672 |
| 16 | 8 | 2.72 | BEACON | 22.6 | 371 | 544 |
| 16 | 8 | 2.72 | TASK_ASSIGN | 22.6 | 370 | 489 |
| 20 | 3 | 2 | BEACON | 46.0 | 8,806 | 14,813 |
| 20 | 3 | 2 | TASK_ASSIGN | 46.0 | 8,741 | 12,831 |
| 20 | 3 | 2.27 | BEACON | 40.6 | 2,991 | 4,730 |
| 20 | 3 | 2.27 | TASK_ASSIGN | 40.6 | 2,969 | 4,169 |
| 20 | 3 | 2.72 | BEACON | 31.6 | 795 | 1,167 |
| 20 | 3 | 2.72 | TASK_ASSIGN | 31.6 | 791 | 1,049 |
| 20 | 8 | 2 | BEACON | 41.0 | 4,945 | 8,339 |
| 20 | 8 | 2 | TASK_ASSIGN | 41.0 | 4,921 | 7,224 |
| 20 | 8 | 2.27 | BEACON | 35.6 | 1,800 | 2,847 |
| 20 | 8 | 2.27 | TASK_ASSIGN | 35.6 | 1,792 | 2,509 |
| 20 | 8 | 2.72 | BEACON | 26.6 | 521 | 764 |
| 20 | 8 | 2.72 | TASK_ASSIGN | 26.6 | 518 | 687 |

## 4. Verdict
**PASS** (V1a–V1d, V4, V4b). Validator sign-off pending (section 6).

## 5. Measured vs assumed
- Assumed (from sources): P_tx, NF, n, ideal synchronisation.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Mohammad Maali (M1)
- Pass rules committed before the run (commit of the rules: 7e14022, of the run: 1b85f16, which holds the code and
  the section 3 results together): yes
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes (on phaseB 0b8937a:
  `tests/test_b8_loss.py` 21/21 pass, which hold V1a-V1d, V4 and V4b with their seeds; `scripts/b8_range_test.py`)
- Numbers equal to section 3 (or the difference explained): the range-test table is identical, 36 of 36 rows. V1d's
  counts (341 vs 333.2) are inside the test, which passes; there is no separate evidence file to compare them with.
- Main formula read in the code (`scenario/loss.py`): the link budget (free space at 1 m + 10 n log10 d; noise
  -174 + 10 log10 R_s + NF); p = Q(sqrt(Es/N0)); the non-Gray mapping (b0 wrong with Q; b1 wrong when exactly one
  of I, Q is wrong); the preamble term (per symbol 0 / 1 / 2 wrong bits with (1-p)^2, p, p(1-p)) and the voting
  term (four per-copy outcomes, b0 errors = Q-only + both, b1 errors = Q-only + I-only) checked by hand: correct.
- `Validated by Mohammad Maali (M1), 2026-12-27, commit 0b8937a, reproduced: yes, notes: validated after the merge
  into phaseB; the header's date, commit and seed are still placeholders; no evidence file (results come from the
  seeded tests)`

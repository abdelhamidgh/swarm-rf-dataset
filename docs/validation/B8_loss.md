# Gate report: B8 packet loss (does the other drone hear the message?)

Owner: Abdelhamid Ghannam (M3) · Validator: Mohammad Maali (M1) · Date: <run date> · Commit: <run hash>
· Tests: `tests/test_b8_loss.py` · Seed: <new seed>

Status: **pass rules (written before any run).** Builds on B1 (positions) and B2 (shadowing).

## 0. What B8 does
B8 changes only **who hears what** (ACKs, resends, labels), never the recorded IQ. For a message from node A to
node B (`loss_model: a2a_qpsk`, traffic mode `simulated`):

1. **Link SNR** (Es/N0 at B, dB):
   `Es/N0 = P_tx − PL(d_AB) + S_AB + F_AB − (−174 + 10 log10(R_s) + NF)`
   - d_AB from the B1 positions; the GCS stands on the ground at `gcs_position_m` (default (20, 0, 1.5) m).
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
## 4. Verdict
## 5. Measured vs assumed
- Assumed (from sources): P_tx, NF, n, ideal synchronisation.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Mohammad Maali (M1)
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

# Gate report: B2 shadowing (a random gain per link: buildings, trees, the drone's body)

Owner: Abdelhamid Ghannam (M3) · Validator: Mohammad Maali (M1) · Date: 21 Dec 2026 · Commit: 6610a18 (run 2, report 14cc4dd; run 1 20076df FAIL, kept; rules: ade5115, V1e' 91ab0de)
· Script: `scripts/validate_shadowing.py` · Seed: 4242

Status: **run 1 FAIL (kept); run 2 PASS (21 Dec); validated by M1 on 27 Dec (reproduced, section 6).** Rules written before any run. Builds on B1 (`docs/validation/B1_distance.md`).

## 0. What B2 does
Every link (drone → ground receiver) gets a log-normal shadowing value S in dB, added to the message's SNR after B1:

    SNR = msg_snr_db − (PL(d, h) − PL(ref)) + S,      S ~ Normal(0, σ²)

- **σ** (`shadow_model`):
  - `fixed`: σ = `shadow_sigma_db` for every link;
  - `tr36777_rma` / `tr36777_uma`: σ from the drone's altitude h (3GPP TR 36.777 Table B-3, LOS):
    RMa-AV 4.2·exp(−0.0046 h), UMa-AV 4.64·exp(−0.0066 h) (2.4–3.7 / 2.1–3.8 dB at h = 30–120 m).
  The layer is on when `shadow_sigma_db` > 0 (it is the on switch and, for `fixed`, the value).
- **Over time** (`shadow_decorr_s` = τ): exponential correlation R(Δt) = exp(−|Δt|/τ) (Gudmundson 1991; the form of
  3GPP TR 38.901 eq. 7.4-5, R(Δx) = exp(−|Δx|/d_cor), with Δx = v·Δt). Drawn exactly for any message order (an
  Ornstein–Uhlenbeck process, conditioned on the nearest earlier and later values of the same link).
  **Default τ = 0: one value per link per pair.** B1 holds each drone in one place per pair, so its shadowing does not
  change either (TR 36.777 A.2.4 redraws it only after 25 m of travel; the 3GPP correlation distance is 37 m for
  UMa / RMa LOS, TR 38.901 Table 7.5-6, and a drone moves ≤ 30 m in a 2 s recording).
- Each link has its own random stream; links are independent (drones are mostly ≫ 37 m apart: stated limit).
- A new pair = a new ScenarioChannel = new values.

## 1. Sources (verified from the source text)
| Fact | Value | Source |
|---|---|---|
| σ_SF, LOS, terrestrial | 4 dB (UMa, UMi, RMa) | 3GPP TR 38.901 V17.0.0, Table 7.4.1-1 |
| σ_SF, NLOS | 6 (UMa), 7.82 (UMi), 8 (RMa) dB | same |
| σ_SF aerial LOS | RMa-AV 4.2·exp(−0.0046 h), UMa-AV 4.64·exp(−0.0066 h) | 3GPP TR 36.777 V15.0.0, Table B-3 |
| SF correlation distance | UMa / RMa LOS 37 m, UMi LOS 10 m | 3GPP TR 38.901, Table 7.5-6 |
| Autocorrelation | R(Δx) = exp(−\|Δx\|/d_cor) | TR 38.901 eq. 7.4-5; Gudmundson, Electron. Lett. 27(23) 1991 |
| Measured A2G σ, ground station 1.5 m | 2.79–5.3 dB (3.1–5.3 GHz, UAV 16 m) | Khawaja et al., GLOBECOM 2016, via Khawaja et al. IEEE COMST 2019 Table V |
| Measured A2A σ, 2.4 GHz | 5.47 / 5.14 / 3.61 / 1.91 dB at 10 / 20 / 30 / 50 m altitude | Liu et al., IEEE Access 7 (2019) 98832 |

## 2. Pass rules (written BEFORE any run)
| Check | Metric | Pass rule |
|---|---|---|
| V1a spread | 20,000 links, σ = 4 dB, `fixed` | sample std within ±3% of σ; mean within ±0.1 dB of 0; KS vs Normal(0, σ) p > 0.01 |
| V1b σ(h) | 3GPP AV formulas at h = 30, 60, 120 m vs hand values | \|difference\| < 0.001 dB |
| V1c over time | τ = 1 s: 4,000 links, values at lags 0.1, 0.5, 1, 2 s (in random order) | correlation within ±0.05 of exp(−Δt/τ); std at every time within ±5% of σ |
| V1d constant | τ = 0 | every message of a link in a pair has exactly the same S |
| V1e end to end | B1 `free_space` + B2 `fixed` σ = 4 dB, ≥ 100 drone layouts per recording; measured SNR (A2 measurement) − B1's expected SNR, one value per link (median over its messages) | std of the per-link values within ±15% of σ **and** its 95% bootstrap interval contains σ; mean within ±0.5 dB of 0 |
| V4 off must fail | the same with `shadow_sigma_db: 0` | the std must be < 1 dB, so V1e must FAIL |
| Literature range | σ used by every scenario preset | inside 1.9–5.5 dB (measured A2G / A2A above) or the 3GPP values (2.1–8 dB) |
| V5 ablation | — | covered by V4 |

Honest notes, fixed before the run:
- V1a–V1d test our code against its own definition (known truth). V1e tests that the value reaches the data and is
  measured back blind. There is no real recording with known shadowing to compare with: σ comes from published
  measurements and 3GPP, and is reported as an assumed value (section 5).
- The measurement error of the A2 method (~0.1–0.2 dB, B1 V1d) adds in quadrature and is negligible at σ = 4 dB.

## 3. Results
**Gate run 1** (commit 20076df, seed 2112, 100 layouts × 2 recordings = 400 links, σ = 4 dB;
`B2_shadowing_evidence_run1_fail.json`): **FAIL.**
- std of the per-link values 3.88 dB, 95% interval 3.62–4.13 (contains 4): pass; within ±15%: pass.
- mean −0.66 dB: **fails** the ±0.5 dB rule.
- control (off): std 0.09 dB, fails V1e as it must.

Diagnosis (after the run, disclosed):
- The blind measurement has no SNR-dependent error: constant −0.20 dB on AIR_0001_00 from 5 to 36 dB (A2's
  known floor-halves offset).
- The 400 values the code actually **drew** have mean −0.36 dB (AIR layouts) and −0.75 dB (MA1 layouts); the
  measured means are −0.55 / −0.76. So the data carry exactly the drawn values; the drawn sample is just unlucky
  (sampling SE of the mean = 4/√400 = 0.2 dB, plus the −0.1 to −0.2 dB A2 offset).
- So the mean rule was **badly designed**: it tested the luck of 400 draws, not the code. The generator's mean is
  already tested on 20,000 draws by V1a (pass).

## 3b. Revised rule (written after run 1, before run 2; disclosed)
| Check | Metric | Pass rule |
|---|---|---|
| V1e' per link | per link: median over its messages of (measured SNR − B1 expected SNR − the drawn S of that link, from the insertion log) | median \|value\| ≤ 0.5 dB and ≥ 95% of links within ±1.0 dB (the B1 V1d tolerance) |
| V1e std | unchanged | std of (measured − B1 expected) per link within ±15% of σ and its 95% bootstrap interval contains σ |
| mean | replaced | mean of the measured per-link values minus mean of the drawn values within ±0.3 dB |
| V4 | unchanged | with shadow off, std < 1 dB, V1e must FAIL |

**Gate run 2** (commit 6610a18, clean code, seed 4242, 100 layouts × 2 recordings = 400 links, σ = 4 dB;
`B2_shadowing_evidence.json`): **PASS.**
- V1e std: 4.10 dB, 95% interval 3.79–4.40 (contains 4; within ±15%): pass. Per recording 3.93 (AIR), 4.26 (MA1).
- V1e' vs the drawn values: median |measured − expected − drawn| 0.14 dB, 100% of links within ±1 dB; mean of
  measured − mean of drawn −0.10 dB (≤ 0.3): pass. (AIR −0.20 = A2's known offset; MA1 −0.01.)
- V4 control (off): std 0.09 dB < 1 dB, V1e fails as it must.
- V1a–V1d (`tests/test_b2_shadowing.py`): pass.

## 4. Verdict
**PASS** on gate run 2 (run 1 failed a badly designed mean rule; disclosed in section 3 and 3b). Validator
sign-off pending (section 6).
## 5. Measured vs assumed
- Assumed (from sources): σ, τ, independent links, LOS values only.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Mohammad Maali (M1)
- Pass rules committed before the run (commit of the rules: ade5115; run 1 20076df, FAIL, kept with its evidence;
  revised rule V1e' committed in 91ab0de before run 2; run 2 6610a18 / report 14cc4dd): yes
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes. On phaseB 0b8937a,
  `scripts/validate_shadowing.py --sigma 4 --draws 100 --snr 20 --seed 4242` on the same two recordings as B1;
  output compared with `B2_shadowing_evidence.json` value by value.
- Numbers equal to section 3 (or the difference explained): equal. All values agree to about 1e-7 or better
  (rounding); verdicts identical. Section 3 is typed by hand: every number in it (std 4.10, 3.79-4.40, 3.93 / 4.26,
  median 0.14, 100%, -0.10, -0.20 / -0.01, off 0.09) matches the evidence file.
- Main formula read in the code (`scenario/shadowing.py`, `channel.py`): S ~ Normal(0, sigma^2), one value per link
  (src, rx) and pair when tau = 0, each link on its own random stream; the OU bridge for tau > 0 (not used in the
  gate). The check script gives each recording its own seed (seed x 100 + k), so the 400 links are independent and
  the bootstrap by link is right. Run 1's drawn mean (about -0.56 dB, 2.8 standard errors) was therefore an unlucky
  draw (about 1 in 200); the generator's mean is tested on 20,000 draws (V1a) and run 2's drawn mean is +0.16 dB.
  The revised rule V1e' is stricter than the old mean rule, not looser.
- `Validated by Mohammad Maali (M1), 2026-12-27, commit 0b8937a, reproduced: yes, notes: validated after the merge
  into phaseB; the header's date, commit and seed are still placeholders (the values are in section 3)`

# Gate report: B1 distance (path loss sets each message's SNR)

Owner: Abdelhamid Ghannam (M3) · Validator: Mohammad Maali (M1) · Date: 22 Dec 2026 · Commit: b31de95 (report 1ee0271; rules: 415607f)
· Script: `scripts/validate_distance.py` · Seed: 3131

Status: **gate run PASS (22 Dec); validated by M1 on 27 Dec (reproduced, section 6).** Rules written before the gate run. A practice run of V1d on the 2 hovering recordings of this
laptop was made while writing the script (seed 11, 4 layouts, disclosed in section 3); the gate run uses a new seed.

## 0. What B1 does
Each drone gets one position per pair: horizontal distance r uniform in `drone_horizontal_m` (50–500 m), direction
uniform, altitude h uniform in `drone_altitude_m` (30–120 m); each drone has its own random stream, so the order of
the messages does not change where a drone is. The ground receiver is at (0, 0, `rx_height_m` = 1.5 m).

    SNR = msg_snr_db − (PL(d, h) − PL(ref_distance_m = 100 m, ref_altitude_m = 60 m))

`msg_snr_db` keeps its Phase A meaning (SNR over the receiver noise, decision P1) for a reference drone 100 m away
at 60 m altitude. Only path-loss **differences** are used, so transmit power, antenna gains and the receiver noise
cancel. With the defaults d runs 57.6–513.9 m and free space moves the SNR by +4.8 to −14.2 dB.

B1 is the **mean large-scale loss only**: the random part is B2 (shadowing), B3 (fading), B4 (echoes).

## 1. Models and sources (verified from the source text)
fc in GHz, d = 3-D distance in m, h = drone altitude in m.

| Name | Formula | Valid for | Source |
|---|---|---|---|
| `free_space` | 20 log10(4π d fc / c) (80.19 dB at 100 m) | LOS | Friis |
| `two_ray` | FSPL(d) − 20 log10\|1 + Γ(ψ) (d/d_r) e^(−j2π(d_r−d)/λ)\| | flat open ground | Maeng et al., IEEE OJAP 4 (2023) 1029, doi:10.1109/OJAP.2023.3322145 |
| `tr36777_rma` | max(23.9 − 1.8 log10 h, 20) log10 d + 20 log10(40π fc/3) | 10 < h ≤ 300 m, d2D ≤ 10 km | 3GPP TR 36.777 V15.0.0, Table B-2, RMa-AV LOS |
| `tr36777_uma` | 28.0 + 22 log10 d + 20 log10 fc | 22.5 < h ≤ 300 m, d2D ≤ 4 km | 3GPP TR 36.777 V15.0.0, Table B-2, UMa-AV LOS |

- **Two-ray reflection:** Γ = (ε sinψ − √(ε − cos²ψ)) / (ε sinψ + √(ε − cos²ψ)), vertical polarisation, ψ = grazing
  angle (ITU-R P.527-6 eq. 91 with θ = 90° − ψ; Γ → −1 at grazing). Ground = **medium dry ground, ITU-R P.2040-4
  Table 3**: ε′ = 15 f^−0.1 = 13.72, σ = 0.035 f^1.63 = 0.150 S/m at 2.4375 GHz, ε = ε′ − j 17.98 σ / f.
  Isotropic antennas (Maeng et al. fit well only with the measured antenna pattern: a stated limit).
- **Why TR 36.777 and not TR 38.901:** TR 38.901 covers ground users up to 22.5 m; drones at 30–120 m are the aerial
  (AV) case of TR 36.777. LOS only: RMa-AV is 100% LOS above 40 m; UMa-AV is 100% LOS only above 100 m (TR 36.777
  Table B-1), so `tr36777_uma` below 100 m is optimistic (stated limit; NLOS can be added with B2).
- **Limits of geometry:** TR 36.777 assumes a base station at 35 m (RMa) / 25 m (UMa); ours is a ground receiver at
  1.5 m. Path loss is the same both ways (reciprocity), but the antenna heights differ from the models' setup.
- **Not combined:** `two_ray` already holds the ground reflection, so the config refuses it together with B3 fading
  or B4 echoes (it would be counted twice). At 60 MS/s the ground echo is 0.6–9 ns late (< one 16.7 ns sample), so it is a
  gain, not a separate echo.
- **One position per pair:** a 2 s recording at 15 m/s moves a drone 30 m: < 0.6 dB free-space change at 500 m.

## 2. Pass rules (written BEFORE the gate run)
| Check | Metric | Pass rule |
|---|---|---|
| V1a geometry | 10,000 drawn positions | every value inside its range; mean of r, h, direction within 1% of the range middle; KS vs uniform p > 0.01 |
| V1b formulas | PL at fixed points vs hand values; Fresnel limits; two-ray → plane earth far away; P.2040 ground values | \|difference\| < 0.01 dB (two-ray far: < 0.5 dB) |
| V1c slope | log-distance fit of each model over 57.6–513.9 m | free space 2.00, UMa-AV 2.20, RMa-AV (23.9 − 1.8 log10 h)/10, all ± 0.01 |
| V1d end to end | SNR of the inserted messages measured blind from the data (A2 measurement, held-out half, band-off gaps), 40 drone layouts per recording, vs the SNR B1 says | median \|error\| ≤ 0.5 dB **and** ≥ 95% of messages within ± 1.0 dB, on every recording |
| V4 off must fail | the same messages built with `distance_model: off`, vs the same expected SNRs | must FAIL V1d |
| Literature range | path-loss exponent n of each model over our distances | inside the measured PLE range of A2G campaigns with a similar setup (UAV ≤ 120 m, ground receiver ≤ 3 m, d ≤ 500 m): **2.0–2.6** (table below) |
| V2/V3 real data | n fitted to AERPAW A2G RSS vs distance (doi:10.5061/dryad.ttdz08m8r, 3.4 GHz, rural, 5 ground towers; one tower = one unit) | the default model's n inside [min, max] of the 5 towers' n, widened by each tower's bootstrap 95% interval. **Runs when the data is downloaded** (Dryad needs a login; download asked of M1). If no member can get the data before the Phase B close, V2/V3 is reported as **not run** and stated as a limit (never as a pass) |
| V5 ablation | — | covered by V4 (B1 is one formula) |

Measured PLE used for the literature range (from Khawaja et al., IEEE COMST 21(3) 2019, doi:10.1109/COMST.2019.2915069, Tables III/V):

| Campaign | f (GHz) | UAV h (m) | Rx h (m) | max d (m) | PLE |
|---|---|---|---|---|---|
| Ahmed et al., IEEE Commun. Mag. 2016 (802.15.4) | 2.4 | 20 | 1.4 | 120 | 2.32 |
| Yanmaz et al., INFOCOM 2013 (open field) | 5.24 | 110 | 3 | 367 | 2.01 |
| Yanmaz et al., GLOBECOM Wkshp 2011 (urban / open) | 5.24 | 120 | 2 | 503 | 2.2–2.6 |

Survey-wide the measured PLE runs from about 1.5 to 4 (Khawaja et al.).

Honest notes, fixed before the run:
- The models' exponents are known from their formulas (V1c), so the literature range is a **consistency check**, not
  a blind test. The blind tests are V1d (measured from the data) and V2/V3 (real AERPAW data).
- AERPAW is at 3.4 GHz (ours 2.44 GHz): only the slope n is compared, not the dB level. AERPAW sends drone → tower
  (towers are higher than our 1.5 m receiver): stated as a limit.
- Two-ray: inside 514 m the breakpoint (1.5–5.9 km) is not reached; the fitted n is 1.90–2.07 for h = 30–120 m,
  with ripples of −4 to +6 dB around free space. Reported, not gated by V2/V3.

## 3. Results
Practice run (not the gate; seed 11, 4 layouts, `free_space`, msg_snr_db 20, recordings AIR_0001_00, MA1_0001_00,
code before the commit of these rules):
- First try found a **bug**: positions depended on which drone sent first (errors of ±9 dB on MA1). Fixed (one random
  stream per drone) and a test added.
- After the fix: median |error| 0.20 / 0.03 dB, 100% / 100% within ±1 dB; n measured from the data 2.00 / 2.00
  (formula 2.00); with the layer off n = 0.00 and V1d fails (as it must).

**Gate run** (commit b31de95, clean code, seed 3131, 40 drone layouts, `free_space`, msg_snr_db 20, recordings
AIR_0001_00, MA1_0001_00; `B1_distance_evidence.json`): **PASS.**
- V1d: AIR_0001_00 3,079 messages, median |error| 0.20 dB, 99.8% within ±1 dB (5–95% error −0.27 to −0.14 dB);
  MA1_0001_00 2,870 messages, median |error| 0.03 dB, 99.8% within ±1 dB (−0.22 to +0.07 dB). Distances 83–494 m.
  (The −0.2 dB on AIR is A2's known floor-halves offset. The same 40 layouts are used on both recordings.)
- Path-loss exponent measured from the data: 2.00 (AIR), 2.00 (MA1), 2.00 (both); formula 2.00.
- V4 control (layer off): fails V1d on both recordings, measured exponent 0.00.
- V1a–V1c (`tests/test_b1_distance.py`): pass. Literature range: model exponents 2.0–2.2 inside 2.0–2.6: pass.
- V2/V3 (AERPAW): **not run** (Dryad login; stated limit).

## 4. Verdict
**PASS** (V1a–V1d, V4, literature range). V2/V3 not run (stated limit). Validator sign-off pending (section 6).
## 5. Measured vs assumed
- Measured from the data: the SNR of each inserted message (V1d).
- Assumed: uniform positions in the ranges; one position per drone per pair; LOS; isotropic antennas; flat
  medium-dry ground (two-ray).

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Mohammad Maali (M1)
- Pass rules committed before the run (commit of the rules: 415607f, of the run: b31de95 / report 1ee0271): yes
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes. On phaseB 0b8937a,
  `scripts/validate_distance.py --model free_space --draws 40 --snr 20 --seed 3131` on AIR_0001_00 and MA1_0001_00
  (taken from DroneDetect V2 with the zip's CRC checked, conditioned, and measured with A0 together with the 12
  CLEAN measurement files); output compared with `B1_distance_evidence.json` value by value.
- Numbers equal to section 3 (or the difference explained): equal. Counts (3,079 / 2,870), shares within 1 dB,
  distance ranges and verdicts identical; medians, percentiles and fitted exponents equal to about 1e-8 (rounding:
  a later commit and another machine). Section 3's rounded values match the evidence file.
- Main formula read in the code: expected SNR = msg_snr_db + `pathloss.snr_offset_db(d, cfg, h)`, d from the
  channel's drone position to the receiver; the same layout for the real run and the off control (same seed).
- `Validated by Mohammad Maali (M1), 2026-12-27, commit 0b8937a, reproduced: yes, notes: validated after the merge
  into phaseB; the header's date, commit and seed are still placeholders (the values are in section 3); V2/V3
  (AERPAW) not run, as stated`

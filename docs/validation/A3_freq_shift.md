# Gate report: A3 frequency shift

Owner: Mohammad Ghabboun (Member 2) · Pass rules written: 2026-12-13, before any check was run ·
Results: pending

**The step.** Every real transmitter's crystal clock is slightly off, so its signal sits slightly above or
below the intended frequency. Each drone (and the GCS) gets one fixed offset per pair, drawn uniformly
within ±20 ppm (`freq_shift_ppm: 20`, up to ±48.75 kHz at 2437.5 MHz). Each message also starts at a random
carrier phase, because a radio's carrier phase is not reset to zero for every packet.

## 1. Pass rules (written BEFORE running)
| Check | Metric | Pass rule |
|---|---|---|
| V1a known truth | set shift vs measured shift, against the clean copy | all of the V1a rules below |
| V1b blind measurability | 95th percentile of \|error\|, estimator sees only the noisy message | ≤ 100 Hz at 10, 20 and 30 dB SNR (0 dB is reported, not judged) |
| V1c real pipeline | blind estimate vs the logged `freq_shift_hz` of every inserted message | all of the V1c rules below |
| V2 held-out real | N/A in Phase A | see section 5 |
| V3 real-vs-real margin | N/A in Phase A | see section 5 |
| V4 negative control | the V1c checker on four deliberately broken versions | each must FAIL V1c |
| V5 ablation | N/A in Phase A | see section 5 |

**V1a.** Shifts: ±100, ±1000, ±24375, ±48750 Hz and 1000 random ones from U(−48750, +48750) Hz. Signals:
a unit complex tone and one message of each of the 5 types. Estimator: least-squares line through
`unwrap(angle(y * conj(x)))` over the samples with |x| > 0.3 × rms (slope = shift, intercept = start phase).
PASS if, for every case:
- |error| < 1% of |shift| **and** < 1 Hz;
- start phase recovered within 1e-3 rad;
- relative change of mean power < 1e-5, and max | |y| − |x| | < 1e-6;
- length unchanged, output is complex64;
- shift 0 with phase 0 returns the very same object.

**V1b.** Estimator: `z = y**4` in complex128 (removes the QPSK data, leaves a line at 4 × shift), FFT
zero-padded 16×, search |f| ≤ 4 × 60 kHz, parabolic peak interpolation, divide by 4. 500 messages (random
types) per SNR in {0, 10, 20, 30} dB, shift U(±48750) Hz, phase U(0, 2π), white Gaussian noise. SNR = mean
message power / total noise power in the full 60 MHz band. Seed 2026.

**V1c.** The real pipeline (`assembly.run_batch`) with `freq_shift_ppm: 20`, `background_mode: both_real`,
every other Phase A step off. Two builds: seed 7 with `traffic_mode: simulated` (GCS included) and seed 8 with
`traffic_mode: per_gap`. For every inserted message, `pkt_start:pkt_end` is cut from the final stream and the
shift is estimated blind (V1b estimator). Messages that touch a real burst (either activity mask) are counted
and excluded. PASS if:
1. ≥ 99% of the remaining messages (both builds together) are within 200 Hz of their logged `freq_shift_hz`;
2. every (build, pair, sender) has exactly one logged offset;
3. Kolmogorov-Smirnov test of the offsets vs U(−20, +20) ppm: p > 0.01. One value per
   (build, pair, sender): the **median of the blind estimates**, not the log. With fewer than 20 values the
   test is reported as underpowered and V1c cannot be judged.

**V4.** Broken versions, made inside the validation script only, never in `src`, judged on the seed 7 build
with the same three rules:
(a) step off (ppm 0); (b) sign flipped; (c) ppm × sample rate instead of ppm × carrier frequency;
(d) a new offset for every message. Each must FAIL.

*Why rule 3 matters:* in (a) and (c) the log agrees with the (wrong) signal, so rules 1 and 2 alone would pass.
Only the spread test can catch them, and it needs at least 20 values. That is why V1c uses all available
recordings and measures the spread from the signal.

## 2. Data
- V1a, V1b: synthetic only (our own messages, `protocol/messages.py`).
- V1c, V4: 9 DroneDetect recordings of 5 drone models, 2 s each at 60 MS/s: `AIR_0001_00`, `INS_0001_00`,
  `MA1_0001_00`, `MAV_0001_00`, `PHA_0001_00`, `MA1_0010_00`, `MA1_0010_01`, `MAV_0010_00`, `MAV_0010_01`.
- None is held out: no value of this step is measured from the recordings. They are only the real background
  under the messages.
- Statistical unit: one drone's draw in one pair, not one message.

## 3. Results
Pending.

## 4. Verdict
Pending.

## 5. Measured vs assumed
- **Measured from the data:** nothing. V1a–V1c and V4 show that the step does what it says. They do **not**
  show that ±20 ppm is the right range for real drones.
- **Assumed: the range, uniform within ±20 ppm per drone.** Sources:
  - Keysight's 802.11 help page: ±25 ppm maximum for 802.11b/g and ±20 ppm for 802.11a. The number is for the
    symbol clock, and the page says the carrier must come from the same oscillator.
    (https://helpfiles.keysight.com/csg/89600B/Webhelp/Subsystems/wlan-ofdm/content/ofdm_symtblerrdata_symclkerr.htm)
  - Givehchian et al., *Practical Obfuscation of BLE Physical-Layer Fingerprints on Mobile Devices*: 1,000 real
    2.4 GHz BLE devices, bell-shaped, standard deviation 9.12 kHz ≈ 3.7 ppm.
    (https://wcsng.ucsd.edu/files/phy-obf.pdf)
  - *Wireless Fingerprinting via Deep Learning: The Impact of Confounding Factors*: a network trained only at
    exactly ±20 ppm fails on smaller offsets. (https://arxiv.org/pdf/2002.10791)
- **How to state it:** ±20 ppm is the usual oscillator tolerance. Measured 2.4 GHz devices cluster closer to
  zero, so our range is deliberately wider than typical. It is not the widest legal range (802.11b/g allows
  ±25 ppm). There is no drone measurement yet (planned: DRFF-R2, 26 DJI drones).
- **Why V2, V3 and V5 are N/A:** our protocol is invented, so there is no real carrier of it to compare with.
- **Assumed: the start phase**, uniform in 0–2π and independent for every message.
- **Left out, stated as limits:** Doppler (≤ 0.13 ppm at 40 m/s), drift of the offset within a recording (2 s),
  phase noise, and the matching error of the symbol clock (it comes from the same crystal).
- **Separate risk for the team:** before the shift, every message sits at exactly 0 Hz, the receiver's centre.
  ±48.75 kHz is small next to the ~4 MHz message width, so a model could still learn "energy at the centre"
  as a shortcut. This step does not remove that risk.

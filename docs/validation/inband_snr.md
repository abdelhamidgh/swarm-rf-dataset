# In-band SNR per recording (Member 1)

Team decision P1 (19 Dec): the pipeline's SNR is over the receiver noise of the full 60 MHz. This table gives the SNR inside the message's own band (centre +-2.025 MHz), from each recording's measurement file (A0). Made by `scripts/inband_snr.py`; rerun it to reproduce. No pass rule (a reported number).

- **Extra dB (noise only):** in-band SNR over the receiver noise = msg_snr_db + this. Flat noise would give +11.70 dB; the receiver's filter makes the noise uneven, so each recording differs.
- **Extra dB (noise + DC):** the DC offset is a constant tone at the centre, inside every message's band; counted like interference (as A2's SINR).
- **Shift:** the largest change of the noise-only value when the band moves by 20 ppm of the centre frequency (a typical transmitter offset).

| Recording | Noise share in band | Extra dB (noise only) | Extra dB (noise + DC) | DC share of the floor | In-band SNR at 20 dB (noise only / with DC) | Shift change (dB) |
|---|---|---|---|---|---|---|
| AIR_0010_00 | 0.0697 | +11.64 | +10.67 | 1.7% | 31.64 / 30.67 | 0.003 |
| AIR_0010_01 | 0.0694 | +11.62 | +11.19 | 0.7% | 31.62 / 31.19 | 0.001 |
| DIS_0010_00 | 0.0748 | +11.28 | +11.05 | 0.4% | 31.28 / 31.05 | 0.004 |
| DIS_0010_01 | 0.0745 | +11.39 | +10.08 | 2.6% | 31.39 / 30.08 | 0.004 |
| INS_0010_02 | 0.0557 | +12.64 | +11.23 | 2.1% | 32.64 / 31.23 | 0.002 |
| INS_0010_03 | 0.0559 | +12.70 | +10.30 | 4.0% | 32.70 / 30.30 | 0.002 |
| MA1_0010_00 | 0.0556 | +12.58 | +11.98 | 0.8% | 32.58 / 31.98 | 0.002 |
| MA1_0010_01 | 0.0559 | +12.61 | +11.34 | 1.9% | 32.61 / 31.34 | 0.002 |
| MAV_0010_00 | 0.0549 | +12.67 | +11.65 | 1.4% | 32.67 / 31.65 | 0.002 |
| MAV_0010_01 | 0.0549 | +12.66 | +11.77 | 1.2% | 32.66 / 31.77 | 0.002 |
| MIN_0010_00 | 0.0576 | +12.44 | +11.77 | 0.9% | 32.44 / 31.77 | 0.001 |
| MIN_0010_01 | 0.0576 | +12.45 | +11.68 | 1.1% | 32.45 / 31.68 | 0.001 |

Range over 12 recordings: noise only +11.28 to +12.70 dB; with the DC tone +10.08 to +11.98 dB.

Measurement files: code version b5ddd4d. The message's power is all inside its band and is set after the receiver flaws (A5's order), so it is exactly the configured value. Each noise-shape step (about 0.94 MHz) counts as flat across its width.

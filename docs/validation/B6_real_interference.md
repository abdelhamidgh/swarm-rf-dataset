# B6 on real interference recordings: burst statistics (Member 1)

Owner: Member 1 (Mohammad Maali) · Date: 2026-12-24 · Code: `realism.measure.burst_statistics`,
`scripts/measure_bursts.py` (detector as validated in `B6_burst_statistics_v3.md`) · Output:
`configs/realism/bursts_b6/` · Reported, not judged.

## 1. Data

Member 4's 36 interference recordings (BLUE, WIFI and BOTH; 6 drones x 2 runs each, the same drones and
run numbers as the 12 CLEAN recordings; separate flights, not paired), prepared with Member 4's
`prepare_b6.py` (branch `member4/b6-data`, see `B6_data_preparation.md`) from DroneDetect V2.

- **Independent reproduction of Member 4's preparation:** rebuilt from a separate download; Member 4's
  `verify_b6_data.py` gives an evidence file identical to his for all 36 recordings (36/36 PASS).
- On the way, three of my extracted BLUE files (AIR_0110_00, AIR_0110_01, DIS_0110_00) were found damaged:
  they failed the zip's own CRC. Re-extracted with the CRC checked, they match Member 4's. His data was right.
- The detector ran on all 48 recordings (12 CLEAN + 36), `corpus_catalog_all.csv`. The 12 CLEAN rows
  reproduce the committed CLEAN baseline (`configs/realism/bursts/`) exactly.

## 2. What the detector can and cannot see here

1. **It looks only outside the activity mask.** The mask is made from the total power, so it also takes in
   interference. Its share grows from 0.135 (CLEAN) to 0.246 (BLUE), 0.204 (WIFI) and 0.299 (BOTH); it is
   larger than the CLEAN twin's in 35 of 36 recordings (exception MA1_1010_01: 0.094 vs 0.110). So the
   numbers below are **lower bounds** for the interference; the mask growth is an estimate of how much of
   it sits inside the mask.
2. **No own-band labels** for the 36 new recordings (they have no A0 band-times file), so the drone's own
   bursts outside its mask are counted too. The CLEAN twin shows what the drone does without interference
   (e.g. MA1's own wide bursts, duty 0.31 in CLEAN).
3. Two recordings per drone and condition; between-flight spread is large.

## 3. Results (medians over the 12 recordings of each condition; rates per second of quiet time)

| Condition | Mask share | Wide bursts (>= 10 MHz) | Narrow fixed 98 us hops | Other narrow (< 3 MHz) bursts | Their median length | 90th pct length |
|---|---|---|---|---|---|---|
| CLEAN | 0.135 | 0 /s | 251 /s | 308 /s | 79 us | 604 us |
| BLUE | 0.246 | 0 /s | 208 /s | 419 /s | 127 us | 679 us |
| WIFI | 0.204 | 16 /s | 253 /s | 297 /s | 77 us | 533 us |
| BOTH | 0.299 | 21 /s | 261 /s | 507 /s | 148 us | 730 us |

Change against each drone's CLEAN pair (mean of the two runs):

| Drone | Mask share BLUE / WIFI / BOTH | Other narrow bursts BLUE / WIFI / BOTH (/s) | Wide bursts BLUE / WIFI / BOTH (/s) |
|---|---|---|---|
| AIR | +0.14 / +0.11 / +0.23 | +49 / +20 / +725 | 0 / +148 / +6 |
| DIS | +0.17 / +0.08 / +0.10 | +337 / +113 / +282 | +55 / +24 / -2 |
| INS | +0.08 / +0.02 / +0.06 | +48 / +155 / +554 | 0 / +53 / +11 |
| MA1 | +0.14 / +0.02 / +0.18 | +128 / -45 / +100 | -188 / -188 / -153 |
| MAV | +0.06 / +0.15 / +0.28 | +99 / -50 / -44 | 0 / +35 / +90 |
| MIN | +0.08 / +0.03 / +0.14 | +129 / -128 / +191 | 0 / +1 / +92 |

(MA1's wide bursts in CLEAN are its own wide signal; with interference they fall into its mask.)

## 4. What it shows

- **Bluetooth (BLUE, BOTH):** more narrow bursts of varying length outside the mask in 6 of 6 drones
  (BLUE) and 5 of 6 (BOTH), and longer ones (median 79 us -> 127 / 148 us), about 0.8-0.9 MHz wide: the
  Bluetooth packet pattern. Not seen in WIFI (297 /s, as CLEAN).
- **Wi-Fi (WIFI, BOTH):** wide bursts outside the mask in 5 of 6 drones with WIFI (MA1 is masked by its own
  wide signal), but with a small duty cycle (median 0.1-0.2% of the quiet time) except AIR_1010 (25%). Most
  Wi-Fi time is inside the mask: WIFI adds +0.07 to the mask share on average.
- **The fixed 98 us hops are in every condition at about the same rate** (208-261 /s): it is not
  interference that comes and goes with BLUE / WIFI; consistent with the drone system's own control link
  (the CLEAN-baseline hypothesis).

## 5. Consequences

1. For the B6 layer: use these outside-mask distributions (rate, length, width) as **lower bounds** and
   take the mask growth as the share of interference not seen here.
2. For the final build: if interference recordings are used as backgrounds, the pipeline treats
   interference as drone activity (messages kept out of it, fewer gaps). Team decision (#49 / B6 gate).
3. Separating interference from the drone inside the mask (e.g. with the drone's own band from its CLEAN
   twin) is a stated follow-up, not done here.

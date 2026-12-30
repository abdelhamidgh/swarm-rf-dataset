# Burst statistics per recording (B6 measurements, Member 1)

Made by `scripts/measure_bursts.py` (realism.measure.burst_statistics). Bursts in the quiet time (+-0.5 MHz around 0 Hz not judged); reported, not judged (the B6 gate judges them). The outside_* columns: only the bursts outside the recording's own bands (find_band's band times; in a CLEAN recording, the bands are the drone's own weak signal). Durations in us, bandwidths in MHz, levels in dB over the noise per Hz.

| recording | condition | quiet_s | activity_share | n_bursts | rate_per_s | duty_cycle | occupancy | duration_us_median | bandwidth_mhz_median | level_db_median | share_narrow | share_wide | n_in_known_band | n_band_unknown | outside_n | outside_rate_per_s | outside_duty_cycle | outside_bandwidth_mhz_median | outside_share_narrow | outside_share_wide | activity_share_clean_twin |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AIR_0010_00 | clean | 1.79 | 0.104 | 993 | 555 | 0.517 | 0.0357 | 503 | 1.41 | 9.08 | 0.99 | 0 | 388 | 187 | 418 | 234 | 0.0695 | 1.22 | 0.983 | 0 | 0.104 |
| AIR_0010_01 | clean | 1.77 | 0.11 | 996 | 561 | 0.76 | 0.0327 | 1.02e+03 | 1.25 | 7.45 | 1 | 0 | 580 | 229 | 187 | 105 | 0.0257 | 1.15 | 1 | 0 | 0.11 |
| DIS_0010_00 | clean | 1.67 | 0.159 | 208 | 124 | 0.0106 | 0.00222 | 55.5 | 2.85 | 10.3 | 0.534 | 0.0769 | 0 | 0 | 208 | 124 | 0.0106 | 2.85 | 0.534 | 0.0769 | 0.159 |
| DIS_0010_01 | clean | 1.66 | 0.167 | 190 | 114 | 0.0136 | 0.00177 | 85.3 | 1.58 | 10.7 | 0.595 | 0.163 | 0 | 0 | 190 | 114 | 0.0136 | 1.58 | 0.595 | 0.163 | 0.167 |
| INS_0010_02 | clean | 1.74 | 0.129 | 865 | 497 | 0.825 | 0.133 | 1.2e+03 | 9.25 | 9.79 | 0.351 | 0 | 434 | 146 | 285 | 164 | 0.0573 | 1.09 | 0.975 | 0 | 0.129 |
| INS_0010_03 | clean | 1.8 | 0.0998 | 836 | 465 | 0.811 | 0.142 | 1.27e+03 | 9.32 | 16.6 | 0.373 | 0 | 415 | 126 | 295 | 164 | 0.0579 | 1.01 | 0.973 | 0 | 0.0998 |
| MA1_0010_00 | clean | 1.76 | 0.118 | 1740 | 989 | 0.402 | 0.0643 | 102 | 0.703 | 13.5 | 0.77 | 0.0362 | 398 | 216 | 1126 | 640 | 0.0685 | 0.703 | 0.999 | 0 | 0.118 |
| MA1_0010_01 | clean | 1.78 | 0.11 | 2268 | 1.28e+03 | 0.778 | 0.16 | 102 | 0.774 | 9.25 | 0.6 | 0.267 | 681 | 332 | 1255 | 707 | 0.0806 | 0.703 | 0.998 | 0 | 0.11 |
| MAV_0010_00 | clean | 1.79 | 0.103 | 1661 | 928 | 0.109 | 0.00473 | 98.1 | 0.703 | 13 | 0.997 | 0 | 92 | 20 | 1549 | 865 | 0.0877 | 0.703 | 0.997 | 0 | 0.103 |
| MAV_0010_01 | clean | 1.77 | 0.112 | 1637 | 924 | 0.136 | 0.00583 | 98.1 | 0.703 | 15 | 0.995 | 0 | 148 | 66 | 1423 | 803 | 0.0794 | 0.703 | 0.994 | 0 | 0.112 |
| MIN_0010_00 | clean | 1.6 | 0.194 | 2084 | 1.3e+03 | 0.299 | 0.0159 | 102 | 0.703 | 11.6 | 0.807 | 0 | 244 | 504 | 1336 | 833 | 0.102 | 0.703 | 0.988 | 0 | 0.194 |
| MIN_0010_01 | clean | 1.56 | 0.216 | 1966 | 1.26e+03 | 0.376 | 0.0192 | 102 | 0.735 | 8.42 | 0.789 | 0 | 290 | 624 | 1052 | 675 | 0.107 | 0.703 | 0.999 | 0 | 0.216 |

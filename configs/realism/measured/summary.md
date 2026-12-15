# Measurement files (Phase A, step A0)

12 recordings, file format 1, code b5ddd4d.

Main keys: the floor (band-off time only), the biggest switching band (not other radios' short packets), the I/Q mirror near the centre (0.6-5 MHz, where our messages sit; null when not measurable, with the reason) and the filter's drop at 20-25 MHz. Every file also holds filter_shape_db / filter_shape_mhz, the wide-band and noise flaw values, all bands, the DC offset, the converter grid and the bursts' loudness above the floor; <name>_band_times.csv holds when each band is on.

Near centre not measurable: AIR_0010_00

Always-on check (each noise spectrum vs the others' median, +-14 MHz): nothing flagged

| recording | floor_power | floor_density | dc_offset_db | band_low_mhz | band_high_mhz | band_on_frac | n_bands | q_gain | iq_phase_deg | image_rejection_db | flaws_near_centre_measurable | flaws_not_measurable_reason | q_gain_wide | iq_phase_deg_wide | image_rejection_db_wide | filter_edge_db | adc_step_per_noise_rms | clipped_share | burst_db_above_floor_p50 | always_on_flagged_mhz |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AIR_0010_00 | 0.004846 | 0.0001282 | -17.66 | -19.8 | -17.93 | 0.394 | 2 |  |  |  | False | mostly noise near the centre (79% of the burst power); expected error 53% of the mirror (limit 50%, or under -45 dB) | 1.014 | 0.565 | 41.29 | 20.52 | 0.02654 | 0.4208 | 32.14 |  |
| AIR_0010_01 | 0.001384 | 3.462e-05 | -21.52 | -19.1 | -17.93 | 0.8267 | 1 | 0.9973 | 0.87 | 42.26 | True |  | 1.009 | 0.5 | 44.22 | 10.65 | 0.2292 | 0 | 37.96 |  |
| DIS_0010_00 | 0.1435 | 0.003909 | -23.95 |  |  | 0 | 0 | 1.004 | 1.032 | 40.74 | True |  | 1.008 | 0.565 | 43.78 | 21.33 | 0.02492 | 0 | 12.81 |  |
| DIS_0010_01 | 0.01568 | 0.0003919 | -15.93 |  |  | 0 | 0 | 1.001 | 1.209 | 39.52 | True |  | 1.002 | 1.127 | 40.09 | 11.15 | 0.2283 | 0 | 24.96 |  |
| INS_0010_02 | 0.002103 | 3.166e-05 | -16.81 | -5.74 | 3.63 | 0.795 | 1 | 0.9994 | 1.103 | 40.33 | True |  | 1.014 | 1.002 | 39.07 | 1.19 | 0.4172 | 0 | 34.92 |  |
| INS_0010_03 | 0.003357 | 4.93e-05 | -14.01 | -5.74 | 3.63 | 0.769 | 1 | 0.9988 | 1.155 | 39.92 | True |  | 1.013 | 1.159 | 38.5 | 1.14 | 0.1635 | 0 | 32.8 |  |
| MA1_0010_00 | 0.003128 | 4.744e-05 | -20.83 | 5.98 | 14.41 | 0.4992 | 1 | 1 | 0.916 | 41.94 | True |  | 1.012 | 0.914 | 39.95 | 1.24 | 0.4887 | 0 | 34.72 |  |
| MA1_0010_01 | 0.003522 | 5.27e-05 | -17.28 | 5.98 | 15.59 | 0.8292 | 1 | 1 | 0.853 | 42.57 | True |  | 1.013 | 0.872 | 39.94 | 1.14 | 0.4037 | 0 | 33.79 |  |
| MAV_0010_00 | 0.0307 | 0.0004566 | -18.46 | -16.29 | -14.88 | 0.7808 | 1 | 0.9966 | 0.581 | 45.44 | True |  | 1.009 | 0.546 | 43.6 | 1.1 | 0.4937 | 0 | 25.05 |  |
| MAV_0010_01 | 0.0361 | 0.0005335 | -19.13 | -16.29 | -14.88 | 0.7396 | 1 | 0.9944 | 0.593 | 44.59 | True |  | 1.008 | 0.606 | 43.54 | 1.09 | 0.4832 | 0 | 23.14 |  |
| MIN_0010_00 | 0.005128 | 7.805e-05 | -20.24 | -2.46 | -1.05 | 0.1395 | 2 | 0.9965 | 0.978 | 41.2 | True |  | 0.9964 | 0.973 | 41.23 | 1.11 | 0.5525 | 0 | 29.29 |  |
| MIN_0010_01 | 0.005074 | 7.739e-05 | -19.58 | -2.46 | -1.05 | 0.2352 | 3 | 0.9966 | 1.014 | 40.9 | True |  | 0.9965 | 1.012 | 40.92 | 1.13 | 0.5659 | 0 | 28.36 |  |

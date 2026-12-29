# Measurement files (Phase A, step A0)

12 recordings, file format 1, code 24bb341.

Main keys: the floor (band-off time only), the biggest switching band (not other radios' short packets), the I/Q mirror near the centre (0.6-5 MHz, where our messages sit; null when not measurable, with the reason) and the filter's drop at 20-25 MHz. Every file also holds filter_shape_db / filter_shape_mhz, the wide-band and noise flaw values, all bands, the DC offset, the converter grid and the bursts' loudness above the floor; <name>_band_times.csv holds when each band is on.

Near centre not measurable: none

Always-on check (each noise spectrum vs the others' median, +-14 MHz): nothing flagged

| recording | floor_power | floor_density | dc_offset_db | band_low_mhz | band_high_mhz | band_on_frac | n_bands | q_gain | iq_phase_deg | image_rejection_db | flaws_near_centre_measurable | flaws_not_measurable_reason | q_gain_wide | iq_phase_deg_wide | image_rejection_db_wide | filter_edge_db | adc_step_per_noise_rms | clipped_share | burst_db_above_floor_p50 | always_on_flagged_mhz |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AIR_0010_02 | 0.0148 | 0.0002131 | -11.97 |  |  | 0 | 0 | 0.9969 | 1.057 | 40.58 | True |  | 1.013 | 0.595 | 41.59 | 1.31 | 0.5098 | 0 | 21.88 |  |
| AIR_0010_03 | 0.005675 | 0.0001412 | -20.17 | -20.27 | -17.93 | 0.7592 | 1 | 0.999 | 0.917 | 41.92 | True |  | 1.008 | 0.637 | 43.34 | 10.65 | 0.2272 | 0 | 31.07 |  |
| INS_0010_04 | 0.002086 | 3.153e-05 | -17.42 | -5.74 | 3.63 | 0.7878 | 1 | 0.9992 | 1.057 | 40.7 | True |  | 1.012 | 1.106 | 38.83 | 1.2 | 0.3408 | 0 | 35.77 |  |
| MA1_0010_02 | 0.003204 | 5.093e-05 | -17.51 | 5.98 | 16.05 | 0.6838 | 1 | 1 | 0.818 | 42.92 | True |  | 1.014 | 0.849 | 39.89 | 1.77 | 0.1815 | 0 | 34.63 |  |
| MA1_0010_03 | 0.04458 | 0.0006723 | -21.94 |  |  | 0 | 0 | 0.9986 | 0.802 | 43.06 | True |  | 1.009 | 0.745 | 41.9 | 1.25 | 0.4902 | 0 | 19.45 |  |
| MA1_0010_04 | 0.004749 | 7.192e-05 | -20.81 |  |  | 0 | 1 | 0.9999 | 0.918 | 41.92 | True |  | 1.012 | 0.921 | 39.91 | 1.23 | 0.4952 | 0 | 32.67 |  |
| MAV_0010_02 | 0.07226 | 0.00106 | -20.83 |  |  | 0 | 0 | 0.993 | 0.602 | 43.97 | True |  | 1.006 | 0.391 | 47 | 1.1 | 0.4901 | 0 | 20.11 |  |
| MAV_0010_03 | 0.4257 | 0.006292 | -20.67 | -16.05 | -14.88 | 0.5493 | 1 | 0.9992 | 0.629 | 45.19 | True |  | 1.009 | 0.309 | 45.75 | 1.1 | 0.482 | 0 | 10.73 |  |
| MAV_0010_04 | 0.03751 | 0.0005425 | -18.13 | -16.05 | -15.12 | 0.346 | 1 | 0.9964 | 0.499 | 46.52 | True |  | 1.009 | 0.367 | 45.07 | 1.04 | 0.4703 | 0 | 17.7 |  |
| MIN_0010_02 | 0.005865 | 8.924e-05 | -19.77 | -2.46 | -1.05 | 0.248 | 2 | 0.9974 | 0.788 | 43.1 | True |  | 0.9973 | 0.785 | 43.12 | 1.11 | 0.5344 | 0 | 28.5 |  |
| MIN_0010_03 | 0.008734 | 0.0001332 | -21.24 | -2.46 | -1.05 | 0.1167 | 2 | 0.9928 | 0.913 | 41.16 | True |  | 0.9927 | 0.905 | 41.21 | 1.12 | 0.564 | 0 | 26.81 |  |
| MIN_0010_04 | 0.008673 | 0.0001323 | -19.05 | -2.46 | -1.05 | 0.2937 | 2 | 0.9944 | 0.808 | 42.38 | True |  | 0.9943 | 0.796 | 42.49 | 1.11 | 0.5611 | 0 | 24.91 |  |

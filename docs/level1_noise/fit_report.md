# Level 1 noise model: fit report

Recordings: 4; sample rate 60,000,000 Hz; spectrum bins 256; in-air lines kept (DC always removed); short transmissions of other radios cut out before fitting (a 0.06 ms window more than 1.0 dB above its stretch median, plus one window each side).

| recording | short transmissions found | quiet time cut out (%) |
|---|---|---|
| MA1_0010_00 | 104 | 6.9 |
| MA1_0010_01 | 97 | 7.1 |
| MAV_0010_00 | 98 | 6.9 |
| MAV_0010_01 | 113 | 7.6 |

Each model is fitted on half of a recording's quiet stretches and checked on the other half. Match = spectrum within 1.0 dB on average, Q/I ratio and I/Q correlation within 0.02, and the wobble spread close: median of the per-stretch wobble within 25% and its 90th percentile within 35% (or within 0.03 and 0.05 in absolute terms, for calm noise). The wobble strength is drawn anew for every generated piece from the values measured on the fit half. These limits are our judgement; with about 15 stretches per half, the spread itself is uncertain. Kurtosis is shown but not scored: the model cannot make lighter-than-Gaussian tails.

| model | recording | match | psd_mean_abs_diff_db | q_over_i_std_diff | iq_corr_diff | piece_cv_median_real | piece_cv_median_generated | piece_cv_p90_real | piece_cv_p90_generated | kurtosis_real | kurtosis_generated |
|---|---|---|---|---|---|---|---|---|---|---|---|
| own | MA1_0010_00 | yes | 0.081 | -0.0049 | 0.0008 | 0.0249 | 0.0259 | 0.0533 | 0.046 | -0.8934 | 0.0045 |
| own | MA1_0010_01 | NO | 0.2332 | -0.0015 | 0.0003 | 0.0957 | 0.1374 | 0.2494 | 0.2767 | -0.1992 | 0.0925 |
| own | MAV_0010_00 | yes | 0.0811 | 0.0001 | 0.0008 | 0.0411 | 0.0366 | 0.0562 | 0.0582 | -0.7127 | 0.0059 |
| own | MAV_0010_01 | yes | 0.0792 | -0.0013 | -0.0003 | 0.041 | 0.0391 | 0.0674 | 0.0728 | -0.8369 | 0.0081 |
| pooled | MA1_0010_00 | NO | 0.7835 | -0.0064 | 0.0083 | 0.0249 | 0.0411 | 0.0533 | 0.1336 | -0.8934 | 0.0378 |
| pooled | MA1_0010_01 | NO | 2.3908 | 0.0063 | -0.0196 | 0.0957 | 0.0385 | 0.2494 | 0.1699 | -0.1992 | 0.0197 |
| pooled | MAV_0010_00 | NO | 0.6313 | -0.0241 | 0.0081 | 0.0411 | 0.0399 | 0.0562 | 0.1168 | -0.7127 | 0.0177 |
| pooled | MAV_0010_01 | NO | 0.5438 | 0.0131 | 0.0052 | 0.041 | 0.0444 | 0.0674 | 0.1334 | -0.8369 | 0.0303 |

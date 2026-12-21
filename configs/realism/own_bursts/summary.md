# The drone's own bursts per recording (Member 1, for the B3 fading check)

Made by `scripts/measure_own_bursts.py` (realism.measure.own_burst_levels). Runs of the drone's activity mask, power over the burst's core (0.1 ms left out at each end) over the receiver noise floor, in dB. Jumps: level differences of consecutive usable bursts (trimmed, not at the edge, above the floor). Reported, not judged.

| recording | condition | floor_power | floor_from | n_bursts | n_used | n_not_trimmed | n_at_edge | n_below_floor | level_db_p10 | level_db_p50 | level_db_p90 | n_jumps | jump_abs_db_p50 | jump_abs_db_p90 | jump_db_std |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AIR_0010_00 | clean | 0.00485 | measurement file | 399 | 393 | 6 | 0 | 0 | 16.4 | 37 | 37.2 | 386 | 5.24 | 20.8 | 12.6 |
| AIR_0010_01 | clean | 0.00138 | measurement file | 416 | 407 | 8 | 1 | 0 | 16.6 | 40.9 | 42.8 | 398 | 3.39 | 27.7 | 14.7 |
| DIS_0010_00 | clean | 0.143 | measurement file | 506 | 453 | 52 | 1 | 0 | 8.75 | 15.4 | 20.2 | 430 | 1.65 | 8.8 | 4.76 |
| DIS_0010_01 | clean | 0.0157 | measurement file | 477 | 467 | 8 | 2 | 0 | 16.1 | 27.2 | 31.8 | 458 | 3.19 | 14.5 | 7.63 |
| INS_0010_02 | clean | 0.0021 | measurement file | 321 | 316 | 5 | 0 | 0 | 17 | 36.7 | 39.4 | 310 | 0.97 | 17.1 | 9.12 |
| INS_0010_03 | clean | 0.00336 | measurement file | 254 | 246 | 8 | 0 | 0 | 22.6 | 35.3 | 38.7 | 238 | 0.718 | 13.3 | 6.43 |
| MA1_0010_00 | clean | 0.00313 | measurement file | 448 | 440 | 8 | 0 | 0 | 16.9 | 37 | 38.5 | 432 | 1.4 | 23.3 | 12 |
| MA1_0010_01 | clean | 0.00352 | measurement file | 443 | 430 | 13 | 0 | 0 | 22.2 | 36.8 | 38.6 | 417 | 1.08 | 19.7 | 9.33 |
| MAV_0010_00 | clean | 0.0307 | measurement file | 418 | 406 | 12 | 0 | 0 | 14.5 | 27.6 | 28.5 | 393 | 0.985 | 14 | 6.81 |
| MAV_0010_01 | clean | 0.0361 | measurement file | 441 | 432 | 9 | 0 | 0 | 13.5 | 26.1 | 28.2 | 423 | 1.63 | 14.3 | 6.94 |
| MIN_0010_00 | clean | 0.00513 | measurement file | 827 | 810 | 17 | 0 | 0 | 29.3 | 32.7 | 34.4 | 792 | 0.208 | 3 | 4.38 |
| MIN_0010_01 | clean | 0.00507 | measurement file | 948 | 943 | 5 | 0 | 0 | 28.1 | 32.5 | 34.8 | 937 | 0.11 | 2.86 | 4.13 |

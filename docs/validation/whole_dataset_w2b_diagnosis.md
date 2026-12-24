# W2b diagnosis: why W2b failed in v2 (exploratory, Member 1)

Done AFTER the frozen v2 run's FAIL (`whole_dataset_shortcuts_v2.md`, W2b 0.555 vs 0.5 +- 0.058). Nothing here is judged and the committed report is unchanged. Made by `scripts/diagnose_w2b.py`: the same build as v2; intervals from a bootstrap over pairs (300 rounds); no shuffled runs. 'After a burst' = the nearest drone activity is behind the window.

| Look | AUC (95% interval) | Windows | What it says |
|---|---|---|---|
| A W2b as v2 (distance-only matching) | 0.555 (0.533 to 0.575) | 3004 | reproduces the run |
| B windows before our messages vs their far windows | 0.584 (0.554 to 0.617) | 1502 | |
| B windows after our messages vs their far windows | 0.512 (0.477 to 0.544) | 1502 | |
| C matched on side AND distance | 0.729 (0.698 to 0.758) | 2960 | near 0.5 = the failure was which side of a burst |
| D as C, grouped by recording A | 0.563 (0.490 to 0.630) | 2960 | |

Share of windows sitting after a burst:

| | Near | Far (matched) |
|---|---|---|
| A (distance only) | 62% (before our messages 71%, after them 54%) | 19% |
| C (side and distance) | 62% | 62% |

## W2b's features one by one (A's windows, plain AUC; strongest first)

| Feature | AUC |
|---|---|
| dc_db | 0.470 |
| kurt_q | 0.476 |
| band08 | 0.483 |
| band06 | 0.515 |
| band09 | 0.488 |
| band04 | 0.511 |
| band12 | 0.511 |
| band03 | 0.493 |
| band13 | 0.494 |
| band05 | 0.506 |

Reading: if C is near 0.5 while A is not, and A's near windows sit after a burst far more often than its far ones, the failure came from comparing burst tails with the quiet before the next burst: the real recording, not our messages. If C still fails, something near our messages differs; B and the single features then say where.

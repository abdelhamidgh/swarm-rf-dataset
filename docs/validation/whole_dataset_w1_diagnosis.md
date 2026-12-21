# W1 diagnosis: why the quiet-matched W1 failed (exploratory, Member 1)

Done AFTER the frozen run's FAIL (`whole_dataset_shortcuts.md`, W1 quiet-matched 0.551 vs 0.55). Nothing here is judged and the committed report is unchanged. Made by `scripts/diagnose_w1.py`: the same build as the check; intervals from a bootstrap over pairs (300 rounds); no shuffled runs.

11200 examples, 5684 with a message.

| Look | AUC (95% interval) | What it says |
|---|---|---|
| A W1, 5 quiet groups (as the frozen run) | 0.551 (0.542 to 0.561) | reproduces the run |
| B W1, 10 quiet groups | 0.538 (0.530 to 0.547) | finer matching on quiet share |
| B W1, 20 quiet groups | 0.535 (0.526 to 0.544) | |
| D gap structure alone (plain) | 0.644 (0.635 to 0.654) | how much placement explains |
| E W1 within 10 groups of equal placement chance | 0.536 (0.526 to 0.547) | what the background tells beyond placement |
| F gap structure + W1's features (plain) | 0.640 (0.629 to 0.653) | compare with D |
| G = F - D (paired bootstrap) | -0.004 (-0.012 to +0.006) | the main number: what the background adds beyond the gap structure |

Share with a message per placement group (lowest chance first): 0.27, 0.34, 0.40, 0.47, 0.53, 0.53, 0.57, 0.63, 0.63, 0.69.

## Each feature alone (W1's features, AUC within the 5 quiet groups; strongest first)

| Feature | AUC |
|---|---|
| kurt_q | 0.540 |
| kurt_i | 0.540 |
| band12 | 0.478 |
| band11 | 0.478 |
| power_over_floor_db | 0.522 |
| band03 | 0.480 |
| band01 | 0.482 |
| block_sd_db | 0.518 |
| band06 | 0.482 |
| band13 | 0.483 |

## Gap structure, each alone (plain AUC)

| Feature | AUC |
|---|---|
| n_gaps | 0.645 |
| gap_ms_longest | 0.372 |
| n_bursts | 0.617 |
| quiet_share | 0.417 |
| gap_ms_total | 0.424 |

Reading: G is the main number. If G's interval holds 0 (or is tiny), the background adds nothing beyond where the gaps are: W1's failure is placement. If G is clearly above 0, something in the background itself differs where messages go; the single features then say which. E is a second view (matching on an estimated placement chance leaves some placement in, so E reads somewhat above 0.5 even with placement only).

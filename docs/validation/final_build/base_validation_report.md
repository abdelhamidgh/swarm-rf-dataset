# Validation Report

Generated: 2026-12-29T17:12:09.551627+00:00

## Composition

- Examples: **3600** from **9** pair(s) built from **11** recording(s)
- interdrone_present=True: **240** (6.7%)
- interdrone_partial (excluded from scoring): **3**

Per split (recordings / pairs / examples):
- `train`: 7 / 7 / 2800
- `val`: 2 / 1 / 400
- `test`: 2 / 1 / 400

## Baseline classifier on the dataset split

| split | n | positives | balanced acc | ROC AUC | accuracy | always-"no" |
|---|---|---|---|---|---|---|
| val | 400 | 26 | 60.2% | 0.641 | 52.2% | 93.5% |
| test | 400 | 28 | 57.5% | 0.570 | 36.2% | 93.0% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **57.0%** (95% t-interval ±2.6%)
- Range: 51.2%-61.8%

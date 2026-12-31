# Validation Report

Generated: 2026-12-31T12:12:03.485865+00:00

## Composition

- Examples: **3600** from **9** pair(s) built from **11** recording(s)
- interdrone_present=True: **239** (6.6%)
- interdrone_partial (excluded from scoring): **1**

Per split (recordings / pairs / examples):
- `train`: 7 / 7 / 2800
- `val`: 2 / 1 / 400
- `test`: 2 / 1 / 400

## Baseline classifier on the dataset split

| split | n | positives | balanced acc | ROC AUC | accuracy | always-"no" |
|---|---|---|---|---|---|---|
| val | 400 | 27 | 61.5% | 0.645 | 60.2% | 93.2% |
| test | 400 | 27 | 55.9% | 0.585 | 46.5% | 93.2% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **55.7%** (95% t-interval ±3.9%)
- Range: 47.9%-61.9%

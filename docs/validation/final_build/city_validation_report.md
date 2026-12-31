# Validation Report

Generated: 2026-12-31T11:49:21.153902+00:00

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
| val | 400 | 27 | 56.5% | 0.587 | 60.5% | 93.2% |
| test | 400 | 27 | 56.4% | 0.572 | 50.7% | 93.2% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **54.0%** (95% t-interval ±4.1%)
- Range: 43.3%-60.9%

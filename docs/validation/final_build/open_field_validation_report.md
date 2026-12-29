# Validation Report

Generated: 2026-12-29T18:45:04.376504+00:00

## Composition

- Examples: **3600** from **9** pair(s) built from **11** recording(s)
- interdrone_present=True: **237** (6.6%)
- interdrone_partial (excluded from scoring): **3**

Per split (recordings / pairs / examples):
- `train`: 7 / 7 / 2800
- `val`: 2 / 1 / 400
- `test`: 2 / 1 / 400

## Baseline classifier on the dataset split

| split | n | positives | balanced acc | ROC AUC | accuracy | always-"no" |
|---|---|---|---|---|---|---|
| val | 400 | 26 | 61.8% | 0.641 | 58.8% | 93.5% |
| test | 400 | 28 | 57.6% | 0.575 | 45.8% | 93.0% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **55.8%** (95% t-interval ±4.8%)
- Range: 46.9%-65.3%

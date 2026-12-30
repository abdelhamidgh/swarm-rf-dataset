# Validation Report

Generated: 2026-12-29T18:23:46.140483+00:00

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
| val | 400 | 26 | 57.3% | 0.589 | 60.2% | 93.5% |
| test | 400 | 28 | 59.1% | 0.567 | 48.5% | 93.0% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **53.4%** (95% t-interval ±4.4%)
- Range: 44.2%-59.4%

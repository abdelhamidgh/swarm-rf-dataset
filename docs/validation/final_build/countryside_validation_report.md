# Validation Report

Generated: 2026-12-29T17:33:52.769995+00:00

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
| val | 400 | 26 | 57.1% | 0.622 | 60.0% | 93.5% |
| test | 400 | 28 | 57.6% | 0.572 | 48.8% | 93.0% |

Verdict (on `test`): Healthy: learnable but not trivial.

## Cross-check: each pair tested once, trained on pairs sharing no recording

- Pairs evaluated: **9**
- Mean balanced accuracy: **54.0%** (95% t-interval ±4.2%)
- Range: 46.1%-61.6%

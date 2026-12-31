# Final dataset build: results (Member 1)

Built with `scripts/build_final.py` (plan: `docs/FINAL_DATASET_PLAN.md`) on 31 Dec 2026, at commit **620b080**
(the W2b fix: `gap_start` "random"), with no uncommitted changes, seed 20261229, 2 pairs per recording, condition
clean. All measurement and converter files were copied from the repository (Member 2's for the 12 new recordings);
none was measured during the build. AIR_0010_00 uses its borrowed mirror (#51). The dataset itself is not in git.

This replaces the build at 08bc702 (#71): there, messages blocked by a recorded burst started right after it, and the
whole-dataset check W2b failed on the extra test pairs (see `docs/CHANGELOG.md`, 31 Dec). That build's summaries are
in git history.

## Results

| Version | Pairs | Examples | With a message | Labels | Audit replay | Check model (leave-pair-out) |
|---|---|---|---|---|---|---|
| base | 9 | 3,600 | 238 | PASS | PASS | 56.5% ± 4.1% |
| base_extra_test | 12 | 4,800 | 322 | PASS | PASS | 59.8% ± 3.8% |
| countryside | 9 | 3,600 | 239 | PASS | PASS | 54.4% ± 3.7% |
| countryside_extra_test | 12 | 4,800 | 319 | PASS | PASS | 56.1% ± 4.2% |
| city | 9 | 3,600 | 239 | PASS | PASS | 54.0% ± 4.1% |
| city_extra_test | 12 | 4,800 | 319 | PASS | PASS | 55.1% ± 4.2% |
| open_field | 9 | 3,600 | 239 | PASS | PASS | 55.7% ± 3.9% |
| open_field_extra_test | 12 | 4,800 | 319 | PASS | PASS | 57.4% ± 3.5% |

Every part: no recording in two splits, no missing labels on examples with a message. The extra test sets are all
in the test split (12 new recordings, paired only with each other). The whole-dataset shortcut checks v3 pass on all
8 parts (`docs/validation/whole_dataset_shortcuts_v3_<version>.md`).

## How it was run

One version per run (`--versions base`, then countryside, city, open_field), each with its extra test set: one run
for all 8 parts twice ran out of memory during an extra test set's audit replay. Each run's summary is kept.

## Notes for the team

- With 2 pairs per recording the core set has **9 pairs: val and test are 1 pair (400 examples) each**. That is
  little to judge a model on; the extra test sets (12 pairs each) help.
- The check model is the simple baseline in `validation_report.md`, not the project's model.

## Files

- `build_summary_<version>.json`: the build's own summaries (commit, recordings and their SHA-256, results per
  version and its extra test set).
- `<version>_validation_report.md`: each part's `validation_report.md`, unchanged.

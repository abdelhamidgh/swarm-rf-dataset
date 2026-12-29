# Final dataset build: results (Member 1)

Built with `scripts/build_final.py` (plan: `docs/FINAL_DATASET_PLAN.md`) on 29 Dec 2026, at commit **08bc702**
(phaseB after #70), with no uncommitted changes, seed 20261229, 2 pairs per recording, condition clean.
All measurement and converter files were copied from the repository (Member 2's for the 12 new recordings); none
was measured during the build. AIR_0010_00 uses its borrowed mirror (#51). The dataset itself is not in git.

## Results

| Version | Pairs | Examples | With a message | Labels | Audit replay | Check model (leave-pair-out) |
|---|---|---|---|---|---|---|
| base | 9 | 3,600 | 240 | PASS | PASS | 57.0% ± 2.6% |
| base_extra_test | 12 | 4,800 | 319 | PASS | PASS | 59.3% ± 3.2% |
| countryside | 9 | 3,600 | 237 | PASS | PASS | 54.0% ± 4.2% |
| countryside_extra_test | 12 | 4,800 | 318 | PASS | PASS | 59.2% ± 3.8% |
| city | 9 | 3,600 | 237 | PASS | PASS | 53.4% ± 4.4% |
| city_extra_test | 12 | 4,800 | 318 | PASS | PASS | 58.1% ± 3.9% |
| open_field | 9 | 3,600 | 237 | PASS | PASS | 55.8% ± 4.8% |
| open_field_extra_test | 12 | 4,800 | 318 | PASS | PASS | 59.0% ± 3.3% |

Every part: no recording in two splits, no missing labels on examples with a message. The extra test sets are
all in the test split (12 new recordings, paired only with each other).

## How it was run

1. One run of all versions. It stopped during the audit replay of `city_extra_test`, after base,
   countryside and city had finished: their summary is `build_summary_part1.json`.
2. `city` and `city_extra_test` deleted and rebuilt with `--versions city,open_field`: `build_summary_part2.json`.
   The rebuilt `city` gave exactly the same numbers as in the first run (53.4% ± 4.4%, 237 with a message).

## Notes for the team

- With 2 pairs per recording the core set has **9 pairs: val and test are 1 pair (400 examples) each**. That is
  little to judge a model on; the extra test sets (12 pairs each) help.
- The check model is the simple baseline in `validation_report.md`, not the project's model.
- Next: the whole-dataset shortcut checks v3 on these versions (Member 1, `member1/whole-dataset-checks`).

## Files

- `build_summary_part1.json`, `build_summary_part2.json`: the build's own summaries (commit, recordings and their
  SHA-256, results per version).
- `<version>_validation_report.md`: each version's `validation_report.md`, unchanged.

# Member 4 validation results

Base revision: `de85235` (Member 3 clean insertion). Validation performed on
the user's `member4/validation` working branch, with Python 3.13.3 and the
project's existing environment. Earlier isolated-copy checks were followed by
fresh tests, a CLI demo and full real-recording validation in this branch.

## Completed

- Full suite: **49 passed** (15 existing tests plus 34 new parameterized cases).
- Fixed the existing Windows UTF-8 report-reading failure without changing
  its assertions.
- CLI demo (`python -m swarmrf.cli demo --outdir out`, the same entry point as
  `swarmrf demo --outdir out`): completed.
- Independent saved-dataset audit: **PASS**, 8 source pairs, 480 examples,
  **26 inserted messages**. Per-pair statistics are in `out/clean_checks.json`.
- No production insertion, protocol, overlay or label-generation logic changed.
- Full real Mavic recordings: **PASS**, 1 pair, **400 examples**, **249 eligible
  gaps**, **95 inserted messages**; remaining 154 gaps logged `not_selected`.
  Saved IQ, insertion logs, message labels, activity labels and statistics passed
  the independent audit. No recording excerpts were substituted for full inputs.
- Input files: `AIR_0001_00.dat` (960000000 bytes) and `MA1_0001_00.dat`
  (960004088 bytes), matching Drive file sizes. Model names follow the supplied
  `run_all.py`. Acquisition assumptions follow project Config: 60 MHz sample
  rate, 2.4375 GHz center frequency, interleaved float32 I/Q. These acquisition
  settings are not independently certified by a recording-side metadata file.
- Run date: 1 November 2026 (Asia/Amman). Real evidence: `out_real/clean_checks.json`.
- Portable evidence: `docs/MEMBER4_EVIDENCE.json` includes both audits, recording
  SHA-256 hashes, dependency versions, configuration and validation source hashes.

## Still required before final acceptance

1. Confirm acquisition settings against the original recording documentation.
   Full real-file build/audit has passed under the project's current settings.
2. Integrate Member 1's overlap implementation and adapt the audit to its actual
   activity tracks. Current pipeline remains TDMA; overlap support is not proven.
3. Member 3 reviews the Member 4 PR; merge only after approval and passing checks.

The statistics tests support overlapping masks, but the full demo only validates
the current non-overlapping implementation. This is a correctness check, not
evidence that the simulated protocol is a real manufacturer protocol or that
the model generalizes to unseen real drones.

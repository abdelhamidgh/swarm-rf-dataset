# B6 review follow-up: frozen validation rules

These rules apply to new follow-up checks only. The original preparation, rules and integrity results were committed together in 48d967f; the original results are not preregistered. The three disputed BLUE hashes were already inspected before these rules. No retrospective claim of preregistration is made.

## Provenance gate
- Enumerate exactly the 48 specified recordings (12 per condition, six models, two runs per model), using the fixed selection in prepare_b6 and the corresponding CLEAN run IDs.
- Record relative source path, recording ID, condition, byte count and SHA256. Require positive size divisible by eight and distinct hashes across all 48. Compare each raw file with its corresponding original archive entry by streaming SHA256 and size. Missing or ambiguous archive entries fail. Archive identity does not prove the publisher's condition labels or resolve differences between members' archives.
- Freeze the resulting manifest before running the integrity negative controls. A reference manifest must be supplied independently of the files under test; do not regenerate it from a suspect input. The three disputed BLUE recordings remain unresolved until the members agree on the source reference.

## Integrity and negative controls
- Retain the original numerical tolerances and all fourteen integrity checks. Additionally require one-dimensional IQ and mask, unique expected recording IDs, correct condition/model/path mapping, and raw size/hash matching the frozen reference. Read failures must produce a nonzero failure status.
- On small known-truth fixtures, require a valid baseline to pass and each separate corruption to fail: truncated conditioned file, non-normalized IQ, swapped condition metadata/catalog, and CLEAN raw bytes substituted under a WIFI filename. The last two must fail against the independent expected identity/reference, not merely a comparison of copied metadata. No real source files may be modified.
- Record per-control outcomes and failure reasons. These are integrity checks, not V2-V5 physical acceptance.

## Content and activity assessment
- Use Member 1's burst measurement implementation at an identified commit, without modifying it. Report per-recording bandwidth, duration, occupancy and frequency behavior against same-model CLEAN recordings. Broad Wi-Fi and narrow hopping Bluetooth are expected signatures, not proof of identity. Do not invent acceptance thresholds after observing results; formal equivalence and CLEAN-vs-BLUE discrimination remain the Member 1 held-out gate under the team plan.
- Report activity fraction for each recording, same-model CLEAN comparison and per-condition summaries. Report lower occupancy and potential gap-placement confounding; no claim that the envelope mask distinguishes drone transmissions from interference. Do not change the mask threshold based on this assessment. If separation is not established, retain the limitation and mark scientific acceptance pending.
- Report missing band/floor/flaw/code measurements, normalization scale and condition balancing requirements. Preserve historical evidence and distinguish rerunning a verifier from fresh conditioning.

Independent reproduction by Member 2 and resolution of the source discrepancy are required before final scientific acceptance.

## Additional reference and deterministic replay rules (2026-12-25)

These rules are frozen before implementing and executing the new
reference-hardening and deterministic replay checks. Earlier provenance,
integrity, activity and selector results have already been observed.
No retrospective preregistration claim is made for those results.

### Reference manifest validation

- Require exactly the 48 expected recording identities, with the correct
  recording ID, model, condition and relative source path.
- Reject missing, unexpected or duplicate recording identities and paths.
- Require valid 64-character hexadecimal SHA256 values, positive byte
  counts divisible by eight, and distinct raw hashes across all 48 records.
- Require archive byte counts and SHA256 values to match the corresponding
  raw reference values, with archive_match explicitly true.
- Use the existing frozen reference manifest. Do not regenerate it from
  the candidate inputs.
- Validate each B6 candidate's identity, expected conditioned path,
  raw size and raw SHA256 before loading conditioned metadata.
- Missing, malformed, inconsistent or unreadable inputs must fail
  with a nonzero exit status.
- Legacy pickled metadata may only be loaded from trusted local artifacts.

### Deterministic conditioning replay

- Expose fresh conditioning replay through an explicit --recondition
  option on the public B6 verification CLI.
- Preserve reference-backed integrity verification as the default mode
  and retain the historical output-only verification mode separately.
- For each of the 36 reference-valid B6 recordings, independently rerun
  the existing, unchanged condition_file implementation using:
  fs_hz=60000000, fc_hz=2437500000,
  activity_win_ms=0.2 and activity_k=5.0.
- Process recordings individually to limit memory consumption.
- Compare regenerated IQ and activity mask against the saved arrays
  using exact shape, dtype and elementwise equality.
- Any replay mismatch must produce FAIL and a nonzero exit status.
- Do not overwrite raw recordings, conditioned artifacts or earlier
  validation evidence.
- Exact replay equality establishes computational reproducibility in
  the tested environment, not physical realism or scientific acceptance.

### Additional negative controls

- Require a valid known-truth baseline to pass.
- Require malformed or inconsistent reference manifests to fail.
- Require a modified IQ array that preserves normalization and metadata
  to fail deterministic replay.
- Require a modified activity mask that preserves its active sample count
  and reported activity fraction to fail deterministic replay.
- Demonstrate that aggregate-preserving corruptions can pass integrity-only
  verification but must fail fresh conditioning replay.
- Exercise the public verification CLI using temporary fixtures.
  Never modify real source or conditioned files.

### Evidence and acceptance boundaries

- Record verification mode, recording identity, status, failed checks,
  code revision and execution environment.
- Preserve earlier evidence and use new output paths for new runs.
- Do not include personal absolute paths in committed evidence.
- Do not change acceptance criteria after observing the new results.
- The earlier 504 integrity checks and selector integration experiments
  remain historical evidence, not preregistered scientific gates.
- Independent reviewer reproduction and unresolved physical acceptance
  requirements remain necessary before final B6 scientific acceptance.

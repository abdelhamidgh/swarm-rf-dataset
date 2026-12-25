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

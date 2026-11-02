# Member 4 validation results

Validation branch: `member4/validation-v2`.
Validated code revision: `fa9f630`.
Documentation updated: 2026-11-03 (Asia/Amman).

## Results

| Check | Result | Evidence |
|---|---|---|
| Test collection | 146 tests collected | pytest --collect-only |
| Previous test runs | 146 passed, as reported by the student; not rerun during this review | 42 validation + 92 overlap/protocol + 12 pipeline |
| Demo build and audit | PASS: 8 pairs, 480 examples, 44 inserted messages | Console output; out/clean_checks.json |
| Full real-recording build and audit | PASS: 1 pair, 400 examples, 225 inserted messages | Console output; out_real/clean_checks.json |

Real inputs: AIR_0001_00.dat (960000000 bytes) and
MA1_0001_00.dat (960004088 bytes).

The real build used 60,000,000 samples/s, background="zero",
slot_ms=2.0 and min_packet_overlap=0.5, as saved in metadata.json.

## Verified audit scope

- Build and audit both call overlap_overlay.
- Eligible gaps are independently recomputed from Stage-1 activity masks.
- Before message insertion, samples outside both activity masks are exactly zero.
- Inserted messages stay within usable gaps and one sender-owned slot.
- Added-message power is measured; samples outside inserted messages are unchanged.
- Message labels are independently recomputed using the 50% rule.
- Saved IQ samples are compared exactly against the replayed output.

## Limits

Only two real recordings were used; this is pipeline validation, not evidence
of model generalization to unseen drones. The acquisition sample rate and
input format remain assumptions pending original recording documentation.
Activity references are Stage-1 masks, not manually annotated ground truth.
Synthetic messages are not verified manufacturer-protocol transmissions.
The outside_slot checks do not prove that no alternative placement could fit.
Portable evidence must be refreshed before final delivery.

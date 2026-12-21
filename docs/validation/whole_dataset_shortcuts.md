# Gate report: Whole-dataset shortcut checks (Member 1)

Owner: Member 1 (Mohammad Maali) · Rules written: 2026-12-21 · Commit: f9efc0d

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| W1 label leak (invisible messages), quiet-matched | per example, features of the stream before our messages (power level and its spread over 10 us blocks, also relative to A's measured floor; busy share; kurtosis; 16-band spectrum shape; DC; mirror ratio); classifier -> interdrone_present; AUC over example pairs in the same quiet-time group (5 quantile groups of the example's quiet share) | PASS when the whole 95% interval lies inside 0.5 +- delta (delta = max(0.05, 2 x the 97.5th percentile of /AUC - 0.5/ over 100 label-shuffled runs)); the plain AUC is reported (team decision) |
| W2a untouched samples (exact) | per pair: samples outside B's activity region and outside our messages where the final stream differs from recording A (bit for bit) | 0 in every pair |
| W2b background around messages | 0.1 ms windows just before and after each message (quiet, no other message) vs windows in gaps without a message, matched on the distance to the nearest drone activity (within x1.25); the W1 features of the final stream; classifier -> near / far | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| W3 12-bit grid (rounding on) | per example, share of samples off A's 12-bit codes and share on A's empty codes, final stream; classifier -> interdrone_present | PASS when the whole 95% interval lies inside 0.5 +- delta (own shuffled runs) |
| V1 planted leak caught | W1 with a 0.5 dB level lift on the examples holding a message | caught: the 95% interval's low end above 0.5 + W1's delta (else W1 cannot see a leak this size: FAIL) |
| V4a visible messages found | W1's features of the final stream (with the messages), plain AUC | found: the 95% interval's low end above 0.5 + W1's delta |
| V4b rounding off found | W3's features of the stream with the messages BEFORE the 12-bit rounding | found: the 95% interval's low end above 0.5 + W3's delta |

Rules fingerprint: sha256:142206d54a18d88c3365a10c7e26301e558ec89418f288c0ff2c3447ab8320e7

(Sections 2-5 are written by write_gate_report after the run.)

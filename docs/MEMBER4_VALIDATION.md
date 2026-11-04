# Member 4: clean pipeline validation

Code revision reviewed: `fa9f630`. Work belongs on `member4/validation-v2`; Member 3 reviews
the PR before merge. Existing assertions have not been removed or weakened.
The existing demo test now reads its UTF-8 report explicitly on Windows.

## Automated coverage

| Requirement | Evidence |
|---|---|
| Messages remain within silent gaps | Packet and margin boundaries; actual post-overlay activity masks; full replay audit |
| Nothing outside messages changes | Exact array equality, including no-insertion cases; input immutability |
| Fixed power | Measured mean squared magnitude of `after - before`; three powers and three seeds |
| Labels match insertion log | Independent interval arithmetic, counts, types, sender/receiver, saved-log comparison |
| 50% and partial | 49%, exactly 50%, 51%, edge touching, full plus partial packet |
| Empty gaps have reasons | Deterministic tests for each of not_selected, gap_too_short, did_not_fit |
| Burst/gap/channel statistics | Hand-calculated overlapping masks, exact run lengths, union occupancy and intersection overlap |
| Audit catches errors | Deliberately corrupted power, samples, positions, activity, skip reasons and labels must fail |

Additional cases cover exact packet fit, one sample too short/long, all-idle
and all-busy channels, a sample-by-sample statistics oracle, and refusal to run
with Python assertions disabled. The dataset auditor removes any previous PASS
report before rerunning, so failed audits do not leave stale success evidence.

## Definitions and limits

- All intervals are half-open `[start, end)` and lengths are in samples; divide
  by the sample rate for seconds.
- In background=zero mode, samples outside both drone activity masks are exactly zero before message insertion. Samples inside active bursts may retain recorded noise.
- Measure power on the added message, not on the total background-plus-message.
- A packet counts if at least 50% of its length lies inside an example. A packet
  split exactly in half counts in both examples. Dataset-wide counts therefore
  need not equal the number of unique inserted packets.
- `interdrone_partial` means at least one fragment but **no counted packet**.
  A window containing a full packet plus a small fragment is present, not partial.
- Channel usage is the union of both activity masks; overlap is their
  intersection. Adding per-drone occupancy double-counts collisions.
- Eligible gaps are joint silent runs meeting the configured minimum length. Message sender-slot rules are checked separately.
- These checks validate consistency with Stage-1 activity masks, not the
  scientific accuracy of the detector or realism of the message protocol.
- Recordings use overlap_overlay without forced turns; simultaneous activity is allowed. Synthetic messages use alternating sender slots. Both build and audit call overlap_overlay.
- The dataset audit replays synthesis for saved-IQ consistency; the invariant
  checks and expected label arithmetic are separate from generation code.

## Run on Windows from repository root

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\swarmrf.exe demo --outdir out
.\.venv\Scripts\python.exe scripts/check_clean_dataset.py --catalog demo_corpus/corpus_catalog.csv --outdir out
```

The audit writes `out/clean_checks.json` only after all checks pass. Output
folders and recordings are local evidence and should not be committed.
The CLI demo uses the source-recording sample rate when combining signals;
its corpus consists of synthetic stand-ins, not real Mavic recordings.

## Real Mavic Air / Mavic Pro validation

Full-file build and audit passed at code revision fa9f630 under the saved configuration; see MEMBER4_RESULTS.md and MEMBER4_EVIDENCE.json. To reproduce with the two files in Downloads:

```powershell
.\.venv\Scripts\python.exe scripts/run_mavic_validation.py --input-dir "$env:USERPROFILE\Downloads"
```

This sequential runner conditions both full recordings, builds the dataset,
and audits it. Results are in `out_real/clean_checks.json`; allow several GB
of working memory and disk. See MEMBER4_RESULTS.md for the measured results.
The notes below cover changing to separately verified acquisition settings.

Supply the two actual recording paths, sample rate and center frequency.
For raw data confirm the reader's expected interleaved float32 I,Q format.
Do not assume arbitrary .dat files use that format. Condition them using the
verified acquisition configuration and create a catalog with the fields in
`swarmrf.io.CATALOG_FIELDS` and valid conditioned NPZ paths. Then:

```powershell
.\.venv\Scripts\swarmrf.exe --config configs/real.yaml build --catalog real_catalog.csv --outdir out_real
.\.venv\Scripts\python.exe scripts/check_clean_dataset.py --catalog real_catalog.csv --outdir out_real
```

`configs/real.yaml` and `real_catalog.csv` are placeholders to create from
verified recording metadata, not supplied files. An audit with zero inserted
messages fails explicitly; investigate insufficient gaps before claiming power
or placement validation. Two recordings suffice for pipeline checks but not
held-out model evaluation. Real-recording build and audit have passed with overlap_overlay; this does not establish model generalization.

# Gate report: <step id and name>

Owner: <name> · Date: <date> · Commit: <hash> · Config: <file> · Seed: <seed>

## 1. Pass rules (written BEFORE running)
| Check | Metric | Pass rule |
|---|---|---|
| V1 known truth | | |
| V2 held-out real | | |
| V3 real-vs-real margin | | (how the margin is computed) |
| V4 negative control | | must FAIL |
| V5 ablation | | must be worse without the step |

## 2. Data
Recordings used (and which were held out):

## 3. Results
| Check | Recording | Value (95% interval) | Margin / tolerance | Result |
|---|---|---|---|---|
| V1 | | | | PASS / FAIL |

Effect sizes:

## 4. Verdict
PASS / FAIL. If FAIL: what is changed before the next run.

## 5. Measured vs assumed
- Measured from the data:
- Assumed (with source or range):

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): <name>
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`


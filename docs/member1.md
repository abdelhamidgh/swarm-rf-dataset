# Member 1: Drone overlap and gap finding

Status: ready for review (reviewer: Member 2).
Scope: week plan, "Drones overlapping + finding gaps".

## What this part does, in one paragraph

We take two real single-drone recordings from DroneDetect and put them on one
shared channel. The old pipeline forced the drones to take strict turns (TDMA).
The new overlap mode lets them transmit at the same time, like real drones.
The recordings stay as recorded and may overlap; TDMA (taking turns) applies
only to the inter-drone messages, not to the recordings (supervisor decision).
Then it finds every **gap**: a stretch of time where **neither drone is
transmitting**. Gaps are the only places where inter-drone messages may be
inserted later (Member 3). The result is a gap file plus checks that prove the
gaps are correct.

## Definitions (agreed words for the whole team)

| Term | Meaning |
|---|---|
| Sample | One measurement. The recordings run at 60,000,000 samples per second, so 1 ms = 60,000 samples. |
| Mask | For each sample, "is this drone transmitting?" (True or False). Made in Stage 1 by the power rule: 0.2 ms window, threshold = 5 x median power. |
| Overlap | A moment when both drones are on at the same time. |
| Gap | A run of samples where both masks are False, at least 0.5 ms long (`min_gap_ms` in `config.py`). |
| Level 0 (clean) | No noise added. In overlap mode each drone keeps only its own transmit bursts, so everything outside a burst is exactly zero. |

## What changed in the repo

| File | Change |
|---|---|
| `src/swarmrf/overlay.py` | **Added** `find_joint_gaps` and `overlap_overlay`. The old `tdma_overlay` is unchanged. |
| `scripts/gap_file.py` | **New.** Finds the gaps for one pair, writes `gaps.csv`, runs the checks, saves a picture. `--mode overlap` (new method) or `--mode tdma` (old method, for comparison). |
| `src/run_gaps.py` | **New.** One command for everything: conditions the `.dat` files, then runs the gap finder on every pair and writes a summary table. |
| `tests/test_overlap.py` | **New.** 8 tests. |
| `.gitignore` | Added `.venv/`, `*.egg-info/`, `gaps_out/`. |

No other member's files were touched.

## How to run it

Setup, once (Python 3.12; 3.15 is too new for the packages):

```
py -3.12 -m venv .venv
source .venv/Scripts/activate          # PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest                       # expect: 21 passed
```

Put the `.dat` recordings in `src/data-sample/`. Never commit them.
`run_gaps.py` looks for these names:
`AIR_0001_00.dat`, `MA1_0001_00.dat`, `PHA_0001_00.dat`, `INS_0001_00.dat`, `MAV_0001_00.dat`.
Missing files are skipped.

Run the whole thing (about 2 GB of memory per pair; let it finish, do not
press Ctrl+C while it writes):

```
python src/run_gaps.py                 # overlap mode, all pairs
python src/run_gaps.py --mode tdma     # old strict-turn method, for comparison
python src/run_gaps.py --force         # redo the conditioning
```

Run one pair only, from the `src` folder:

```
python ../scripts/gap_file.py corpus/DJI_Mavic_Air_conditioned.npz corpus/DJI_Inspire_2_conditioned.npz --mode overlap --out-dir gaps_overlap
```

Output goes to the `gaps_out` folder inside `src`: one folder per pair with
`gaps.csv` and `gaps_check.png`, plus `summary.csv` for all pairs. No folder
paths are printed or written into any output file.

## The gap file (what Member 3 uses)

`gaps.csv`, one row per gap:

| Column | Meaning |
|---|---|
| `gap_id` | Gap number, 0, 1, 2, ... in time order |
| `drone_1`, `drone_2` | Names of the two drones in the pair |
| `start_sample` | First sample of the gap |
| `end_sample` | First sample **after** the gap (end is exclusive) |
| `length_samples` | `end_sample - start_sample` |
| `length_ms` | Length in milliseconds |

Guarantees (each one is checked): gaps are sorted, never overlap each other,
lie inside the recording, are at least 0.5 ms long, and contain no activity of
either drone. All quiet stretches of 0.5 ms or more are present.

A message lasts about 0.20 to 0.23 ms and the insertion step keeps a 0.1 ms
margin at each end of a gap, so a gap needs at least 0.43 ms. Every gap meets
that, so every gap can hold a message.

**The column names and meanings must not change** after the team agrees on
them. If they must change, tell everyone before merging.

## The six checks (what Member 4 can reuse)

1. There is at least one gap.
2. Gaps are sorted and never overlap each other.
3. Every gap lies inside the recording.
4. Every gap is at least 0.5 ms.
5. No gap contains activity of either drone.
6. No quiet stretch of 0.5 ms or more was missed.

In `--mode tdma` checks 5 and 6 are replaced by "starts and ends on a slot
edge" and "no gap sits on a burst of the slot's owner".

## Results so far

Pair: Mavic Air + Inspire 2, 2.000 s.

| | Old strict turns | Overlap mode |
|---|---|---|
| Gaps | 241 | 511 |
| Gap time | 59.3% of the recording | 76.9% of the recording |
| Gap length (min / median / max) | 2 / 4 / 34 ms | 0.5 / 2.1 / 26 ms |
| Both drones on at once | not allowed | 0.8% |
| Checks | 6 of 6 pass | 6 of 6 pass |

Sanity check: the drones are on 11.2% and 11.0% of the time. After removing the
0.8% overlap, about 21% is busy and about 78% is quiet. The gaps cover 76.9%;
the small difference is quiet stretches shorter than 0.5 ms.

Why the old method showed fewer gaps: strict turns discard half of each drone's
real activity, and a "gap" could sit on a real burst of the other drone.

### All 10 pairs (5 recordings, overlap mode)

Command: `python src/run_gaps.py`. All six checks pass for every pair.

| Pair | Gaps | Gap time | Both drones on at once |
|---|---|---|---|
| Mavic Air + Mavic Pro | 594 | 79.2% | 0.80% |
| Mavic Air + Phantom 4 | 559 | 72.6% | 1.54% |
| Mavic Air + Inspire 2 | 511 | 76.9% | 0.81% |
| Mavic Air + Mavic Pro 2 | 643 | 76.7% | 1.31% |
| Mavic Pro + Phantom 4 | 552 | 75.4% | 1.44% |
| Mavic Pro + Inspire 2 | 505 | 80.0% | 0.94% |
| Mavic Pro + Mavic Pro 2 | 648 | 79.6% | 1.24% |
| Phantom 4 + Inspire 2 | 469 | 73.9% | 2.15% |
| Phantom 4 + Mavic Pro 2 | 623 | 72.9% | 1.90% |
| Inspire 2 + Mavic Pro 2 | 564 | 77.4% | 1.42% |

Across the 10 pairs:

| | Min | Mean | Max |
|---|---|---|---|
| Gaps per pair | 469 | 567 | 648 |
| Gap time | 72.6% | 76.5% | 80.0% |
| Overlap | 0.80% | 1.36% | 2.15% |

What this shows:
- Every pair gives hundreds of gaps, so there is plenty of room for messages.
- Overlap is small in every pair (0.8% to 2.2%). That is expected for two
  independent drones that are each busy only a small part of the time (Mavic
  Air and Inspire 2 are each on about 11%; the duty cycle of the other drones was
  not measured here). Real overlap is rare in these recordings.
- The largest overlap is Phantom 4 + Inspire 2 and the smallest is
  Mavic Air + Mavic Pro. The differences between pairs are small.

## Known limits

- Overlap is rare in every pair (0.8% to 2.2%). That matches independent drones
  that are each busy only a small part of the time. It is a property of these
  recordings.
- The masks come from a simple power threshold. If a gap looks wrong in the
  picture, the fix belongs in Stage 1 (`conditioning.py`), which needs a team
  decision first.
- Level 0 uses the masks for timing only. In Level 6 the real background noise
  returns, and then the two recordings' noise adds up.
- The recordings are 2 seconds long. Only 2 recordings are enough for the clean
  pipeline, but not for the final model tests.

## What I need from the team

| Who | What |
|---|---|
| Member 2 | Review this pull request. Confirm the gap definition and the link rules do not conflict. |
| Member 3 | Confirm the `gaps.csv` columns are what the insertion step needs. Tell me early if you need another column. |
| Member 4 | Reuse the six checks in the validation work. Say if you want any as separate functions. |
| Everyone | Agree where the frozen gap file for the Level 0 pair is stored, and its name (for example `data/gaps_<pairA>_<pairB>_overlap.csv`). The file is small, so it can go in the repo. |

## Notes

- Never commit `.dat`, `.npz`, `.npy`, `corpus/` or `gaps_out/`. They are in `.gitignore`.
- Parts of the code and these notes were written with the help of an AI
  assistant (Claude). All code was run and tested by Member 1. Remove this line
  if the supervisor or the university rules say otherwise.

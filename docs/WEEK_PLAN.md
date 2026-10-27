# One-Week Plan: Clean Pipeline

**Due: Monday, 3 November 2026**

## Objective
Have a pipeline that is **correct, clean and checked**, with no added noise,
ready to show the professor.

## What it means
We keep the same method (drones → gaps → messages → labels), but we take the
noise out. First we make the clean version and prove it is right. Noise gets
added later, as a separate last step, on top of something we already trust.

## What we have now
- A working pipeline in the repo, with tests.
- Two real drone recordings (Mavic Air, Mavic Pro).
- The drones take strict turns, and noise is mixed into the message step.

## What we want by Monday
- Drones can **overlap** in time, like real drones.
- Messages inserted at **one fixed level**, with **no noise**.
- A protocol we have **checked** is realistic.
- Labels we can **prove** are correct.

## Who does what
| | Owns | Reviewed by |
|---|---|---|
| Member 1 | Drones overlapping + finding gaps | Member 2 |
| Member 2 | Checking the protocol messages | Member 1 |
| Member 3 | Clean message insertion + labels | Member 4 |
| Member 4 | Validation checks + docs | Member 3 |

## Steps
1. **Day 1:** short meeting. Agree what "overlap" and "clean" mean, in writing.
2. **Days 2–5:** everyone builds their part, in small pieces.
3. **Day 6:** join everything and run it on the real recordings.
4. **Day 7:** check it together, fix what's left, freeze it.

## Rules so we can trust each other's work
- **Nobody changes `main` directly.** Work on your own branch, then open a pull request.
- **Every pull request needs one approval** from someone else before it goes in.
- **Tests must pass.** If a change breaks a test, it doesn't go in.
- **Don't delete or weaken a test** without the whole group agreeing.
- **Small pull requests.** Easy to read means easy to check.
- **Every change has a clear message** saying what and why.
- Anyone can see the full history of who changed what, so nothing can be hidden.

## Things to watch
- **GitHub settings:** the "require approval" rule may need GitHub Pro on a
  private repo. Students get it free with the GitHub Student Developer Pack.
  Until then, we follow the rules ourselves.
- **Don't change two parts at once.** If you need to touch someone else's part,
  ask them first.
- **Only 2 recordings.** Enough to build and check the clean pipeline, but not
  enough for the final model tests. We still need more recordings later.
- **Keep it clean.** If anyone adds noise or random changes "just to test", it
  must not stay in the clean version.

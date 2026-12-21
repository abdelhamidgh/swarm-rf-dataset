# Gate report: A4 receiver flaws

Owner: Mohammad Ghabboun (Member 2) · Pass rules written: 2026-12-14, before the final code and before any official
run; changed on 2026-12-15 after Member 1's review, still before any official run · Limits checked by Mohammad Maali
(Member 1): **reviewed on 14 Dec; all his requested changes added on 15 Dec; he has not confirmed the final wording**
(see 1b) · Result: **V1 PASS** (official run, 15 Dec, commit `eea4006`)

**The step.** The real drone signals went through a real receiver, which leaves small marks on them. Our messages are
added afterwards, so they lack these marks. `apply_receiver_flaws` adds two of them to our messages only:
- **I/Q imbalance (the mirror).** I stays, Q becomes `q_gain * (Q cos(phi) + I sin(phi))`, `phi = iq_phase_deg` (Member 1's
  convention). Every signal gets a faint mirror image at the opposite frequency.
- **Filter shape.** Each frequency is turned down as in `filter_shape_db` (64 points), with the centre (0 Hz) set to 0 dB.

**Left out on purpose.** DC offset: it is already in the real background, so adding it would count it twice. Phase noise:
assumed to be tiny, not measured; a stated limit.

**Which values.** Those of recording A, whose background the messages sit on. The mirror is measured at 0.6-5 MHz, around
our messages (they reach about ±2 MHz), because it changes with frequency.

## 1. Pass rules (written BEFORE running)
| Check | Metric | Pass rule |
|---|---|---|
| V1a mirror | set vs measured mirror, per case | all three below, every case |
| | – mirror ratio `rho` (one complex number) | `abs(rho_measured − rho_set) <= max(0.1 × abs(rho_set), 0.0005)` |
| | – `q_gain` and `iq_phase_deg` | within 0.001 and 0.05° |
| V1b filter | drop of single tones vs the recipe | within 0.1 dB, every tone |
| V1c loudness | message power before vs after | changes by less than 0.2 dB, every case (outer limit) |
| V1c2 loudness explained | measured change vs the change predicted from the filter shape, the message's spectrum and the mirror | within 0.05 dB, every case |
| V1d safety | step off, missing or wrong values, reference formula | rules below |
| V1e real pipeline | flaws on every inserted message vs recording A's values | V1a limits, every message |
| V1 broken versions | the V1 checks on six deliberately broken versions | each must FAIL |
| V2-V5 real recordings | mirror of our messages vs real bursts of the other recording | section 1c (run by Member 1) |

**The mirror ratio** `rho` is Member 1's (`measure.imbalance_from_rho`): `rho = (1 − b) / (1 + b)` with
`b = q_gain × exp(−j × iq_phase_deg)`. Its size is how strong the mirror is next to the signal; `image_rejection_db =
−20 log10(abs(rho))`. The measured one is the ratio of the two least-squares weights below (`k2 / conj(k1)`).

**V1a.** All 5 message types, each with a random frequency shift (±48.75 kHz) and start phase, as step A3 gives them.
Values: 1,000 random pairs, `q_gain` from U(0.98, 1.02) and phase from U(−2°, +2°), each with the filter off, with a flat
filter and with a steep one (20 dB down at 20-25 MHz, centre 1.7 dB below the 1-14 MHz average). Estimator: least
squares of the output on the clean message and on its complex conjugate, both passed through a separate copy of the
filter written in the script. Their ratio gives the mirror, and from it the two numbers. Seed 2027.

**V1b.** Tones at 0, ±2, ±5, ±10, ±20 and ±25 MHz, no mirror, with the flat, the steep and a lopsided filter; measured on the middle half of 12,000 samples.

**V1c.** The V1a messages, with values in the range seen in the real recordings (`q_gain` 0.99-1.01, phase 0-1.5°).

**V1c2.** The same cases as V1c. The predicted power ratio is
`sum_f |H(f)|^2 × (|K1|^2 |X(f)|^2 + |K2|^2 |X(−f)|^2) / sum_f |X(f)|^2`, with `X` the spectrum of the clean message,
`H` the filter shape with the centre at 0 dB (1 with the filter off), `K1 = (1 + q_gain e^(j phi)) / 2` and
`K2 = (1 − q_gain e^(−j phi)) / 2`. The first part is the filter, the second the mirror's own power. The term that
mixes `X(f)` with `X(−f)` is left out: it is near zero for our messages, and the 0.05 dB allows for it. The 0.05 dB is
Member 1's suggestion; it was not tried on any data before it was written. The report also shows the filter's share
and the mirror's share of the change.

**V1d.** PASS if:
1. flaws `None` returns the very same object;
2. a missing, empty (`null`), NaN or impossible `q_gain` or `iq_phase_deg` stops with a clear error;
3. a missing or broken filter shape stops with a clear error, except for the dummy file (marked `"dummy": true`);
4. length is unchanged and the output is complex64;
5. a measurement file on disk whose `q_gain` or `iq_phase_deg` is `null` (as `AIR_0010_00` in PR 36), loaded the way
   the pipeline loads it (`params.load_measurements`, then `MessageChain.apply` with the step on), stops with an error.
   It is never skipped or filled in;
6. with the filter off, the output equals Member 1's reference formula `testsignals.apply_iq_imbalance` sample by
   sample (largest difference at most 1e-6 of the message's peak), on all 5 message types and the V1a values. It catches
   a sign error in the phase that a check written with the same convention could miss. Until PR 36 is in `phaseA`, the
   script holds a copy of that 6-line function, marked as such.

**V1e.** The real pipeline (`assembly.run_batch`) on the team's 12 recordings, `freq_shift_ppm: 20`, `background_mode:
both_real`, `traffic_mode: simulated`, built twice with the same seed (12): step on and step off. Every recording gets its
own made-up values, at least 0.005 or 0.25° apart, so a mix-up is visible. The message inside the final signal is
(stream with the step on) − (stream with the step off) + (the message sent with the step off).

**Broken versions**, made inside the validation script only, never in `src`. Each must FAIL the check named here:
(a) no mirror: V1a; (b) phase with the wrong sign: V1a and V1d rule 6; (c) recording B's values instead of A's: V1e;
(d) filter flipped left to right, tested with a lopsided filter: V1b; (e) centre not set to 0 dB: V1b, V1c and V1c2;
(f) filter not applied at all: V1b. With the lopsided shape a missing filter is already about 0.7 dB off at ±2 MHz,
where our messages sit, so V1b can catch it on their own frequencies, not only at the band edge.

*Why both numbers are checked:* (b) gives a mirror of exactly the same strength, so `image_rejection_db` alone would
miss it.

## 1b. How we keep it fair
- **Where the limits come from.** The smallest near-centre mirror measured in the real recordings (Mavic 2) is about
  0.005 of the signal's size. An error of about 10% of it is 0.0005, which is 0.001 in `q_gain` or 0.06° in phase (rounded
  down to 0.05°).
- **Why 10% is enough** (Member 1, 14 Dec). Our own near-centre measurement of the mirror already has an expected
  error of 5-23% of the mirror (bootstrap), and 17-26% in the held-out test. Errors add quadratically, so an extra 10%
  from applying the flaw turns 17% into about 20% (`sqrt(0.17^2 + 0.10^2) = 0.197`): the step adds little next to the
  measurement itself.
- **Why the mirror limit follows each recording** (added 15 Dec, Member 1's review). A limit tied to the smallest mirror
  among our 12 recordings would judge a new recording with a smaller mirror too loosely. So the mirror ratio must come
  back within 10% of that case's own mirror, or 0.0005 if that is larger. It is one complex number, the same error as
  in the held-out test: separate `q_gain` and phase limits can each pass while the combined error does not.
- **The old `q_gain` and phase limits stay as well.** Dropping them after a draft had been seen would loosen the rules,
  so they are kept on top of the new one. Nothing was made looser.
- **Changes made on 15 Dec, before any official run, all asked for by Member 1:** the per-case mirror limit; V1c2
  (loudness explained, 0.05 dB); V1d rules 5 and 6; broken version (f), and V1d rule 6 and V1c2 added to the checks that
  versions (b) and (e) must fail. None of them was tried on data before it was written. But loudness changes had
  already been seen on 14 Dec (an in-memory check, seed 555, 400 messages), before the 0.05 dB tolerance was set:
  steep filter alone +0.041 to +0.050 dB; `q_gain` 1.01 with the flat filter +0.034 to +0.056 dB; `q_gain` 1.01 with the
  steep filter +0.076 to +0.102 dB; `q_gain` 0.99 with the steep filter −0.005 to +0.010 dB. These are the changes
  themselves, not errors of the prediction, and seed 555 is not used in the official run.
- **Member 1 did not confirm the final wording before the official run.** He wrote on 14 Dec that he would agree to the
  limits with these changes. Member 2 decided to run without waiting for a second check, to keep to the timeline. Member
  1 can still check the rules against this report, and the commit history shows they came before the run.
- **A draft was tested before these limits were written.** On 300 messages it was within 0.0006 and 0.03°. The limits come
  from the calculation above, but the draft's results were known when they were written.
- The draft's results do not count. The official run uses the final code, new random messages and new mirror values.
- The V1a estimator was improved after the draft (the filter is now taken into account). This was decided before any
  official run.
- The fast unit tests (`tests/test_receiver_flaws.py`) use these same limits and were run, and passed, while the code was
  written, before Member 1's check. They are not the official run.
- The script has a `--practice` mode for trying it out: other random numbers, fewer cases, no evidence file. Practice
  results never count.
- **The loudness limit was changed from 0.1 to 0.2 dB on 14 Dec, after a practice run and before any official run.** The
  first limit was not derived from anything. With the made-up steep filter and `q_gain` near 1.01, a correct function
  already changes the loudness by 0.08-0.10 dB, so it could have failed for no real reason. The new limit is less than half of
  what the loudness step (A2) allows (±0.5 dB). No other limit was changed.
- From the official run on, the limits do not change. If the function fails, the function is fixed.
- V1 uses only made-up mirror values and filter shapes, so Member 1's fix of `filter_shape_db` in PR 36 (15 Dec, a false
  bump of up to 2 dB at the centre) does not touch V1. It matters for V2-V5.

## 1c. Comparison with real recordings (V2-V5, run by Member 1)
Agreed on 15 Dec: Member 1 runs V2-V5 for A4 after this PR is merged into `phaseA`, with his final measurement files
(PR 36), in his own report `docs/validation/A4_receiver_flaws_heldout.md`. Agreed so far:
- Our messages get the flaws of one recording and are compared with the real bursts of the **other** recording of the same
  drone, then the two are swapped. Distance = size of the difference between the two mirror ratios (complex numbers).
- V2/V3: they must be as close as the two real recordings are to each other.
- V4/V5: messages without flaws must be clearly further away, judged on at least 300 messages per recording together.
- Exploratory numbers for this comparison have already been seen (14 Dec); the final report must say so.

## 2. Data
- V1a-V1d: synthetic only (our own messages and tones). V1e: the 12 recordings listed in `A3_freq_shift.md`, only as
  background.

## 3. Results
Official run on 15 Dec 2026 (18:12-18:22 Amman time), commit `eea4006`, seed 2027, build seed 12, every pair
(`max_pairs` 0), 588 s. All numbers: `docs/validation/A4_receiver_flaws_evidence.json`.

| Check | Cases | Worst result | Limit | Result |
|---|---|---|---|---|
| V1a mirror | 15,000 | `q_gain` 1.7e-8, phase 8.1e-7°, `rho` error 1.4e-5 of its limit | 0.001, 0.05°, max(10%, 0.0005) | PASS |
| V1b filter | 33 tones | 4.9e-7 dB | 0.1 dB | PASS |
| V1c loudness | 15,000 | −0.050 to +0.094 dB | below 0.2 dB | PASS |
| V1c2 loudness explained | 15,000 | 0.010 dB (median 0.001 dB) | 0.05 dB | PASS |
| V1d safety | rules 1-6 | all hold; rule 6 largest difference 0 (identical) | rules | PASS |
| V1e real pipeline | 758 messages, 28 pairs | `rho` error 1.1e-5 of its limit | V1a limits | PASS |
| Broken versions | 6 | all six fail where they must | must FAIL | PASS |

**Loudness, explained (V1c2).** The filter's share of the change was 0 to +0.051 dB and the mirror's −0.043 to
+0.043 dB, so the largest changes (about +0.09 dB) are filter and mirror together, as Member 1 expected. The prediction
leaves out the term that mixes `X(f)` with `X(−f)`; the worst gap to it was 0.010 dB.

**Broken versions.** (a) no mirror: V1a passed 1% of cases (the ones with an almost zero mirror), worst error 10× its
limit. (b) wrong sign: V1a 1% of cases, worst 20× its limit; V1d rule 6 off by 0.067 of the peak. (c) recording B's
values: V1e 0% of 758 messages, worst 28× its limit. (d) flipped filter: V1b off by 12.5 dB. (e) centre not at 0 dB:
V1b 1.64 dB, V1c down to −1.65 dB, V1c2 1.65 dB. (f) no filter: V1b off by 20.3 dB.

**V1e covers 9 of the 12 recordings as recording A.** The pairing rules (same split) never put `INS_0010_03`,
`MAV_0010_00` or `MAV_0010_01` first, so their values were checked only through version (c), as recording B. Per recording
A: 26 to 189 messages, 3 to 21 senders.

**What the errors show.** The errors are at the level of rounding (about 1e-8), far inside every limit. V1 shows that the
code does exactly what it is told, with the measuring done by separate code. It does not show that the result looks
real (that is V2-V5).

**Changed after the official run: V1d rule 5 made stricter (15 Dec, Member 2's decision).** In the official run, rule 5
counted any `ValueError` as a stop. So a file that fails for another reason (for example a required field that PR 36 may
add later) would also have passed, without testing the null value. Now the error must name the null key (`q_gain` or
`iq_phase_deg`), as the unit test already required. No limit changed. Only this rule was run again, on the same message
as the official run (seed 2027): it holds. As a check that it can fail, a file that also lacks `floor_power` (so it
stops for another reason) now fails the rule. The evidence file still shows the official run's code (`eea4006`).
The thread reviewing PR 37 found this weakness.

## 4. Verdict
**V1: PASS.** Every check passed on its first official run, and all six broken versions were caught. The limits were not
changed after the run. V2-V5 are open (Member 1, `docs/validation/A4_receiver_flaws_heldout.md`, after the merge).

## 5. Measured vs assumed
- **Measured (by Member 1):** `q_gain`, `iq_phase_deg` and the filter shape of each recording.
- **Assumed:** signals see the same filter shape as the noise it was measured from.
- **Assumed:** `AIR_0010_00` gets the mirror values (`q_gain`, `iq_phase_deg`) of `AIR_0010_01`, because its drone has
  almost no signal near the centre. Only the mirror is borrowed: `AIR_0010_00` keeps its own measured filter shape and
  floor (their filters differ, about 20 vs 10 dB down at 20-25 MHz). Done in code since 20 Dec 2026, see section 6.
- **What V1 does not show:** that our messages look real. It shows that the code does what it is told.
- **Known limits of V2-V5:** only 5 of the 6 drones can be judged, one pair each. The match "with flaws" is partly automatic,
  because the values are copied from a real recording; the stronger evidence is that "no flaws" fails. The filter edge
  cannot be compared with real bursts, because our messages have no signal there.
- **Open question for the team:** section 6 of the plan expects messages without flaws to be "clearly detected". On one
  message a simple mirror check was right only 55-61% of the time (guessing gives 50%).

## 6. Addendum (2026-12-20): `AIR_0010_00` borrows its mirror in code
**Why.** Section 5 assumed the borrowing, but no code did it: `AIR_0010_00.json` holds `null` for `q_gain` and
`iq_phase_deg`, so `apply_receiver_flaws` stops (V1d rule 5) and every pair whose recording A is `AIR_0010_00` crashed
(6 of 28 pairs in the whole-dataset check, PR 49). Member 2's decision on PR 49 (option a): the borrowing lives in code,
not in the measurement file, which keeps saying what was measured.

**What changed.** `realism.receiver.with_borrowed_mirror` with the table `MIRROR_BORROW = {"AIR_0010_00": "AIR_0010_01"}`,
called in `assembly.run_batch` right after the measurement files are loaded. It borrows only when the recording is
in the table AND both its own `q_gain` and `iq_phase_deg` are `null`; then `q_gain`, `iq_phase_deg` and
`image_rejection_db` come from the listed run of the SAME drone, and `mirror_borrowed_from` names it. Every other
recording, and any file with its own values (a later re-measurement, the made-up values of V1e), is passed on as the
very same object. `params.load_measurements` is NOT changed, so the gate scripts and tests that load the files
directly (V1d rule 5, A5 V1a, the held-out and known-message checks) see exactly what they saw before.

**Order (disclosed).** The data was seen before this change: the null values (PR 36) and the crash (PR 49). The code
and its unit tests were written together and run while writing them. The rules R3 and R4 on the real recordings were
written here before their run. No limit is involved: every rule is exact.

**Pass rules.**
- **R1 unit tests** (`tests/test_mirror_borrow.py`, 17 tests): (1) `AIR_0010_00` gets the donor's three values and keeps
  its own floor, filter shape and edge, and the input dict is not changed; (2) every other recording comes back as the
  same object; (3) own values are never overwritten, also when only one of the two is `null`; (4) a `null` mirror
  without a table entry still stops with the key named (V1d rule 5 unchanged); (5) a donor with a `null` mirror, a donor
  of another drone, or a missing donor file stops; (6) the committed files: the borrowed result equals
  `apply_receiver_flaws` with `AIR_0010_01`'s mirror and `AIR_0010_00`'s filter, sample for sample; (7) end to end
  through `run_batch`: the message chain of every pair with `AIR_0010_00` first gets the donor's mirror, all other pairs
  their own values, and **off must fail**: with the table emptied, `run_batch` stops again on `q_gain`.
- **R2 nothing else changed:** the whole test suite passes.
- **R3 every other pair is bit-identical** (`scripts/check_mirror_borrow.py`): the real pipeline on the team's 12
  recordings with the whole-dataset check's Phase A settings (`one_real`, `snr_mode: floor` at 20 dB, 20 ppm, flaws on,
  12-bit rounding with re-snap; seed at its default), built one pair at a time with `main` before the change and with
  this change. For every pair whose recording A is not `AIR_0010_00`: both finish, and the SHA-256 of the final stream,
  of the message list and of the flaw values given to the message chain are equal.
- **R4 the `AIR_0010_00` pairs:** every pair with `AIR_0010_00` first stops before the change with the error naming
  `q_gain`, and finishes after it; its message chain gets `AIR_0010_01`'s `q_gain` and `iq_phase_deg`, `AIR_0010_00`'s
  own floor and filter shape, and the mark `mirror_borrowed_from: AIR_0010_01`.

**Broken versions** (made in a scratch copy, never committed), each must fail R1: never borrows; overwrites own
values; borrows the donor's filter too; no same-drone check; no check of the donor's `null`.

**Plausibility (reported, not a pass rule).** The borrowed mirror is 42.26 dB below the signal (`AIR_0010_01`, near
centre, bursts). `AIR_0010_00`'s own estimates by other methods: 42.09 dB from its noise (95% interval 41.31-42.89) and
41.29 dB from its bursts over a wider band. So the borrowed strength is within about 1 dB of what `AIR_0010_00` shows.
This is consistency, not proof: on `AIR_0010_01` the noise method and the burst method differ by 7.6 dB (34.70 vs
42.26 dB).

**Results** (official run 2026-12-20, this branch at commit 4abc786; before = `main` at `8ce8851`; evidence `docs/validation/A4_mirror_borrow_evidence.json`). R1: 17 of 17 tests pass. R2: the whole suite 932 passed, 0 failed, 1 skipped. R3: PASS, all 22 other pairs bit-identical (stream, message list, flaw values). R4: PASS, all 6 pairs with `AIR_0010_00` first stopped before (error names `q_gain`) and finish now with `AIR_0010_01`'s mirror and `AIR_0010_00`'s own floor and filter. All five broken versions failed R1 (checked in Claude's sandbox while writing the code). **Verdict: PASS**, waiting for the validator (Member 3).

**Limit.** The pairs with `AIR_0010_00` first (6 of 28 in the whole-dataset check) carry an assumed, not a measured,
mirror. It is a small effect: the mirror is about 42 dB below the message, and section 5 found a simple mirror check
right on only 55-61% of single messages.

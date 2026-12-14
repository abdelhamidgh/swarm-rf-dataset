# Gate report: A4 receiver flaws

Owner: Mohammad Ghabboun (Member 2) · Pass rules written: 2026-12-14, before the final code and before any official
run · Limits checked by Mohammad Maali (Member 1): **not yet** · Result: **not run yet**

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
| V1a mirror | set vs measured `q_gain` and `iq_phase_deg` | within 0.001 and 0.05°, every case |
| V1b filter | drop of single tones vs the recipe | within 0.1 dB, every tone |
| V1c loudness | message power before vs after | changes by less than 0.2 dB, every case |
| V1d safety | step off, missing or wrong values | rules below |
| V1e real pipeline | flaws on every inserted message vs recording A's values | V1a limits, every message |
| V1 broken versions | the V1 checks on five deliberately broken versions | each must FAIL |
| V2-V5 real recordings | mirror of our messages vs real bursts of the other recording | section 1c (second PR) |

**V1a.** All 5 message types, each with a random frequency shift (±48.75 kHz) and start phase, as step A3 gives them.
Values: 1,000 random pairs, `q_gain` from U(0.98, 1.02) and phase from U(−2°, +2°), each with the filter off, with a flat
filter and with a steep one (20 dB down at 20-25 MHz, centre 1.7 dB below the 1-14 MHz average). Estimator: least
squares of the output on the clean message and on its complex conjugate, both passed through a separate copy of the
filter written in the script. Their ratio gives the mirror, and from it the two numbers. Seed 2027.

**V1b.** Tones at 0, ±2, ±5, ±10, ±20 and ±25 MHz, no mirror, with the flat, the steep and a lopsided filter; measured on the middle half of 12,000 samples.

**V1c.** The V1a messages, with values in the range seen in the real recordings (`q_gain` 0.99-1.01, phase 0-1.5°).

**V1d.** PASS if:
1. flaws `None` returns the very same object;
2. a missing, empty (`null`), NaN or impossible `q_gain` or `iq_phase_deg` stops with a clear error;
3. a missing or broken filter shape stops with a clear error, except for the dummy file (marked `"dummy": true`);
4. length is unchanged and the output is complex64.

**V1e.** The real pipeline (`assembly.run_batch`) on the team's 12 recordings, `freq_shift_ppm: 20`, `background_mode:
both_real`, `traffic_mode: simulated`, built twice with the same seed (12): step on and step off. Every recording gets its
own made-up values, at least 0.005 or 0.25° apart, so a mix-up is visible. The message inside the final signal is
(stream with the step on) − (stream with the step off) + (the message sent with the step off).

**Broken versions**, made inside the validation script only, never in `src`. Each must FAIL the check named here:
(a) no mirror: V1a; (b) phase with the wrong sign: V1a; (c) recording B's values instead of A's: V1e; (d) filter flipped
left to right, tested with a lopsided filter: V1b; (e) centre not set to 0 dB: V1b and V1c.

*Why both numbers are checked:* (b) gives a mirror of exactly the same strength, so `image_rejection_db` alone would
miss it.

## 1b. How we keep it fair
- **Where the limits come from.** The smallest near-centre mirror measured in the real recordings (Mavic 2) is about
  0.005 of the signal's size. An error of about 10% of it is 0.0005, which is 0.001 in `q_gain` or 0.06° in phase (rounded
  down to 0.05°). The 10% is a judgement, not a published rule.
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
- Member 1 checks the limits before the official run.
- After that the limits do not change. If the function fails, the function is fixed.

## 1c. Comparison with real recordings (V2-V5, second PR)
Needs Member 1's final measurement files (PR 36). The details are fixed here before that run. Agreed so far:
- Our messages get the flaws of one recording and are compared with the real bursts of the **other** recording of the same
  drone, then the two are swapped. Distance = size of the difference between the two mirror ratios (complex numbers).
- V2/V3: they must be as close as the two real recordings are to each other.
- V4/V5: messages without flaws must be clearly further away, judged on at least 300 messages per recording together.
- Exploratory numbers for this comparison have already been seen (14 Dec); the final report must say so.

## 2. Data
- V1a-V1d: synthetic only (our own messages and tones). V1e: the 12 recordings listed in `A3_freq_shift.md`, only as
  background.

## 3. Results
Not run yet.

## 4. Verdict
Open.

## 5. Measured vs assumed
- **Measured (by Member 1):** `q_gain`, `iq_phase_deg` and the filter shape of each recording.
- **Assumed:** signals see the same filter shape as the noise it was measured from.
- **Assumed:** `AIR_0010_00` gets the mirror values of `AIR_0010_01`, because its drone has almost no signal near the centre.
  Their filters differ (about 20 vs 10 dB down at 20-25 MHz), so this is a weak assumption.
- **What V1 does not show:** that our messages look real. It shows that the code does what it is told.
- **Known limits of V2-V5:** only 5 of the 6 drones can be judged, one pair each. The match "with flaws" is partly automatic,
  because the values are copied from a real recording; the stronger evidence is that "no flaws" fails. The filter edge
  cannot be compared with real bursts, because our messages have no signal there.
- **Open question for the team:** section 6 of the plan expects messages without flaws to be "clearly detected". On one
  message a simple mirror check was right only 55-61% of the time (guessing gives 50%).

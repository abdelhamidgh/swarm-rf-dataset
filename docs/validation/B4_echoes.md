# Gate report: B4 echoes (delayed, weaker copies of a message)

Owner: Mohammad Ghabboun (M2) · Validator: Abdelhamid Ghannam (M3) · Date: 22 Dec 2026 · Commit: 1ac9afc (rules: c5cca28)
· Script: `scripts/validate_echoes.py` · Seed: 20261224

Status: **owner run: 8 of 8 rules PASS (B4-f checked on the scenario presets on 25 Dec). Validator approved PR 59 (23 Dec); signed line pending.**

## 0. What B4 does
Reflections from the ground and buildings reach the receiver a little later than the direct signal. Each message
gets its own set of 3 paths (`echoes: "taps"`):

1. Direct path at delay 0 with power K / (K + 1), K = `rician_k_db` (the same K as B3).
2. Two echoes at delays t1 and t2 = r · t1, r drawn evenly from 1.5 to 3, that share the power 1 / (K + 1) with an
   exponential profile (P2 / P1 = exp(-(r - 1))). Each echo has a random phase.
3. t1 is set so that the RMS delay spread of **all paths, the direct one included** (the 3GPP definition), equals
   `echo_delay_spread_ns` exactly:  DS = sqrt( sum(P t^2) - (sum(P t))^2 ),  sum(P) = 1.
4. The message is the sum of its delayed copies (fractional-delay filter), cut to its own length, then scaled back to
   **its own power**. So B4 changes only the message's shape; its loudness belongs to B1-B3, and fading is not
   counted twice.

`echoes: "two_ray"` is not built: B1's `two_ray` path loss already holds the ground reflection.

## 1. Pass rules (written BEFORE any run)
| # | Check | Metric | Pass rule |
|---|---|---|---|
| B4-a | V1 tap power | total power of the drawn taps, 10,000 draws | 1 within 1e-6, every draw |
| B4-b | V1 delay spread | set to 10, 30, 50, 100 and 150 ns, at K = 10 and 15 dB, 200 messages each; measured back **blind** from the output with the known message (channel over the message's band, matrix pencil for the delays, least squares for the gains) | within ±10% or ±2 ns, whichever is larger, every message |
| B4-c | V1 single delay | one path at 0.3, 0.5 and 2.7 samples; delay measured from the phase slope over the message's band | within 0.05 samples |
| B4-d | V1 no echo | one path at delay 0, gain 1 | output = input within 1e-6 |
| B4-e | V1 power kept | each message's power after / before, 10,000 messages | within 0.05 dB, **every** message |
| B4-f | literature range | every `echo_delay_spread_ns` used by a scenario preset | inside 10-150 ns (section 2) |
| B4-g | "off" must fail | B4-b with `echoes: "off"` | must FAIL at every set value |
| B4-h | off = unchanged; own stream | the chain with every layer off vs before; the chain with echoes on vs off | off: bit-identical; on: same messages, places, SNR, frequency offsets and phases, only the shape differs |

Reasons for the numbers: B4-e is per message because taps with total power 1 and random phases still change a message's
power by 1.5-4.8 dB (standard deviation; simulation before this layer existed), which a rule on the average cannot see.
B4-b's ±10% is an estimate, not derived from a source; ±2 ns covers the small values. B4-c: 0.05 samples = 0.8 ns.

Validation protocol: V2 (held-out real data), V3 (real-vs-real margin) and V5 do not apply. No recording has known
echoes, and echoes this small cannot be told apart from the drone's own waveform in our recordings.

## 2. Data and sources
Synthetic only: the 5 real protocol message types at 60 MS/s.

| Delay spread | Value | Source |
|---|---|---|
| aerial, clear view / blocked | 10 / 30 ns | 3GPP TR 36.777 Annex B.1.1, Tables B.1.1-1 and B.1.1-2 (read from a transcription, github.com/MehdiZD97/3gpp-tr-library; to be checked against the 3GPP document) |
| measured, 2.5 GHz, drone at 15 m | about 155 ns (log10 mean -6.81) | Rodriguez-Pineiro et al., arXiv:2007.11502, Fig. 7b |

**Seen before these rules were written:** simulations of taps on synthetic messages (the power change above). The layer
itself did not exist. No real recording was used.

**Changed while writing the code, before the frozen run (rules unchanged):** the measuring tool of B4-b, not the layer.
In the unit tests the first version read 13.4 ns for a set 10 ns, although the channel in the output matched the drawn
taps within 2e-7. At 10 ns neighbouring paths are about 14-83 ns apart, far closer than 1 / bandwidth (250 ns), so the blind
measurement magnifies tiny rounding errors. It now uses more of the message's band, always 3 paths, wider zero guards
and double precision; on 4,000 test messages (other seeds) at 10 ns it is within 0.74 ns.

## 3. Results
One run on the frozen seed, no uncommitted changes. Numbers: `B4_echoes_evidence.json`.

| # | Result | Pass? |
|---|---|---|
| B4-a | worst error 2.2e-16 (10,000 draws) | PASS |
| B4-b | 2,000 messages, all inside the limit. Set 10 ns: 9.61-10.34 ns (K = 10 dB), 9.99-10.01 ns (K = 15 dB). Set 30-150 ns: within 0.002 ns | PASS |
| B4-c | worst error 1.6e-7 samples | PASS |
| B4-d | worst error 1.1e-15 | PASS |
| B4-e | worst change 7.1e-9 dB (10,000 messages) | PASS |
| B4-f | presets (f467974, `configs/scenarios/`): countryside 10 ns, city 30 ns, both inside 10-150 ns; neither combines K 15 dB with 100-150 ns (section 5 limit); open_field has echoes off. Checked on 25 Dec, after the frozen run; no rule changed. Also enforced by `tests/test_b8_loss.py` | PASS |
| B4-g | off measures 0 ns, so B4-b's rule fails at all 5 set values, as it must | PASS |
| B4-h | off: bit-identical; on: same SNR, frequency offsets and phases, only the shape differs | PASS |

B4-h compares the chain without and with the (switched-off) scenario channel, on this commit. Extra check, not in the
script: 200 messages through the chain with every layer off give the same SHA-256 with the `phaseB` code before this
branch (f2079cc) and with this commit. Message places are not covered by B4-h's run: it uses the chain only, and the
echoes have their own random stream, so they cannot move a message.

## 4. Verdict
Owner: the layer does what section 0 says. **This shows the code is correct, not that the echoes are realistic:** a, c, d
and e are close to exact because the layer builds in what they check; B4-b is the independent one (it never sees the
drawn taps). Realism rests on the literature values in section 2.

## 5. Measured vs assumed
- Measured from our data: nothing (no recording has known echoes).
- Assumed: 3 paths, the exponential profile, the range of r, one new draw per message (messages of one drone a few ms
  apart would share their echoes in reality), and the delay spread range of section 2.
- Limits (checked after the frozen run with 6,000 other draws per value, no rule changed):
  - The delay spread includes the strong direct path, so a high K with a large delay spread pushes the echoes far out.
    The latest echo came at 124 ns for a set 10 ns, 372 ns for 30 ns, and 1,861 ns for 150 ns (about 560 m of extra
    path). Presets should not combine K = 15 dB with 100-150 ns.
  - The part of an echo that falls after the end of the message (0.20-0.26 ms) is cut.
  - The effect is small at short delay spreads: at K = 10 dB, what a single gain cannot explain is 24 dB below the
    message at 10 ns, 16.5 dB below at 30 ns and 10 dB below at 150 ns (medians, 200 messages).

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Abdelhamid Ghannam (M3)
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

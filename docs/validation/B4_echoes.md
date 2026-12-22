# Gate report: B4 echoes (delayed, weaker copies of a message)

Owner: Mohammad Ghabboun (M2) · Validator: Abdelhamid Ghannam (M3) · Date: <run date> · Commit: <run hash>
· Script: `scripts/validate_echoes.py` · Seed: 20261224

Status: **pass rules (written before the layer was built or run).**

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
taps within 2e-7. At 10 ns the paths are about 40-120 ns apart, far closer than 1 / bandwidth (250 ns), so the blind
measurement magnifies tiny rounding errors. It now uses more of the message's band, always 3 paths, wider zero guards
and double precision; on 4,000 test messages (other seeds) at 10 ns it is within 0.74 ns.

## 3. Results
Not run yet.

## 4. Verdict
Not run yet.

## 5. Measured vs assumed
- Measured from our data: nothing (no recording has known echoes).
- Assumed: 3 paths, the exponential profile, the range of r, one new draw per message (messages of one drone a few ms
  apart would share their echoes in reality), and the delay spread range of section 2.

## 6. Independent validation (Phase B ring, plan section 4)
Validator (not the owner): Abdelhamid Ghannam (M3)
- Pass rules committed before the run (commit of the rules: <hash>, of the run: <hash>): yes / no
- Rerun from a clean checkout with the committed script, config and seed: reproduced yes / no
- Numbers equal to section 3 (or the difference explained):
- Main formula read in the code:
- `Validated by <name>, <date>, commit <hash>, reproduced: yes / no, notes`

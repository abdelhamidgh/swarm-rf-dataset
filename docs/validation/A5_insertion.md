# Gate report: A5 putting messages in + labels (chain order, `overlaps_band`)

Owner: Abdelhamid Ghannam (Member 3) · Pass rules written: 2026-12-15, **before any check was run**

**What this step covers:**
1. **Chain order:** frequency shift → receiver flaws → loudness. The receiver's filter changes a message's
   power a little, so the loudness is set last: the SNR in the data is then exactly `msg_snr_db`.
   (Before: loudness → flaws, up to about 0.2 dB off.)
2. **`overlaps_band` label:** for every message, whether a band signal (e.g. the video link, Member 1's band
   times) is on at the same time **and** in the same frequencies as the message. The message occupies
   shift ± (fs / sps) × (1 + rrc_beta) / 2 (±2.025 MHz at 60 MS/s, sps 20, β 0.35). Which band times apply
   depends on the background: `zero` → none (the gaps are zero, so `False`); `one_real` → recording A's;
   `both_real` → A's and B's. Outside the time Member 1 checked, the answer is unknown (empty) unless an
   "on" interval overlaps. The insertion log also gets `band_on_during_msg` (time only, any frequency).
3. **Placement and labels:** every message sits in a gap and in its sender's turn, and every label can be
   recomputed from the insertion log alone.

## 1. Pass rules (written BEFORE running)

| Check | Metric | Pass rule |
|---|---|---|
| **V1a** order (known truth) | SNR of each message after shift + flaws (a real measurement file, e.g. INS_0010_02, with its filter shape) + loudness, `snr_mode: floor`, 60 MS/s, 6 targets × 5 message types | every case within **±0.01 dB** of the target |
| **V1b** labels (known truth) | every label column recomputed independently from the insertion log (present, num_packets, partial, msg types, links via `clean_checks.check_labels`; `msg_snr_db`; `overlaps_band`) | **100%** match, both traffic modes, demo corpus and our 2 local recordings |
| **V1c** overlap (known truth) | `overlaps_band` with synthetic band times whose answer is known: band on / off at the message time, band inside / outside the message's frequencies, message inside / outside the checked time, three background modes | **100%** equal to the known answer |
| **V1d** placement | every inserted message: inside a gap (0.1 ms margin), inside its sender's TDMA slot, never overlapping another message | **100%**, both traffic modes |
| **V1e** nothing else changes | default settings vs `phaseA` before this step | builds **bit-identical** (labels except the new value of `overlaps_band` in zero mode, insertion log except the new columns, every IQ file) |
| **V4** negative controls | (a) the old order (loudness → flaws) on V1a; (b) labels checked against a log with every message moved by one example; (c) overlap computed with time only, on a band outside the message's frequencies | (a) must **FAIL** ±0.01 dB; (b) must **FAIL** 100%; (c) must give a different answer than V1c's truth |
| **V2** real data (needs `one_real`) | on the 12 CLEAN flying recordings: share of messages with `band_on_during_msg` vs the band's on-time in the gaps (Member 1's `band_on_frac`) | reported per recording, no pass rule (a sanity check: the two should be close; a message lasts 0.23 ms, so its share is a little higher) |
| **V3**, **V5** | N/A: this step joins the other steps and writes labels; it has no real counterpart to compare with and nothing to ablate beyond V4 | — |

## 2. Data
- V1a: synthetic messages through the pipeline's own modulator; a real measurement file for the flaws.
- V1b, V1d, V1e: the demo corpus and our 2 local CLEAN recordings (AIR_0001_00, MA1_0001_00).
- V1c: synthetic band times.
- V2: the team's 12 CLEAN flying recordings with Member 1's band times, once `one_real` exists.

## 3. Results
Run 15 Dec, `tests/test_a5_insertion.py` (17 tests) + full suite (829 pass) + real-data regression.

| Check | Result | Rule | Verdict |
|---|---|---|---|
| V1a order | worst SNR error < 0.01 dB over 11 usable measurement files × 6 targets × 5 message types, with the frequency shift and the flaws on (AIR_0010_00 has no near-centre flaw value and is left out, as `apply_receiver_flaws` refuses it) | ±0.01 dB | PASS |
| V4a old order | worst error **0.040 dB** (MAV_0010_01; 0.008–0.040 dB over the 11 files) | must FAIL ±0.01 dB | FAIL as required |
| V1b labels | every label of every example recomputed from the insertion log alone: 0 differences, both traffic modes (demo, 3 pairs) | 100% | PASS |
| V4b shifted log | log moved by one example: differences found | must FAIL | FAIL as required |
| V1c overlap | 7 known cases (band on/off, same/other frequencies, touching edges, outside the checked time, shifted message) + the 3 background modes + the message width (±2.025 MHz): all equal to the known answer | 100% | PASS |
| V4c time only | a band at other frequencies: time-only says True, the rule says False | must differ | PASS (differs) |
| V1d placement | every message inside a gap (0.1 ms margin), inside its sender's slot, never two at once; both traffic modes | 100% | PASS |
| V1e nothing else changes | default builds on our 2 local recordings, both traffic modes: labels identical except `overlaps_band` (now False instead of unknown: the gaps are zero), insertion log identical except the 2 new columns, all 400 IQ files bit-identical; Member 4's audit PASS on the demo build | identical | PASS |
| V2 real data (extra run, 18 Dec; the 12 still to do) | our 2 local hovering recordings, `one_real` with PR 40 + 41 merged in a temporary copy, each recording once as A: band on during the message **89.5%** (AIR, M1's on-time in gaps 82.4%) and **95.0%** (MA1, 84.6%), as expected a little higher (any overlap with a 0.23 ms message counts); band state known for 71–73% of messages (the rest is outside Member 1's checked time → unknown); `overlaps_band` True 0 times: both bands (AIR −18.9…−17.9 MHz, MA1 +3.2…+16.1 MHz) lie outside the message's ±2.1 MHz | reported | consistent |

Effect size of the order fix: up to 0.04 dB on the measured flaws (small, but the SNR is now exact).

## 4. Verdict
**V1 PASS, V4 controls behave as required.** V2 (reported, no pass rule) consistent on the extra run; limit: 36.5% of messages got `overlaps_band` unknown (outside Member 1's checked time; the 27–29% quoted earlier was the time-only `band_on_during_msg`, corrected 19 Dec) → fixed by section 6.

## 5. Measured vs assumed
- Measured: band on-times and frequencies (Member 1).
- Assumed: the message occupies ±(1+β)/2 of its symbol rate around its shifted centre (the RRC pulse's
  bandwidth); a band counts as overlapping if any of its frequencies fall inside that range.

## 6. Change after the data (19 Dec, team decision P4.2), written BEFORE the re-run
The extra run gave `unknown` for 27–29% of messages although no band of those recordings is ever near the
message's frequencies. New rule for `overlaps_band`: **frequency first** — if no band of the recording (any
"on" row, at any time) overlaps the message's frequencies, the answer is **False**, even outside the checked
time. Only bands that do share frequencies need the time check (as before). `band_on_during_msg` (time only)
is unchanged. Assumption (stated): `find_band` lists every band a recording has. Disclosed as a change after
seeing data; the risk is low because this is extra information, not the swarm label.

| Check | Pass rule |
|---|---|
| **V1c'** known truth: the 7 old cases (answers unchanged: the one outside the checked time stays `None`, because band B at −3…+3 MHz does share the centred message's frequencies; corrected 19 Dec before any run, the first text said it would become False) + new cases: outside the checked time with a band at the same frequencies elsewhere in time → `None`; outside the checked time, band only at other frequencies → `False`; a recording with no bands at all → `False` everywhere | 100% equal to the known answer |
| **V4c'** | the old rule (time check first) on the new cases must give a different answer than the truth on at least one case |
| **V2'** (reported) | re-run on the extra held-out pair: share of `unknown` `overlaps_band` (expected near 0%: both bands are outside ±2.1 MHz) |

### 6.1 Result (19 Dec)
`tests/test_a5_insertion.py`: 21 pass (V1c' known-truth cases all equal to the truth; V4c': the old rule gives
`None` where the truth is `False`). Re-run on the extra held-out pair (same builds, same seed):

| A recording | Messages | `overlaps_band` unknown before → after | True | Messages unchanged |
|---|---|---|---|---|
| AIR_0001_00 | 583 | 36.5% → **0.0%** | 0 | yes |
| MA1_0001_00 | 589 | 36.5% → **0.0%** | 0 | yes |

`band_on_during_msg` (time only) is unchanged (155 / 171 unknown), as intended.
**Verdict: PASS.**


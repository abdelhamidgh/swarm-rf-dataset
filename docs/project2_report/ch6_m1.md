<!-- Writer: (M1) · Reviewer: (M4) · Draft 1, 1 Jan 2027 -->
<!-- Sources: docs/validation/A0 gate report, A4_receiver_flaws_heldout.md, A4_receiver_flaws_known_message.md, A4_receiver_flaws.md (addendum), inband_snr.md, B6_burst_statistics_v1/v2/v3.md, B6_real_interference.md, whole_dataset_shortcuts_v3_*.md (8 reports), final_build/build_summary_*.json. -->
<!-- For Member 3 (compiler): Chapter 6 has no file slot for the other members, so this file holds Member 1's results. Each part says where it goes:
     6.2.3 (A0, A4) under "6.2.3 Other Phase A Steps"; 6.3.6 under "6.3.6 Wi-Fi and Bluetooth Backgrounds (B6)";
     6.6.1-6.6.2 are offered for "6.6 Final dataset numbers" (your section; take them, change them or leave them out).
     Numbering: Tables 6.10-6.15 are placeholders; set them when the report is compiled. -->

## 6.2.3 Other Phase A Steps (Member 1's parts: A0, A4, in-band SNR)

### Measurements of the Recordings (A0)

Table 6.10: Results of A0 (gate report A0, 12 CLEAN recordings).

| Check | Result | Pass? |
|---|---|---|
| V1 bands, known truth | 11 fake bands (0–10 dB, on 10–90 % of the time, bursts 0.05–1 ms) in real noise: every one found, edges within 0.5 MHz, on-time within 0.05; no band found when none was added | PASS |
| V1 floor with bands | floor moved by at most 0.079 dB in 6 cases (tolerance 0.2 dB) | PASS |
| V1 flaws, known truth | added q_gain 1.03 and 2.0° measured back within 0.0013 and 0.024° (tolerance 0.005 and 0.2°) | PASS |
| V2 held-out mirror | half of the bursts predicted from the other half, 200 splits: median error 25.6 % of the mirror, limit 41.1 % | PASS |
| V3 real-vs-real | margins: floor ±9.0 dB, q_gain ±0.0030, phase ±0.17°, image rejection ±1.48 dB | (sets the margins) |
| V4 negative controls | nothing added: no band found; flaw not added: every recording fails V1 | PASS (fails as it must) |
| V5 ablation | without the band mask the floor is up to 7.09 dB too high; measured across the band instead of near the centre, the V2 error rises to 82.1 % | PASS |

The V5 rules were written after their numbers were known, and the reading of the V2 rule ("at most half") was written together with the report. Both are marked in the gate report. AIR_0010_00 has no mirror value: its drone sends almost nothing near the centre, and the method refuses a value it cannot measure well.

### Receiver Imperfections (A4): the Held-Out Check, the Known-Message Fit and the Mirror Borrow

Table 6.11: Results of Member 1's A4 checks.

| Check | Data | Result | Pass? |
|---|---|---|---|
| V2 held out | 5 drones × 2 ways, 10,000 messages each | distance to the other recording 12–77 % of the allowed distance in all 10 cases | PASS |
| V2e end to end | 10 recordings | measured mirror back to the file's value in all 10 | PASS |
| V3 real-vs-real | 5 drones | 0.00032 (MIN) to 0.00202 (DIS) | (sets the margins) |
| V4a no flaws | 11 recordings | 0.0047–0.0099 away, 2.0–5.4 × the allowed distance | PASS (fails as it must) |
| V4b phase sign flipped | 10 cases | 0.010–0.019 away | PASS (fails as it must) |
| V5 ablation | 10 cases | without flaws 3.6–40.6 × further away than with them | PASS |
| Known-message fit | 5 protocol types × 40 messages × 11 recordings | worst error 1.3 × 10⁻⁹ in gain, 5.5 × 10⁻⁸ ° in phase (limits 10⁻⁴ and 0.01°) | PASS |
| Known-message controls | no flaws; sign flipped; filter left out | each fails on all 11 recordings | PASS (fails as it must) |
| Mirror borrow | 28 pairs of the whole-dataset check | 22 pairs bit-identical before and after; the 6 with AIR_0010_00 first now finish with the borrowed mirror | PASS |

The known-message fit was validated by Member 4, who reproduced it exactly. The borrow's result waits for its validator's rerun (Member 3).

**What the results mean.** The step applies exactly the measured values, on every kind of message, and messages without the flaws are clearly further from the real recordings than messages with them. What the results do not show is that a detector could use the mirror. Measured blind, the real protocol messages show a mirror-like part of their own ($|\rho| = 0.0206$) that is about twice the receiver's, and on one message a simple mirror check told messages with and without flaws apart only 55–61 % of the time.

### In-Band SNR

The SNR of the pipeline is set over the noise of the whole 60 MHz. Inside the message's own band (±2.025 MHz), the SNR is 11.28–12.70 dB higher, depending on the recording, or 10.08–11.98 dB higher when the offset at 0 Hz is counted as interference. So a message set to 20 dB has an in-band SNR of about 31–33 dB. This is a reported number, with no pass rule. It matters when our SNR values are compared with other work, which often gives the SNR inside the signal's band.

## 6.3.6 Wi-Fi and Bluetooth Backgrounds (B6, Member 1's part)

Table 6.12: Known-truth check of the burst measurement (gate report B6 burst statistics).

| Version | Seeds | Rows passed | Result | What changed before it |
|---|---|---|---|---|
| 1 | from 20261222 | 13 of 13 | PASS | — |
| 2 | from 20261223 | 13 of 14 | FAIL (V4b: 9 unmatched bursts in 5 s, limit 1 per s) | a first look at the CLEAN recordings: the wandering offset at 0 Hz and the drones' own bands were added to the test |
| 3 | from 20261224 | 14 of 14 | PASS | the check counted every planted burst as real; the detector unchanged |

In version 3, every planted burst of at least 6 dB was found (394 of 394 Wi-Fi-like, 363 of 364 Bluetooth-like). Their edges were within 2.9 µs for 95 % of the strong ones and their centres within 0.047 MHz. The rate and busy share came within 1.3 % of the truth. Pure noise gave 1 burst in 5 s. Version 2's failure came from the check, not the detector: 8 of the 9 "made-up" bursts were real planted Bluetooth hops in the 0 Hz zone that the check had left out of its truth. Its report is kept unchanged.

On the 36 real interference recordings the measurement gives the results of Table 3.15. Bluetooth shows as more and longer narrow bursts (308 → 419 per second with BLUE, median length 79 → 127 µs). Wi-Fi shows as wide bursts with a small busy share. Most importantly, the activity mask takes in much of the interference: its share rises from 0.135 to 0.204–0.299. These numbers are reported, not judged. The B6 gate itself, which compares our backgrounds with held-out BLUE and WIFI recordings, has not been run (Section 3.6.6).

## 6.6.1 The Final Dataset (offered for Section 6.6)

The final dataset was built at commit 620b080 with seed 20261229 by `build_final.py`, in four versions. Each version has a core part, from the 12 core recordings with training, validation and test splits, and an extra test part, from 12 more recordings used for testing only. Each recording is in at most two pairs.

Table 6.13: The final dataset (build summary; every part passed its label checks and the audit replay).

| Version | Part | Examples | With a message | Check model (balanced accuracy) |
|---|---|---|---|---|
| base | core | 3,600 | 238 | 56.5 % |
| base | extra test | 4,800 | 322 | 59.8 % |
| countryside | core | 3,600 | 239 | 54.4 % |
| countryside | extra test | 4,800 | 319 | 56.1 % |
| city | core | 3,600 | 239 | 54.0 % |
| city | extra test | 4,800 | 319 | 55.1 % |
| open_field | core | 3,600 | 239 | 55.7 % |
| open_field | extra test | 4,800 | 319 | 57.4 % |

About 6.6 % of the examples contain a message. The simple check model finds them only a little better than guessing (54–60 %), which is the intended level: the task is learnable but not trivial.

## 6.6.2 Shortcut Checks of the Final Dataset (offered for Section 6.6)

The whole-dataset checks of Section 3.7.2 were run on all eight parts of the final dataset with the same code and the same rules (v3, rules committed on 30 Dec). Each run first confirmed that the examples it checked were exactly the dataset's examples: 3,600 or 4,800 identical in every part.

Table 6.14: Shortcut checks of the final dataset (AUC; 0.5 means no better than guessing).

| Check | base | base extra test | scenario core | scenario extra test | Rule | Pass? |
|---|---|---|---|---|---|---|
| W1 label leak (quiet-matched) | 0.466 | 0.499 | 0.485 | 0.492 | interval inside 0.5 ± δ | PASS (all 8) |
| G beyond the gap structure | −0.050 | +0.017 | −0.028 | +0.020 | interval inside 0 ± δ_G | PASS (all 8) |
| W2a untouched samples | 0 different | 0 different | 0 different | 0 different | exactly 0 | PASS (all 8) |
| W2b background near messages | 0.520 | 0.499 | 0.506 | 0.492 | interval inside 0.5 ± δ | PASS (all 8) |
| W3 12-bit grid | 0.491 | 0.493 | 0.490 | 0.491 | interval inside 0.5 ± δ | PASS (all 8) |
| V1 planted 0.5 dB leak, caught by W1 | 0.985 | 0.983 | 0.985 | 0.980 | must be caught | PASS (all 8) |
| V4a visible messages at 20 dB | 0.812 | 0.880 | 0.812 | 0.880 | must be found | PASS (all 8) |
| V4b rounding off | 1.000 | 1.000 | 1.000 | 1.000 | must be found | PASS (all 8) |

"Scenario" means countryside, city and open_field, which gave the same numbers in every row but one. The scenarios change only the messages (their loudness, fading and echoes), while W1, G, W2 and W3 look at the background or at samples outside the messages. So they see the same streams in all three. The one row that differs is V4a as built, with the scenario's own message loudness, which is reported and not judged: 0.670 (countryside), 0.638 (city) and 0.733 (open_field) in the core parts, and 0.76–0.83 in the extra test parts. Weaker and faded messages are harder to see, as expected.

Table 6.15: How the checks got to this result (Section 3.7.3).

| Run | Date | Result | What was done |
|---|---|---|---|
| v1 | 21 Dec | W1 FAIL (0.551, limit 0.55) | diagnosis: with one message per gap, the number of gaps predicted the label; messages are now placed by time (Section 3.4) |
| v2 | 24 Dec | W2b FAIL (0.555) | diagnosis: a message blocked by a burst started right after the burst ended |
| v3, first | 30 Dec | 7 of 8 parts PASS; W2b FAIL on the extra test pairs (0.565) | same cause; a new setting, `gap_start`, was added |
| v3, after the fix | 31 Dec | 8 of 8 parts PASS | `gap_start = "random"`, the dataset rebuilt, the rules unchanged |

The rules of v3 were not changed after the failure: the pipeline was fixed and the dataset rebuilt. One rule of v3 differs from v2 and was written down before the official run, because a practice run showed the reason: V4a is judged at 20 dB with the channel layers off, so that the control tests the features and not the scenario.

**What the results mean.** With these features and this classifier, nothing outside the messages gives the label away in any part of the final dataset, and the same checks catch a planted 0.5 dB leak almost every time. This does not prove that no shortcut exists. A stronger model working on the raw samples could find something these features miss, and that is a stated limit.

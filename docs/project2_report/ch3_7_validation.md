<!-- Writer: (M1) · Reviewer: (M4) · Draft 1, 1 Jan 2027 -->
<!-- Sources of every number: docs/validation/README.md; whole_dataset_shortcuts.md (v1), whole_dataset_shortcuts_v2.md,
     whole_dataset_w1_diagnosis.md, whole_dataset_w2b_diagnosis.md, whole_dataset_shortcuts_v3_<version>.md and their
     evidence files; docs/CHANGELOG.md (30 and 31 Dec 2026). The v3 results before the W2b fix are in git at 5ca24e7. -->
<!-- Numbering: Algorithm 3.20, Table 3.20-3.22 and Equations 3.20-3.21 are placeholders; set them when the report is compiled. -->

## 3.7 The Validation Protocol

Sections 3.5 and 3.6 each end with a short list of checks. This section explains where those checks come from and what they are allowed to conclude. It also describes a second level of checking that looks at the finished dataset as a whole. The question behind both is the same: can a detector trained on our data learn to find drone-to-drone messages, or could it learn something easier that only our simulation produces?

### 3.7.1 The step-by-step protocol (V1–V5)

Every step of the pipeline (A0–A6, B1–B8) had to pass the same five checks before it was used (Table 3.20).

Table 3.20: The five checks every step passes.

| Check | Question it answers | How it is done |
|---|---|---|
| V1 known truth | Does the code do exactly what it should? | Apply the step with a known value to a synthetic signal and measure it back. The error must be below a stated tolerance. |
| V2 held-out real data | Does the result look like real data, and not only like the data it was tuned on? | Measure on some recordings and check on a recording that was not used, repeated for every recording. |
| V3 real-vs-real margin | How close is close enough? | Compare two real recordings of the same drone. Their natural difference is the margin our result has to stay inside. |
| V4 negative control | Can the check catch a bad result at all? | Run the same check with the step switched off, or with a deliberately wrong input. It must fail. |
| V5 ablation | Is the step needed? | Remove the step. The match with real data must get measurably worse. |

Four rules go with the checks.

1. **Rules first.** The pass rules of a check are written into its report and committed to git before the check is run. The toolkit stores a fingerprint of the rules and refuses to write results under rules that have changed, so a result cannot be made to pass afterwards.
2. **A second member reruns it.** Each member's work is rerun by another member in a fixed ring (Member 3's by Member 1, Member 1's by Member 4, Member 4's by Member 2, Member 2's by Member 3), who signs the report.
3. **Honest statistics.** One recording is one independent unit, because pieces of the same recording are not independent. Intervals are 95 % bootstrap intervals over whole recordings or pairs. "Matches real data" means the difference lies inside the V3 margin. Results are given per recording, and the seed, commit and configuration are saved with every result.
4. **A failure is kept.** A failed report stays in the repository as it is. The cause is then looked for in a separate diagnosis, which is marked as exploratory and judges nothing. Only after that is the step changed, and the next run gets its own rules, written before it. Sections 3.5 and 3.6 report several such failures, for example B2's first run and A6's re-snap.

### 3.7.2 Whole-dataset shortcut checks

**Problem.** A step that passes on its own can still leave a clue when all steps run together. A classifier only needs one small difference between examples with and without a message, for example in the noise level, the spectrum or the 12-bit codes, to score well without ever finding a message. This is often called shortcut learning. Checking each step on its own cannot rule it out, so we look for it in the finished dataset.

**Idea.** The most direct way to look for such a clue is to try to find it. A classifier is trained to separate two groups, using only features that should carry no information about the label. If it does no better than guessing on examples it has not seen, the groups cannot be told apart by those features. This is sometimes called a classifier two-sample test. We report the area under the ROC curve (AUC): 0.5 means guessing, 1.0 a perfect separation.

**Algorithm 3.20** (one check on one version of the dataset):

1. Rebuild the version in memory with exactly the catalog, configuration and seed the dataset was built with, read from its `metadata.json`. Compare every rebuilt example with the dataset's `labels.csv`. If any differs, stop without judging anything.
2. For every example, compute the check's features (Table 3.21). W1 uses the stream **before** our messages are added, so any difference it finds must come from the background and not from the messages themselves.
3. Train a gradient-boosted classifier (scikit-learn [23]) with 5-fold cross-validation, grouped by recording pair, so that no pair is in a training fold and its test fold at once. Compute the AUC of the out-of-fold predictions.
4. Find the margin from the data itself. Repeat step 3 with the labels shuffled 100 times, which gives the AUC that pure chance reaches on this data, and set

$$\delta = \max\!\left(0.05,\; 2\, q_{0.975}\!\left(\left|\mathrm{AUC}_{\mathrm{shuffled}} - 0.5\right|\right)\right) \qquad (3.20)$$

where $q_{0.975}$ is the 97.5th percentile over the shuffled runs.

5. Compute a 95 % interval of the AUC with a bootstrap over pairs (1,000 rounds).
6. PASS when the whole interval lies inside $0.5 \pm \delta$.

W1 on its own cannot tell whether a clue comes from the background or from **where** the messages happen to be placed, since some gaps are more likely to hold a message than others. The check G separates the two:

$$G = \mathrm{AUC}(\text{gap structure} + \text{W1 features}) - \mathrm{AUC}(\text{gap structure}) \qquad (3.21)$$

The gap structure is the example's quiet share, the number of gaps touching it, their total and longest length, and the number of drone bursts in it. G must lie inside $0 \pm \delta_G$, where $\delta_G$ is found as in Equation 3.20 from 50 shuffled runs, with a floor of 0.02.

Table 3.21: The checks and the controls.

| Check | What it compares | Features |
|---|---|---|
| W1 hidden-message leak | examples with and without a message, matched on how quiet they are (5 groups) | power level and its spread over 10 µs blocks, also relative to the measured noise floor; busy share; kurtosis; 16-band spectrum shape; DC level; mirror ratio |
| G beyond the gap structure | Equation 3.21 | W1's features plus the gap structure |
| W2a untouched samples | the final stream against recording A, sample by sample, outside B's activity and our messages | none: it must be bit-identical (0 samples differ) |
| W2b around the messages | 0.1 ms windows just before and after a message against windows at least 1 ms from any message, matched on the distance to the nearest drone activity (within ×1.25) | W1's features |
| W3 12-bit grid | examples with and without a message | share of samples off recording A's 12-bit codes and on its empty codes |
| V1 planted leak (control) | W1 and G with a 0.5 dB level lift planted on the examples with a message | must be **caught** |
| V4a visible messages (control) | W1's features on the stream **with** the messages, every message at 20 dB and the channel layers off | must be **found** |
| V4b rounding off (control) | W3's features before the 12-bit rounding | must be **found** |

The controls show that the checks have enough power. A check that finds nothing is only worth something if the same check finds a clue when one is there. The planted lift of 0.5 dB is the size of the largest re-snap miss in A6 (Section 3.5.7).

**Parameters.** Examples are 5 ms long, as in the dataset. The 10 µs blocks (600 samples) and the 0.1 ms W2b windows are short enough to see a single burst edge. The floor of 0.05 on δ means an AUC between 0.45 and 0.55 always counts as chance, a small effect. The classifier settings (150 boosting rounds, learning rate 0.1) and every seed are fixed in the scripts.

### 3.7.3 What the checks found, and what changed because of them

The checks were run four times. Three of the runs failed, and each failure changed the dataset or the checks. Table 3.22 follows the two checks that failed.

Table 3.22: History of the whole-dataset checks.

| Run | Data | W1 | W2b | Verdict |
|---|---|---|---|---|
| v1, 21 Dec | 28 pairs, one message per gap | **0.551** (limit 0.55) | 0.510 | FAIL |
| v2, 24 Dec | 28 pairs, messages placed by time | 0.484 | **0.555** (limit ±0.058) | FAIL |
| v3, 30 Dec | final dataset at 08bc702, 8 parts | 0.458–0.491 | core pairs 0.496; extra test pairs **0.565** (FAIL) and 0.552 | 7 of 8 PASS |
| v3, 31 Dec | final dataset at 620b080, after the W2b fix | 0.466–0.499 | 0.492–0.520 | **8 of 8 PASS** |

**v1: where the messages were placed.** W1 failed by a hair. The diagnosis showed that the background itself added nothing (G = −0.004, interval −0.012 to +0.006). The clue was placement: with one message per gap, examples with more gaps held more messages, and the number of gaps alone predicted the label (AUC 0.645). The fix was to place messages by time with the simulated traffic of Section 3.4 instead of one per gap. In v2, W1 fell to 0.484 and G to −0.008, both passes.

**v2: when the messages started.** Now W2b failed (0.555). The windows next to our messages are recording A's own, untouched samples, as W2a proves, so the classifier was not seeing anything we had added. It was seeing **when** our messages started. 71 % of the windows just before a message came right after a drone burst, against 19 % of the far windows. The cause was a rule in the traffic code: a message that could not go out because a recorded burst was on air was moved to the very start of the next gap, 0.1 ms after the burst ended. A real drone in a swarm cannot see the recorded drone's bursts, so this timing came from our gap rule, not from real radio behaviour.

**v3: the final dataset.** Before the official v3 runs, one rule was changed, and the change is written in the reports. V4a is now judged with every message at 20 dB and the channel layers off, as in v2. A practice run on a test build had shown that the weaker messages of the countryside scenario (median SNR 12.5 dB) made the old V4a fail (0.647), so it was no longer testing whether the checks can see messages. On the first final build, 7 of the 8 parts passed. W2b still failed on the extra test pairs (0.565), which showed that the timing cue of v2 was still there.

**The fix and the rerun.** A new setting, `gap_start`, decides where such a blocked message starts. "first" keeps the old behaviour and is the default. "random" starts the message at a random point of the next gap where it still fits, within its waiting limit, while TDMA slots and CSMA back-off still apply. The final build uses "random". With "first", the traffic is bit-identical to before. With "random", the same number of messages go on air (246 and 325 in the base and base extra test sets), and the median wait from ready to on air is 2.4 ms. The dataset was rebuilt at commit 620b080, and v3 was run again with the same committed rules. All 8 parts passed, and W2b on the extra test pairs fell from 0.565 to 0.499. The fix was made after W2b had failed, and the reports from before it are kept in git. The full results are in Section 6.6.2.

### 3.7.4 Limits

- **A simple model stands in for "a model".** The checks use a gradient-boosted classifier on hand-made features. A network trained on the raw IQ samples could find something these features miss.
- **Pairs share recordings.** The bootstrap uses the pair as its unit, and two pairs can share a recording, so the intervals are somewhat too narrow.
- **Fewer independent tests than it seems.** W1, G, W2b and W3 look at the background and at where the messages sit, which the scenarios do not change. Countryside, city and open field therefore give identical numbers, and the 8 runs on the final dataset are really two tests: one on the core pairs and one on the extra test pairs.
- **Not covered here.** Recording B's own receiver fingerprint inside its bursts, and whether B's scaled noise has the same spectral shape as A's. Member 4's noise-shape test of A1 was inconclusive (Section 3.5.2).

# Level 1 noise: is the fitted noise like the real noise? (Member 4, Task A)

**Decision:** Task A is covered by the held-out check that `scripts/fit_noise_model.py` (PR #18) already runs, reported in [`noise_model/fit_report.md`](noise_model/fit_report.md). No new code. This page states what that check shows, what it cannot show, and the known gaps.

## The question

Level 1 adds "fitted" noise: noise generated from a model of the quiet parts of our recordings. Task A asks whether that generated noise really looks like the real background it was fitted on.

## How the check works

For each recording:

1. Take its quiet stretches: no drone transmitting, at least 2 ms long, trimmed 0.3 ms away from bursts.
2. Cut out other radios' short packets: any 0.06 ms window more than 1 dB above its stretch's median, plus one window on each side.
3. Split the stretches alternately into a **fit half** and a **held-out half**.
4. Fit the model on the fit half only, then compare noise generated from it with the **held-out half**, which the model never saw.

A model **matches** when all of these hold (limits set in PR #18):

| Property | What it means | Limit |
|---|---|---|
| Spectrum | How the noise power is spread over the 60 MHz | mean difference ≤ 1.0 dB |
| Q/I ratio | I/Q imbalance: Q channel weaker or stronger than I | difference ≤ 0.02 |
| I/Q correlation | I/Q phase error | difference ≤ 0.02 |
| Wobble | How much the power drifts between 0.06 ms pieces (median and 90th percentile over stretches) | median within 25 %, 90th percentile within 35 % (or 0.03 / 0.05 absolute for calm noise) |

Kurtosis (how heavy the tails are) is shown but not scored, because the model cannot produce lighter-than-Gaussian tails (see the gaps below).

## Results (4 DroneDetect recordings, 60 MHz)

| Model | Recording | Match | Spectrum diff (dB) | Wobble median, real → generated |
|---|---|---|---|---|
| own | MA1_0010_00 | yes | 0.08 | 0.025 → 0.026 |
| own | MA1_0010_01 | **no** | 0.23 | 0.096 → 0.137 |
| own | MAV_0010_00 | yes | 0.08 | 0.041 → 0.037 |
| own | MAV_0010_01 | yes | 0.08 | 0.041 → 0.039 |
| pooled | all four | **no** | 0.54 – 2.39 | too jumpy for the calm recordings |

Q/I ratio and I/Q correlation are within 0.005 for every own model. Other radios' packets cut out before fitting: 97–113 per recording, 6.9–7.6 % of the quiet time.

**What this means**

- **Each recording needs its own model.** The pooled model fails on all four, so the dataset and the sweeps use per-recording models: each pair's examples draw one of its two recordings' models.
- **Three of four own models match.** The spectrum and I/Q balance are reproduced closely.
- **MA1_0010_01 misses on wobble only.** Its generated noise drifts about 40 % more than its held-out half. It is the jumpiest recording (median wobble 2–4× the others) and its spectrum differs most from the rest. With about 15 stretches per half, the split itself is uncertain. Its model is used by 191 of the 790 scored examples (24 %).

## Extra checks run

- **Stricter packet cut (0.5 dB instead of 1 dB).** All four own models then match, but the cut removes 11–16 % of the quiet time instead of about 7 %. A 0.5 dB limit is within reach of the jumpier recordings' normal power drift, so it may also remove real wobble, and the held-out check cannot see that because both halves are cut the same way. **Not adopted**; the reported models use the 1 dB cut. Whether the stricter cut removes real wobble was not tested.
- **Noise in the message's band.** The messages sit at 0 Hz and are about 4 MHz wide. In that band the fitted spectra are 0.3–3.0 dB *below* their 60 MHz average (−0.34, −3.04, −0.62, −0.99 dB for the four recordings), so at the same SNR a message gets slightly less noise than with white noise.

## Known gaps (also in the data card)

- **Smooth Gaussian vs. coarse real samples.** The real quiet parts span only about 13 ADC steps, which gives them flatter tails (excess kurtosis −0.2 to −0.9; generated ≈ 0).
- **No 0 Hz spike.** The model smooths the receiver's spike at 0 Hz, which is exactly where the messages sit.
- **Step-wise wobble.** The power changes in 0.06 ms steps, not smoothly.
- **No other radios.** Their packets were cut out before fitting. They belong to a later interference level, not to receiver noise.

## What this check cannot show

- **Only our recordings.** 4 recordings, 2 drone models, one environment. The models reproduce *these* backgrounds, not an outdoor receiver's.
- **Held-out means the same recording.** Each model is checked against the other half of its own recording, not against other recordings or other receivers.
- **Not whether a detector trained on fitted noise works on real noise.** That needs real swarm recordings, which we do not have.

## Effect on the results

In the Level 1 sweep, fitted and white noise give the same accuracy from +5 dB up. Below that, fitted noise is harder (on average 3.4 points lower from 0 dB down), even though its message band is slightly quieter. Why is not tested. See [`sweep_report.md`](sweep_report.md).

## Not done (possible later work)

- Checking each model against the *other* recordings (leave-one-recording-out).
- A packet detector that looks at frequency, since packets are narrow and wobble covers the whole band. This would settle MA1_0010_01.
- A sweep with the wobble switched off, to find out why fitted noise is harder at low SNR.
# Level 1 noise sweep: results

Generated 2026-11-21T17:55:55+00:00 by `scripts/plot_noise_sweep.py` from `C:\temp_downloads\swarm_runs\dataset_clean\dataset_final\sweep_awgn`, `C:\temp_downloads\swarm_runs\dataset_clean\dataset_final\sweep_fitted`.

![Noise sweep](noise_sweep.png)

## Set-up

- Clean dataset: 4 recordings, 2 pairs, 790 examples (partial messages excluded), background `zero`, traffic mode `per_gap`, 5.0 ms examples, code `4a2b0fb`.
- Noise added in memory to every example with the pipeline's `add_noise`; the baseline classifier (`validation.py`) is trained on `train` and scored on `test` at the **same** SNR (matched condition).
- SNR: message power (msg_power) / total added noise power over the whole sampled band (fs_hz wide); same definition as swarmrf.noise. Inside the message's own band the SNR is 11.7 dB higher for white noise; the fitted background is not flat, so its in-band SNR depends on where the message sits in the spectrum and is not reported.
- Each SNR point is repeated with 5 noise seeds; the band shows the lowest and highest seed.

## Key numbers

**White noise (AWGN)**
- Clean baseline: balanced accuracy 70.8%, AUC 0.780.
- Halfway point (balanced accuracy down to 60.4%): about **+1.3 dB**, +13.0 dB in-band (between the measured points +5 and +0 dB).
- Chance point (a seed scores 50% or below): **-25 dB** (-13.3 dB in-band).
- The curve is not monotonic: after dropping to 57.9% at 0 dB, accuracy climbs back above that point's highest seed at -5, -10 dB.
- Light noise scores above clean: 73.3% at +20 dB.

**Fitted background model**
- Clean baseline: balanced accuracy 70.8%, AUC 0.780.
- Halfway point (balanced accuracy down to 60.4%): about **+2.3 dB** (between the measured points +5 and +0 dB).
- Chance point (a seed scores 50% or below): **-20 dB**.
- The curve is not monotonic: after dropping to 54.8% at 0 dB, accuracy climbs back above that point's highest seed at -10 dB.
- Light noise scores above clean: 73.0% at +20 dB.

## Results table

**White noise (AWGN)** (clean baseline: balanced accuracy 70.8%, AUC 0.780)

| SNR (dB) | in-band SNR (dB) | seeds | balanced accuracy, mean (min–max) | AUC, mean (min–max) |
|---:|---:|---:|---|---|
| +20 | +31.7 | 5 | 73.3% (73.0%–73.5%) | 0.787 (0.787–0.787) |
| +10 | +21.7 | 5 | 72.0% (71.8%–72.3%) | 0.807 (0.806–0.808) |
| +5 | +16.7 | 5 | 67.4% (67.2%–68.0%) | 0.723 (0.721–0.725) |
| 0 | +11.7 | 5 | 57.9% (57.4%–58.7%) | 0.615 (0.607–0.618) |
| -5 | +6.7 | 5 | 61.9% (61.1%–62.7%) | 0.657 (0.653–0.661) |
| -10 | +1.7 | 5 | 60.7% (59.7%–62.7%) | 0.645 (0.637–0.654) |
| -15 | -3.3 | 5 | 57.3% (55.1%–59.3%) | 0.603 (0.580–0.629) |
| -20 | -8.3 | 5 | 54.6% (54.1%–55.2%) | 0.577 (0.561–0.592) |
| -25 | -13.3 | 5 | 53.7% (49.9%–56.6%) | 0.560 (0.539–0.592) |
| -30 | -18.3 | 5 | 51.4% (49.9%–54.0%) | 0.502 (0.461–0.546) |
| -35 | -23.3 | 5 | 51.1% (46.0%–55.5%) | 0.499 (0.410–0.548) |

**Fitted background model** (clean baseline: balanced accuracy 70.8%, AUC 0.780)

| SNR (dB) | in-band SNR (dB) | seeds | balanced accuracy, mean (min–max) | AUC, mean (min–max) |
|---:|---:|---:|---|---|
| +20 |  | 5 | 73.0% (71.9%–74.2%) | 0.785 (0.784–0.790) |
| +10 |  | 5 | 72.1% (71.7%–72.7%) | 0.803 (0.801–0.804) |
| +5 |  | 5 | 66.8% (66.3%–67.4%) | 0.714 (0.709–0.718) |
| 0 |  | 5 | 54.8% (52.9%–56.5%) | 0.607 (0.596–0.613) |
| -5 |  | 5 | 56.2% (53.0%–59.2%) | 0.601 (0.556–0.644) |
| -10 |  | 5 | 57.3% (54.2%–60.5%) | 0.594 (0.541–0.622) |
| -15 |  | 5 | 53.2% (50.8%–56.1%) | 0.549 (0.537–0.560) |
| -20 |  | 5 | 51.7% (50.0%–55.2%) | 0.553 (0.523–0.568) |
| -25 |  | 5 | 49.9% (48.3%–51.3%) | 0.495 (0.463–0.531) |
| -30 |  | 5 | 49.3% (48.2%–50.4%) | 0.514 (0.480–0.529) |
| -35 |  | 5 | 49.2% (48.4%–49.8%) | 0.493 (0.458–0.525) |

**Shortcut control, White noise (AWGN)** (same examples and labels, messages at power 1e-06; anything above 50% is not from the messages)

| SNR (dB) | main | control, mean (min–max) | message effect (main − control) |
|---:|---:|---|---:|
| clean | 70.8% | 70.1% (not a valid control: exact-zero gaps make even 1e-6 messages visible) | — |
| +20 | 73.3% | 54.8% (54.7%–55.0%) | +18.5 pts |
| +10 | 72.0% | 54.2% (53.5%–54.5%) | +17.8 pts |
| +5 | 67.4% | 54.7% (54.3%–55.3%) | +12.7 pts |
| 0 | 57.9% | 54.5% (54.0%–54.8%) | +3.5 pts |
| -5 | 61.9% | 54.7% (54.2%–55.5%) | +7.3 pts |
| -10 | 60.7% | 54.5% (53.6%–55.0%) | +6.2 pts |
| -15 | 57.3% | 52.9% (50.6%–56.1%) | +4.4 pts |
| -20 | 54.6% | 52.0% (51.3%–52.4%) | +2.6 pts |
| -25 | 53.7% | 53.9% (52.0%–55.7%) | -0.2 pts |
| -30 | 51.4% | 50.1% (48.6%–52.3%) | +1.2 pts |
| -35 | 51.1% | 50.8% (47.2%–53.4%) | +0.3 pts |

Control average over the valid points: 53.4% (highest 54.8%). Verdict: **small residual shortcut**.

**Shortcut control, Fitted background model** (same examples and labels, messages at power 1e-06; anything above 50% is not from the messages)

| SNR (dB) | main | control, mean (min–max) | message effect (main − control) |
|---:|---:|---|---:|
| clean | 70.8% | 70.1% (not a valid control: exact-zero gaps make even 1e-6 messages visible) | — |
| +20 | 73.0% | 55.4% (54.4%–55.9%) | +17.6 pts |
| +10 | 72.1% | 53.9% (53.8%–54.2%) | +18.2 pts |
| +5 | 66.8% | 54.2% (53.5%–55.0%) | +12.5 pts |
| 0 | 54.8% | 53.8% (52.7%–54.9%) | +1.0 pts |
| -5 | 56.2% | 54.1% (52.5%–55.4%) | +2.0 pts |
| -10 | 57.3% | 52.1% (51.4%–53.3%) | +5.3 pts |
| -15 | 53.2% | 52.6% (51.3%–53.8%) | +0.6 pts |
| -20 | 51.7% | 51.6% (50.2%–54.7%) | +0.1 pts |
| -25 | 49.9% | 49.6% (48.1%–50.9%) | +0.4 pts |
| -30 | 49.3% | 49.3% (48.2%–50.4%) | +0.0 pts |
| -35 | 49.2% | 49.4% (48.7%–50.1%) | -0.2 pts |

Control average over the valid points: 52.4% (highest 55.4%). Verdict: **small residual shortcut**.


## Interpretation (DRAFT: for the team to review and edit)

**White noise (AWGN)**

- **Small residual shortcut.** With the messages made invisible, the classifier still averages 53.4% over the noisy points (highest 54.8%), so about 3 points above chance come from something other than the messages, most likely the drone bursts: messages only go into quiet gaps, so the label tracks how much drone traffic an example has. It is below the 55% near-chance line, but consistent across seeds; the dataset fix is to give examples without a message the same gap structure as examples with one. The control's no-noise row (70.1%) is left out: with exact-zero gaps (Level 0) even a 1e-6 message is visible, so it is not a valid control. Adding the lightest noise hides those messages at once.
- **Real message detection** is the gap between the two lines: +18.5 points at +20 dB, shrinking as noise grows; 2 points or less at -25 dB and every lower point, where the messages are effectively not detected.
- The rise after the first drop is **not** caused by the shortcut: the control is flat there. More noise cannot make messages easier to find, so it is a quirk of this baseline's five features. Not investigated further: the baseline is a fixed checking tool, not the product.

**Fitted background model**

- **Small residual shortcut.** With the messages made invisible, the classifier still averages 52.4% over the noisy points (highest 55.4%), so about 2 points above chance come from something other than the messages, most likely the drone bursts: messages only go into quiet gaps, so the label tracks how much drone traffic an example has. It is below the 55% near-chance line, but consistent across seeds; the dataset fix is to give examples without a message the same gap structure as examples with one. The control's no-noise row (70.1%) is left out: with exact-zero gaps (Level 0) even a 1e-6 message is visible, so it is not a valid control. Adding the lightest noise hides those messages at once.
- **Real message detection** is the gap between the two lines: +18.2 points at +10 dB, shrinking as noise grows; 2 points or less at -15 dB and every lower point, where the messages are effectively not detected.
- The rise after the first drop is **not** caused by the shortcut: the control is flat there. More noise cannot make messages easier to find, so it is a quirk of this baseline's five features. Not investigated further: the baseline is a fixed checking tool, not the product.

- The curve reflects **this baseline classifier**, not how detectable the messages are: its five features summarise the whole example (all frequencies, all 5 ms), while the message fills about 4 MHz for about 0.23 ms. A detector that looks at the message's own band, or matches the known preamble, would be expected to do much better.
- **Fitted background model vs White noise (AWGN):** from +5 dB up the two give the same accuracy (within 0.6 points). Below that, it is harder: on average 3.4 points lower from 0 dB down (largest gap -5.8 points at -5 dB). So the noise's shape, not only its power, changes detection when the signal is weak. Why is not tested here.

## Limits

- Error bands cover noise randomness only (different noise seeds), not which recordings were used: the score comes from one held-out split ('test', 2 pairs in total, 4 recordings, 2 drone models). This shows the pipeline works; it is not a benchmark.
- Weak detector: the baseline is a logistic regression on five summary features. The curve describes it, not the limit of detectability.
- Double noise inside bursts: the real drone-to-controller bursts already carry their own recorded noise, so very high SNR is not truly clean.
- The message power is a fixed placeholder (1.0) until the distance level.
- The fitted background model copies the background of **our lab recordings** (its spectrum shape, I/Q imbalance and power wobble; models used: MA1_0010_00, MA1_0010_01, MAV_0010_00, MAV_0010_01). It is realistic for those recordings, not for every outdoor environment: other interference (other Wi-Fi networks, other drones, cellular) is not in it. White noise is kept as the textbook reference. The SNR points are proposals, not verified.
- The control removes the messages' power but keeps everything else; it detects shortcuts that do not need the messages, not every possible artefact.
- Level 0 (no added noise) is not realistic: in exact-zero gaps any energy at all is visible, so the clean numbers overstate how easy detection is.

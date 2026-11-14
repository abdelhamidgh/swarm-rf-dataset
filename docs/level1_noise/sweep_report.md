# Level 1 noise sweep: results

Generated 2026-11-14T16:50:18+00:00 by `scripts/plot_noise_sweep.py` from `C:\temp_downloads\swarm_runs\dataset_clean\dataset_final\sweep_awgn`.

![Noise sweep](noise_sweep.png)

## Set-up

- Clean dataset: 4 recordings, 2 pairs, 790 examples (partial messages excluded), background `zero`, traffic mode `per_gap`, 5.0 ms examples, code `4a2b0fb`.
- Noise added in memory to every example with the pipeline's `add_noise`; the baseline classifier (`validation.py`) is trained on `train` and scored on `test` at the **same** SNR (matched condition).
- SNR: message power (msg_power) / total added noise power over the whole sampled band (fs_hz wide); same definition as swarmrf.noise. Inside the message's own band the SNR is 11.7 dB higher.
- Each SNR point is repeated with 5 noise seeds; the band shows the lowest and highest seed.

## Key numbers

**White noise (AWGN)**
- Clean baseline: balanced accuracy 70.8%, AUC 0.780.
- Halfway point (balanced accuracy down to 60.4%): about **+1.3 dB**, +13.0 dB in-band (between the measured points +5 and +0 dB).
- Chance point (a seed scores 50% or below): **-25 dB** (-13.3 dB in-band).
- The curve is not monotonic: accuracy climbs back above the halfway level at -5, -10 dB.
- Light noise scores above clean: 73.3% at +20 dB.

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

## Interpretation (DRAFT: for the team to review and edit)

- As the added noise grows, the baseline classifier's balanced accuracy falls from the clean level to chance, as expected: noise hides the inserted messages.
- The curve reflects **this baseline classifier**, not how detectable the messages are. At the halfway point the message is still well above the noise inside its own band (see the top axis); a detector that looks only at the message's band, or matches the known preamble, would be expected to do much better. A flat or early drop therefore points to the classifier's five summary features as the limit.
- The rise after the first drop is consistent across noise seeds, so it is not chance. More noise cannot make the messages easier to find; the most likely cause is that some of the baseline's features (for example the share of samples above 3x the median) change behaviour as noise fills the exact-zero gaps. **Not yet verified**: a per-feature sweep would confirm it.
- Light noise scoring slightly above clean fits the same explanation: exact zeros between bursts (Level 0) make some features behave oddly, and a little noise removes that.

## Limits

- Error bands cover noise randomness only (different noise seeds), not which recordings were used: the score comes from one held-out split ('test', 2 pairs in total, 4 recordings, 2 drone models). This shows the pipeline works; it is not a benchmark.
- Weak detector: the baseline is a logistic regression on five summary features. The curve describes it, not the limit of detectability.
- Double noise inside bursts: the real drone-to-controller bursts already carry their own recorded noise, so very high SNR is not truly clean.
- The message power is a fixed placeholder (1.0) until the distance level.
- White noise is a textbook reference; the fitted background model is the realistic case (next PR). Its parts and the SNR points are proposals, not verified.

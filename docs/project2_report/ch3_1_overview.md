<!-- Writer: Abdelhamid Ghannam (M3) · Project 2 draft 1, 29 Dec 2026 (updated from the Project 1 report to the current pipeline) -->

# CHAPTER THREE: PROPOSED RESEARCH METHODOLOGY

This chapter explains how real single-drone recordings are converted into a labelled and validated drone-swarm dataset. Each section describes the problem being addressed, the proposed algorithm, the parameter values and their sources, and the validation method.

## 3.1 Overview of the Methodology

### 3.1.1 Problem

Each source recording contains one drone communicating with its controller \[2\]. To create swarm data, the pipeline must combine two recordings and add drone-to-drone messages at times when they could realistically be transmitted. Every label must remain exact. The inserted messages must also look as though they were captured by the same receiver; otherwise, a model may learn the difference between real and simulated signals instead of learning swarm behaviour (Section 1.2).

### 3.1.2 Pipeline

Figure 3.1 summarises the nine pipeline stages. Steps 1, 2, 4, 6, and 8 create the basic dataset. Steps 3, 5, and 7 make the inserted messages realistic in Phase A (Section 3.5) and add environmental effects in Phase B (Section 3.6). Step 9 validates the complete process (Section 3.7).

![Figure 3.1: Nine-stage pipeline from a raw recording to a validated, labelled example.](figures/fig3_1_pipeline.png){width="5.8in"}

Algorithm 3.1 processes one recording pair as follows:

1.  Load two conditioned recordings, A and B, from different drone models and from the chosen background subset (clean, or one of the Wi-Fi and Bluetooth subsets of B6). Each recording contains complex IQ samples, an activity mask, and metadata.
2.  Find all joint gaps: runs of at least 0.5 ms in which neither activity mask is active.
3.  Build the background. Keep recording A's real samples throughout. Add recording B, scaled to A's noise floor, where only B transmits, and combine both recordings where both drones transmit (A1).
4.  Choose which messages each node sends, who receives them, and when they are sent (Section 3.4).
5.  For each message, generate the bits, modulate them, and pass the signal through the message chain: frequency shift, fading, echoes, receiver imperfections, and loudness adjustment. Then insert the message into a valid gap within the sender's time slot.
6.  Process the complete signal by adding Phase B noise and applying 12-bit quantisation using recording A's code values (A6).
7.  Divide the stream into 5 ms examples and generate each label only from the insertion log.
8.  Repeat the process for every recording pair, then assign complete recordings to the training, validation, and test sets.

### 3.1.3 Design principles

- Labels come from construction, not estimation. The insertion log records the exact first and last sample, message type, sender, and receiver for every inserted message. Labels are calculated from this log, so they can also be recomputed independently (Section 3.4.4).
- Use real data whenever possible. The drone bursts and background noise remain real. Only the drone-to-drone messages are synthetic, and only those messages receive the measured receiver properties because the recorded signals already contain them.
- New stages are disabled by default. A stage has no effect until it is enabled in the configuration. When all new stages are disabled, the output must be bit-for-bit identical to the previous version. This condition is checked on real recordings before every merge.
- Keep the process reproducible. Every random choice uses a seeded random stream derived from the recording-pair name and the configuration seed. Each stage has its own stream, so enabling one stage does not change the random choices made by another.

### 3.1.4 Tools and environment

Table 3.1: Tools used in the methodology.

  ----------------------------------------------------------------------------------------------------
  Tool                 Version              Role
  -------------------- -------------------- ----------------------------------------------------------
  Python               3.14                 Implementation language

  NumPy                2.4                  Complex IQ arrays, random streams, and .npz/.npy storage

  SciPy                1.18                 Filtering, Welch spectra, and statistical tests

  pandas               3.0                  Catalogues, labels, and insertion logs in CSV format

  PyYAML               6.0                  Configuration files

  scikit-learn         1.9                  Baseline classifier and shortcut checks

  Matplotlib           3.11                 Figures

  PyTorch              2.13                 Detection model (Chapter 6)

  pytest               ---                  Automated test suite (1,259 tests)

  Git / GitHub         ---                  Version control and reviewed pull requests
  ----------------------------------------------------------------------------------------------------

The pipeline is implemented as a Python package named swarmrf and includes a command-line interface. A single configuration file, configs/default.yaml, stores every parameter. Each parameter also has a documented source or reason.

### 3.1.5 Data between the steps

Table 3.2: The data passed between the steps.

  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  From → to                Data                                   Contents
  ------------------------ -------------------------------------- ---------------------------------------------------------------------------------------------------------------------------------
  1 → 2                    Conditioned recording                  IQ samples (complex64), activity mask (bool), and metadata: sample rate, centre frequency, drone, condition, and source file

  2 → 3, 4                 Gap list                               Start sample, exclusive end sample, and duration of each joint gap

  measurements → 3, 5, 7   Measurement file (one per recording)   Noise floor, band signals and timing, I/Q imbalance, filter response, and 12-bit code table

  4, 5 → 7                 Insertion log                          For each message: type, sender, receiver, sequence number, first and last sample, power, SNR, frequency shift, and band overlap

  7 → output               Labelled dataset                       One .npy file per example, labels.csv, insertion_log.csv, metadata.json containing all settings, and a data card
  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

### 3.1.6 Validation of the pipeline as a whole

- Before every merge, the real recordings are processed with both the old and new code. When the new settings are disabled, the labels, insertion log, and all IQ files must be identical.
- A separate audit script replays every pair of a built dataset and checks that the saved IQ, labels and insertion log come out identical; for the plain configuration it also recalculates the gaps, insertions and labels with independent code (Member 4's audit).
- A self-check runner runs the checks of every Phase A and Phase B step and reports PASS, FAIL or BLOCKED for each (Member 4).
- Each stage produces its own validation report, described in Sections 3.5--3.7. A second team member repeats every check.

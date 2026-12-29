<!-- Writer: Abdelhamid Ghannam (M3) · Project 2 draft 1, 29 Dec 2026 (updated from the Project 1 report to the current pipeline) -->

# CHAPTER ONE: INTRODUCTION

## 1.1 Motivation

Small unmanned aerial vehicles, commonly called drones, are increasingly used in groups known as swarms. These swarms support tasks such as search and rescue, mapping, delivery, and military operations. To work together, the drones exchange short radio messages about their identity, location, assigned tasks, and possible collisions. Detecting these messages from the ground can help distinguish a drone swarm from a single drone and improve airspace security.

Radio-frequency (RF) detection is useful because it can operate at night, through smoke, and beyond direct line of sight. Modern RF detectors often use machine-learning models trained on recorded in-phase and quadrature (IQ) samples. The quality of these models depends on the quality of their training data, which must include many labelled examples of the situations the models are expected to recognise.

## 1.2 Problem Statement

No public RF dataset currently provides labelled drone-to-drone messages from a drone swarm. Existing datasets, including DroneRF \[1\] and DroneDetect \[2\], record one drone at a time while it communicates with its controller. They do not include communication between drones, so models trained on them cannot learn the RF patterns of swarm traffic.

Recording a real drone swarm is not practical for this student project. It would require several drones flying at the same time, a radio system that captures their traffic, flight permission, and a reliable way to identify every message transmitted at each moment. All of these requirements are costly, and producing accurate labels is especially difficult.

A simulated dataset offers a practical alternative, but it must be realistic. A machine-learning model can use any difference it finds between classes, including artificial differences created during data generation. This problem is known as shortcut learning \[3\]. The first version of the dataset revealed three shortcuts:

1.  Perfect silence. The quiet periods between drone bursts were set to exactly zero. As a result, even a message with a power of 10\^-6 was easy to identify because any non-zero sample revealed its presence.
2.  Unrealistically perfect messages. Because the messages were created in software, they did not include the small imperfections added by a real receiver, such as frequency offset, I/Q imbalance, filter response, and 12-bit quantisation. With ordinary rounding, about 6 % of the simulated message values fell on 12-bit codes that the real receiver never produced.
3.  A side clue. Messages can only be inserted while both drones are silent, so examples containing a message have less drone activity. Even when the messages were made invisible, a simple classifier scored about 53 % instead of the 50 % expected by chance, showing that it could use this clue alone.

This project therefore addresses the following problem: how can a labelled RF dataset of drone-swarm traffic be built from real single-drone recordings, while making inserted messages look as though they were captured by the same receiver? The project also needs a clear, step-by-step method for validating the result.

The project is guided by four research questions:

- RQ1. How can two real single-drone recordings be combined with realistic drone-to-drone traffic while keeping the labels correct by construction? (Sections 3.2--3.4)
- RQ2. Which features of the real receiver and background must the inserted messages reproduce, and how can these features be measured from the recordings? (Section 3.5)
- RQ3. How can environmental effects, including distance, blockage, reflections, interference, and packet loss, be added to create realistic scenarios? (Section 3.6)
- RQ4. How can each stage be validated, and how can artificial shortcuts be detected before a model learns them? (Section 3.7)
- RQ5. How well can a detection model find drone-to-drone messages in the resulting dataset, and how does this depend on the SNR and the environment? (Chapter 6)

## 1.3 Aim and Objectives

Aim: To build and validate a simulated drone-swarm RF dataset from real DroneDetect recordings. Every inserted drone-to-drone message will be labelled and made to resemble a message captured by the same receiver.

**Objectives:**

1.  Prepare the DroneDetect recordings, identify when each drone transmits using activity masks, and locate the gaps in which both drones are silent.
2.  Design a small swarm protocol, including message types, framing, modulation, and traffic rules, using MAVLink \[4\], PX4 \[5\], and the RFC 5148 standard for jitter in ad hoc networks \[6\].
3.  Insert messages only when both drones are silent and only during the sender's time slot. Generate every label directly from the insertion log.
4.  Preserve the real recording background and apply the measured receiver properties to the inserted messages (Phase A).
5.  Add environmental effects using published models and measurements (Phase B).
6.  Validate every stage using known truth, held-out real data, real-versus-real margins, negative controls, and ablation tests. A second team member will repeat every check.
7.  Build the final dataset with one command and train and evaluate a detection model on it, split by recording so that no recording is seen in training and testing.

## 1.4 Project Scope

The project covers the 2.4 GHz band recorded by DroneDetect at 60 MS/s, with a 28 MHz bandwidth and a centre frequency of 2.4375 GHz \[2\]. It uses six drone types in flight and combines two drones in each example, with an optional ground station. The simulated protocol includes five message types: beacon, position report, task assignment, collision warning, and acknowledgement. Phase A uses clean recordings. Phase B adds environmental layers (distance, shadowing, fading, echoes, extra noise and packet loss) and can use the Wi-Fi and Bluetooth recordings as crowded-radio backgrounds. The project validates the dataset itself and trains a detection model on it.

The project does not include new over-the-air drone recordings, decoding proprietary drone links, or swarms with more than two drones. Larger swarms are planned for later work.

## 1.5 Software and Hardware Requirements

Software: Python 3 with NumPy, SciPy, pandas, PyYAML, scikit-learn, Matplotlib and PyTorch; pytest for automated testing; and Git with GitHub for version control and code review through a branch, pull request, review, and merge workflow.

Hardware: A laptop with at least 16 GB of RAM and about 170 GB of free storage. One recording pair requires about 8 GB of RAM while it is built. The storage holds the raw recordings (about 1 GB each), the conditioned files, four dataset versions of about 23 GB each, and a temporary copy for the audit replay. No GPU and no radio hardware are required: all signals come from the public DroneDetect recordings.

## 1.6 Project Limitations

- The dataset is simulated. The drone signals are real, but the swarm behaviour and drone-to-drone messages are not. The results apply only to this receiver and the stated parameter ranges.
- DroneDetect does not publish the receiver gain, distance to the drones, or recording location \[2\]. Therefore, the project cannot calibrate absolute power levels.
- The final dataset uses 24 clean flight recordings of six drone types and one flight mode (12 measured in Phase A and 12 new ones); six further recordings are excluded because they are clipped, contain a receiver gain step, or are byte copies (Section 3.2).
- The environmental values used in Phase B come from standards (3GPP, ITU-R, ETSI) and from measurements made at other sites and frequencies (2.4–5.3 GHz). Only quantities that carry over between frequencies, such as path-loss slopes and shadowing spreads, are transferred to 2.44 GHz.
- The Phase B channel is line-of-sight only, the drones hold one position per recording pair, and packet loss assumes ideal synchronisation at the receiving drone (Section 3.6).
- About 6 % of the 5 ms examples contain a message, because the traffic follows realistic message rates (about 13 messages per second). The detection model must handle this imbalance (Chapter 6).
- The protocol was designed for this project and does not reproduce a commercial swarm system.

## 1.7 Expected Project Outputs

1.  An open and reproducible pipeline, named swarmrf, that builds and validates the final dataset from DroneDetect recordings with one command (scripts/build_final.py).
2.  A labelled dataset of 5 ms IQ examples. Each example records whether a drone-to-drone message is present, along with its type, sender, receiver, SNR, overlap with a band signal, and scenario.
3.  A validation report for each stage, a data card, and measurement files for every recording.
4.  Ready-to-use scenario presets: open_field, countryside and city.
5.  A detection model trained on the dataset, with its results per SNR and per scenario.

## 1.8 Project Schedule

Table 1.1: Project schedule.

  --------------------------------------------------------------------------------------------------------------------------------
  Period                         Work
  ------------------------------ -------------------------------------------------------------------------------------------------
  Sep--Oct 2026                  Pipeline framework; conditioning, overlay, and gap detection; clean message insertion (Level 0)

  Nov 2026                       Swarm protocol; traffic rules; first noise level (Level 1)

  11--19 Dec 2026                Phase A: validated realistic base using real backgrounds and measured receiver properties

  20--26 Dec 2026                Phase B: environmental effects and scenarios; Project 1 report

  27--31 Dec 2026                Pipeline completed (all layers merged); one-command build; test builds on Wi-Fi and Bluetooth recordings

  Jan 2027                       Final dataset (24 clean recordings, four versions) and its validation

  Feb--Apr 2027 (Project 2)      Detection model: training, evaluation, robustness tests; Project 2 report
  --------------------------------------------------------------------------------------------------------------------------------

## 1.9 Report Outline

Chapter 2 reviews existing drone RF datasets, drone and swarm communication, and methods for validating synthetic RF data, and identifies the research gap. Chapter 3 explains the methodology: for each stage, the problem, the algorithm, the parameter sources and the validation method. Chapter 4 describes the system design. Chapter 5 describes the implementation of the pipeline and of the final build. Chapter 6 presents the experimental results: the validation results of each stage, the test builds, the final dataset and the detection model. Chapter 7 gives the conclusions and future work.

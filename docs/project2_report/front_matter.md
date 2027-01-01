<!-- Writer: Abdelhamid Ghannam (M3, compiles) · Project 2 draft 1, 29 Dec 2026 -->
<!-- The cover page, title page, table of contents and the lists of tables and figures are made by
     build_report.py (cover/title values at the top of that file). Numbers here come from the gate reports. -->

# ABSTRACT

Drone swarms coordinate through short drone-to-drone radio messages, and detecting these messages from the ground could tell a swarm apart from a single drone. Machine-learning detectors need labelled radio-frequency (RF) data for this, but no public dataset contains labelled drone-to-drone traffic, and recording real swarms with exact labels is costly. This project builds a simulated swarm dataset from real single-drone recordings of the public DroneDetect dataset. Two recordings of different drone models are combined, drone-to-drone messages of a small swarm protocol are inserted only where both drones are silent, following traffic rules taken from real drone software, and every label is computed from the insertion log. A simulated dataset is useful only if a detector cannot tell the inserted messages apart from real signals by an artefact of the generation, so every step is designed and checked to remove such shortcuts. Phase A keeps the real background of the recordings and gives every message the properties measured from the same receiver: its noise floor, frequency offset, I/Q imbalance, filter shape and 12-bit rounding. Phase B adds the environment: distance (3GPP aerial and two-ray models), shadowing, fading, echoes, Wi-Fi and Bluetooth backgrounds, and packet loss computed exactly for the project's own receiver. Every step is validated by one protocol (known truth, held-out real data, real-versus-real margins, negative controls and ablation), with pass rules written before each run and every check repeated by a second team member. The labels are recomputed independently with no difference, 100 % of messages reach their target loudness within 0.5 dB on held-out real data, the distance layer is measured back within 1 dB for 99.8 % of messages, and the packet-loss formula matches the real decoder in all tested cases. The complete pipeline builds and validates the final dataset with one command; in test builds a simple detector finds the messages only slightly above chance on Wi-Fi backgrounds and at chance on Bluetooth backgrounds, so the task is learnable but not trivial. [Detection model result on the final dataset, with its size.]

# ACKNOWLEDGEMENTS

We thank our supervisor, [Supervisor name], for the guidance and the clear rules that shaped this project, and the King Abdullah II School of Information Technology at the University of Jordan. We also thank C. J. Swinney and J. C. Woods for publishing the DroneDetect dataset, without which this work would not be possible.

# LIST OF ABBREVIATIONS

| Abbreviation | Meaning |
|---|---|
| 3GPP | 3rd Generation Partnership Project |
| A2A | Air-to-air (drone-to-drone) |
| A2G | Air-to-ground |
| ACK | Acknowledgement |
| AUC | Area under the ROC curve |
| AV | Aerial vehicle (3GPP channel models) |
| BER | Bit error rate |
| CNN | Convolutional neural network |
| CRC | Cyclic redundancy check |
| CSMA | Carrier-sense multiple access |
| e.i.r.p. | Equivalent isotropically radiated power |
| ETSI | European Telecommunications Standards Institute |
| GCS | Ground control station |
| IQ | In-phase and quadrature (complex baseband samples) |
| ITU-R | International Telecommunication Union, Radiocommunication Sector |
| KS | Kolmogorov–Smirnov (test) |
| LOS | Line of sight |
| MAVLink | Micro Air Vehicle Link (drone message protocol) |
| MS/s | Million samples per second |
| NF | Noise figure |
| PER | Packet error rate |
| PR AUC | Area under the precision–recall curve |
| QPSK | Quadrature phase-shift keying |
| RF | Radio frequency |
| RMa / UMa | Rural macro / urban macro (3GPP scenarios) |
| ROC | Receiver operating characteristic |
| RQ | Research question |
| RRC | Root-raised cosine (pulse shape) |
| SHA-256 | Secure Hash Algorithm, 256-bit (file fingerprint) |
| SINR | Signal-to-interference-plus-noise ratio |
| SNR | Signal-to-noise ratio |
| TDMA | Time-division multiple access |
| UAV | Unmanned aerial vehicle |
| V1–V5 | The five validation checks of the protocol (Section 3.7) |

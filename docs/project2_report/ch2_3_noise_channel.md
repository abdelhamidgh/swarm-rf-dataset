<!-- Writer: (M1) · Reviewer: (M4) · Draft 2, 1 Jan 2027 (updated from the Project 1 Section 2.3) -->
<!-- References: [1] DroneRF, [2] DroneDetect, [9] 3GPP TR 36.777, [24] Moraitis, [25] Ceia, [26] Xu (references.md). Our own measured values come from the A0 measurement files (Section 3.5.1). -->
<!-- Numbering: Equations 2.1-2.2 are placeholders; set them when the report is compiled. -->

## 2.3 Receiver Noise, Channel Models and Validation of Synthetic RF Data

Our dataset is built in a simple way. We take real drone recordings and place simulated drone-to-drone messages in the quiet gaps between their bursts. The hard part is making sure the result is honest. If the simulated messages differ from the recording in some small way, a model trained on the data may learn that difference instead of learning to find the messages. This section covers the background we needed to avoid that: what a real receiver adds to every recording, how the radio link between two drones is usually modelled, and how simulated data can be checked against real data.

### 2.3.1 Real Recordings and Receiver Noise

Most public RF drone datasets are made the same way: a software-defined radio records the signals between a drone and its controller. DroneDetect [2], the dataset we build on, was recorded with a Nuand bladeRF at 60 MS/s around 2.4 GHz. It covers several drones in several flight modes, with and without Wi-Fi and Bluetooth nearby. DroneRF [1] used two NI USRP-2943R receivers, each covering 40 MHz of the 2.4 GHz band, and holds 227 segments from three drones, plus background recordings with no drone present. Both datasets are useful for detecting and identifying drones, but neither contains messages sent from one drone to another. That is the gap our dataset fills.

A recording is never just the signal. Even when nothing is transmitting, the receiver's own electronics add noise. Over a bandwidth $B$, its power is roughly

$$N_{\mathrm{dBm}} = -174 + 10\log_{10}(B) + NF \qquad (2.1)$$

where $B$ is in hertz and $NF$ is the receiver's noise figure in decibels. The noise figure changes from one receiver to another and is not given for the DroneDetect recordings. So we do not assume a value: we measure the noise floor directly from the recordings (Section 3.5.1).

The receiver leaves other marks as well. A receiver like the bladeRF splits the signal into an in-phase (I) and a quadrature (Q) part, and the two never match exactly in gain or phase. This leaves a faint mirror image of every signal at the opposite frequency. The receiver also leaks a small constant offset, which shows up as a spike at 0 Hz, and its filters make the noise slightly stronger at some frequencies than at others. On top of that, the bladeRF stores 12-bit samples, so every recorded value lies on a fixed grid of steps. In the DroneDetect recordings we measured a gain mismatch of about 0.1 %, a phase error of about one degree, and a filter shape that varies by up to 2 dB across the band.

These marks are small, but they matter. A message made in software is perfectly clean, sits between the grid steps and has none of them. A model could learn to spot the missing marks instead of the message itself. That is why we measure the receiver first and give every message we add the same marks (Section 3.5).

### 2.3.2 Channel Models for Drone Links

A message between two drones does not arrive at the strength it was sent. It weakens with distance, it changes from one link to another with what is around the drones, and it can arrive over more than one path. Channel models describe these effects statistically, usually at three scales.

The largest scale is path loss. Together with shadowing, it sets how the signal strength changes over the distance between the two radios. Moraitis et al. point out that getting it wrong leads to wrong estimates of range and interference in any simulation built on it [24]. The most common form is the log-distance model

$$PL(d) = PL(d_0) + 10\, n \log_{10}\!\left(\frac{d}{d_0}\right) + X_\sigma \qquad (2.2)$$

where $d$ is the distance, $d_0$ a reference distance (1 m in our case), $n$ the path-loss exponent and $X_\sigma$ the shadowing term. In free space $n = 2$, and a larger value means the signal fades faster.

The second scale is shadowing: the slow change in power caused by obstacles or by the drone's own body. It is usually modelled as a normal random value in decibels with a spread $\sigma$. Shadowing also changes slowly as a drone moves, so two messages sent a moment apart over the same link should see almost the same value.

The smallest scale is multipath. When there is a clear line of sight, the direct path is much stronger than the reflections, and the signal's amplitude follows a Rician distribution. Its K-factor says how much stronger the direct path is. The reflections arrive slightly late, but between drones in open air the delays are only nanoseconds, well inside one sample at our sample rate.

For all three scales we take our values from one source, the 3GPP study on aerial vehicles, TR 36.777 [9]. It gives path-loss and shadowing formulas that depend on the drone's height for rural and urban areas, plus K-factors and delay spreads for aerial links. Our countryside and city scenarios use these values directly (Section 3.6). The study was written for links between a drone and the ground, though, and that is true of most of the field. Moraitis et al. note that measurement campaigns and general models for links between two drones are still few [24]. Because of this, we keep our channel layers simple and separate: path loss, shadowing, fading and echoes can each be switched on or off, and each is checked on its own (Section 3.6).

### 2.3.3 Simulated Swarms and Validating Synthetic RF Data

Simulation is where much of the drone-swarm research stops. Ceia et al. reviewed 146 drone-swarm studies published between 2021 and 2025. They found that most were tested only in simulation, and fewer than one in five went as far as real hardware [25]. Our dataset sits between the two: the recordings are real, but the messages are simulated. So the important question is whether a model can tell the two apart for the wrong reasons.

The simulated messages also need realistic timing. In a real swarm, messages do not appear at random; they follow the rules of a medium-access protocol. Xu et al. show that plain CSMA, where a radio listens first and sends when the channel is free, struggles when robot traffic gets heavy. Their hybrid of TDMA (fixed time slots) and CSMA cut missed deadlines by 93 % compared with CSMA alone [26]. Our simulated traffic follows the same idea: timers, events and TDMA slots decide when each drone sends (Section 3.4).

The most direct way to check simulated data is to try to tell it apart from real data. We train a classifier to separate two groups, for example parts of a recording with a hidden message and parts without one, and measure how well it does with the area under the ROC curve (AUC). An AUC of 0.5 means it does no better than guessing, so the simulated parts do not stand out. If it scores clearly higher, the classifier has found a difference we need to fix.

A classifier that finds nothing is not proof on its own, because it may simply be too weak. So we add three simpler checks:

- **Known truth:** before trusting a measurement on real data, we run it on made-up data where we already know the answer.
- **A margin from real data:** two real recordings of the same drone are never identical, so the difference between them tells us how close a simulated result needs to be.
- **A negative control:** we plant a deliberate flaw and make sure the check catches it. If a planted flaw gets through, the check is too weak to trust.

We also write the pass rules down before running each check, so that a result cannot be adjusted after we see it (Section 3.7).

### 2.3.4 Summary

Real datasets such as DroneDetect [2] and DroneRF [1] carry the fingerprint of the receiver that recorded them, but they contain no drone-to-drone messages. Channel models describe how a signal weakens and changes between drones, and 3GPP gives usable values for aerial links [9], but links between two drones are still not well studied [24]. Most swarm work never leaves simulation [25], and swarm messages follow protocol timing that a dataset should copy [26]. Chapter 3 shows how we handle each point: we measure the receiver and copy its marks onto every message (Section 3.5), add the channel effects as separate layers (Section 3.6), and check the finished dataset against the real recordings (Section 3.7).

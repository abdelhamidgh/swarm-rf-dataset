<!-- Writer: (M1) · For Member 3's Chapter 7 (everyone sends 3 lines on their limits) · 1 Jan 2027 -->

**Limits of Member 1's parts (for Chapter 7).**

1. The shortcut checks use one classifier (gradient boosting) on hand-made features. They found no shortcut in any part of the final dataset and caught a planted 0.5 dB leak almost every time, but a stronger model working on the raw samples could still find a cue these features miss.
2. All receiver measurements come from one receiver (the bladeRF of DroneDetect), from 12 core recordings of 2 s each in one flight mode. One recording (AIR_0010_00) carries a borrowed, not a measured, mirror, and the held-out check of the receiver flaws covers 5 of the 6 drones.
3. The Wi-Fi and Bluetooth backgrounds (B6) are measured but not in the final dataset, and their gate has not been run. The activity mask cannot tell interference from the drone, so the measured interference numbers are lower bounds.

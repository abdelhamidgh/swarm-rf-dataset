<!-- Writer: (M4) · Reviewer: (M2) · 1 Jan 2027 -->
<!-- Sources: docs/FINAL_DATASET_PLAN.md; docs/validation/B6_data_preparation.md and B6 evidence; repository revisions in references.md. Table and equation numbers are provisional until compilation. -->
## 3.2 Dataset Collection and Pre-processing

### 3.2.1 Problem and Source Data

The dataset generation process requires measured radio frequency (RF) recordings that can be combined to represent activity from multiple drones. This stage prepares the sample format and power scale, detects activity and identifies joint gaps for the subsequent message generation and scheduling stages.

DroneDetect V2 provides measured RF recordings of seven drone models under four interference conditions [30], [2]. Our project uses recordings from six of these models across all four conditions: CLEAN, BLUE (Bluetooth), WIFI (Wi-Fi) and BOTH (Wi-Fi and Bluetooth). CLEAN denotes the condition without deliberately introduced Wi-Fi or Bluetooth interference; it does not imply that the recording is free from background noise. The selected recordings correspond to flying drones.

The Phase B selection retains the 12 CLEAN recordings from Phase A and adds 36 recordings from the remaining conditions, with two recordings per drone identifier in each condition. Table 3.1 gives the selection used in the project. Identical run numbers across conditions identify the selected files, but do not establish that the recordings were collected as synchronized or experimentally matched pairs.

Table 3.1: Selected DroneDetect recordings for B6 data preparation

| **Drone code** | **Flying folder** | **Run IDs** | **CLEAN** | **BLUE** | **WIFI** | **BOTH** |
| ---------- | ------------- | ------------ | ---------- | ---------- | ---------- | ---------- |
| AIR | AIR_FY | 00, 01 | 2 | 2 | 2 | 2 |
| DIS | DIS_FY | 00, 01 | 2 | 2 | 2 | 2 |
| INS | INS_FY | 02, 03 | 2 | 2 | 2 | 2 |
| MA1 | MP1_FY | 00, 01 | 2 | 2 | 2 | 2 |
| MAV | MP2_FY | 00, 01 | 2 | 2 | 2 | 2 |
| MIN | MIN_FY | 00, 01 | 2 | 2 | 2 | 2 |
| Total | --- | --- | 12 | 12 | 12 | 12 |

For the final dataset build, 12 additional CLEAN recordings were selected to form a separate extra test set. These recordings are paired only with each other and are not used for model training. Therefore, the CLEAN subset consists of 24 recordings, while the B6 catalogue contains the original 12 CLEAN recordings used for training, validation and testing and 36 interference recordings.

The files are stored as interleaved 32-bit floating-point in-phase and quadrature (I/Q) values, using eight bytes per complex sample. The project configuration specifies a sampling frequency of 60 MS/s and a centre frequency of 2.4375 GHz. The selected B6 raw files contain between 120,000,000 and 120,008,191 complex samples, corresponding to approximately two seconds per recording at the configured sampling frequency.

Before the final dataset build, the raw recordings were examined according to the data selection criteria. Recordings affected by signal clipping, sudden changes in receiver gain, or durations shorter than two seconds were excluded. SHA-256 hashes were also used to identify and exclude duplicate files while retaining the original recordings. Table 3.2 lists the excluded recordings and the reasons for their exclusion.

Table 3.2: Excluded DroneDetect recordings

| **Recording** | **Reason for exclusion** |
| ------------------------------------ | ------------------------------------ |
| AIR_0010_04 | Signal clipping |
| DIS_0010_02 | Signal clipping |
| DIS_0010_04 | Signal clipping |
| DIS_0010_03 | Receiver gain step |
| INS_0010_00 | Recording shorter than 2 seconds |
| INS_0010_01 | Recording shorter than 2 seconds |
| Additional copies of INS_0010_02 and INS_0010_03 | Duplicate files |

### 3.2.2 Pre-processing Algorithm

Each selected recording is converted into a complex-valued signal, conditioned and accompanied by a Boolean activity mask. The conditioned recordings are stored separately before being selected for combination. The inputs to the procedure are the raw I/Q files, their associated metadata and the configuration parameters. The outputs are conditioned signals, activity masks, recording metadata and a catalogue containing the information required for the subsequent generation stages.

**1. Read and condition the recording.** Read the interleaved I/Q values and interpret consecutive pairs as complex samples. The mean is removed and the signal is divided by the square root of its variance, as expressed in Equation (3.1).

$$z[n] = \frac{x[n]-\mu}{\sqrt{v}} \qquad (3.1)$$

Here, x\[n\] is the original complex sample, μ is the mean of the recording, v is its mean squared magnitude deviation from μ, and z\[n\] is the conditioned sample. This operation assumes non-zero variance. It removes the mean and normalizes the recording to approximately unit variance. It does not remove interference or separate the signals of different transmitters.

**2. Construct the activity mask.** Calculate the instantaneous power of the conditioned signal and smooth it using a moving average over W samples, as shown in Equation (3.2).

$$P[n] = |z[n]|^2,\qquad E[n] = \mathrm{MA}_W(P)[n] \qquad (3.2)$$

The window length W is the configured duration in samples, rounded down to an integer of at least one. MA denotes the moving average over that window. An initial Boolean mask b\[n\] is set to one when the smoothed power E\[n\] exceeds k times its median. Smoothing this initial mask with the same window and applying a second threshold produces the final mask m\[n\], as shown in Equation (3.3).

$$\begin{aligned} b[n] &= 1\{E[n]>k\,\mathrm{med}(E)\},\\ m[n] &= 1\{\mathrm{MA}_W(b)[n]>0.5\} \end{aligned} \qquad (3.3)$$

The notation 1{condition} returns one when the condition is true and zero otherwise. A value of one marks an active sample, whereas zero indicates a sample not identified as active by the detector. Since the mask is based on energy rather than decoded transmissions, Wi-Fi or Bluetooth activity may also be marked as active. The mask therefore does not identify individual transmitters or establish that unmarked intervals are physically silent.

**3. Store the conditioned recordings.** Save each complex64 signal and its Boolean mask in an NPZ file together with the sampling frequency, centre frequency, drone identifier, condition and source filename. Record the conditioned file location, duration and activity fraction in the catalogue. The Phase B preparation procedure produces a catalogue of 36 new interference recordings and a combined catalogue of 48 recordings, including the existing CLEAN entries.

**4. Select and overlay recordings.** The B6 integration change adds optional filtering by one of the four recording conditions; leaving the selection empty retains the full catalogue. Assign complete recordings to the training, validation or testing partition before selecting any pairs. Pair recordings within the same partition and, by default, select different drone models. Compatible recordings must have the same sampling and centre frequencies in their metadata. Truncate the signals and masks to the shorter length N and align them by sample index. The zero-background overlay is then calculated using Equation (3.4).

$$y_0[n] = m_A[n]z_A[n]+m_B[n]z_B[n],\qquad 0\leq n<N \qquad (3.4)$$

The subscripts A and B refer to the two selected recordings. When only one mask is active, the corresponding signal is retained; when both are active, the two complex signals are added. When neither is active, this baseline is zero. Unlike the strict time-division overlay used previously, the Phase B batch generation procedure permits simultaneous activity. This creates a controlled sample-level mixture of independently recorded signals rather than a measured simultaneous multi-drone capture. For the final dataset build, the one-real background mode is used to retain measured RF background in the joint gaps, as described in Section 3.5.

**5. Identify joint gaps.** Calculate a Boolean sequence q\[n\] that is true only when neither recording is marked active, as shown in Equation (3.5).

$$q[n] = \neg(m_A[n]\vee m_B[n]) \qquad (3.5)$$

Locate the transitions in q\[n\] to obtain maximal contiguous intervals \[s, e), where s is the first quiet sample and e is the first sample after the interval. Padding the sequence with false values allows intervals at either recording boundary to be detected. Retain an interval only if its length meets the configured minimum. Its duration in seconds is given by Equation (3.6).

$$d = \frac{e-s}{f_s} \qquad (3.6)$$

These intervals are supplied to the message scheduling stage. A gap represents inactivity according to both masks, not the absence of all RF energy in the original recordings. The zero-background overlay and the gap list are produced before message insertion.

### 3.2.3 Parameters

Table 3.3 lists the main parameters used by the pre-processing and batch assembly procedures. These values come from the project configuration or the corresponding implementation. They are implementation settings rather than empirically optimized thresholds. In particular, the minimum gap is a lower bound for a candidate interval; the scheduling stage may impose additional constraints.

Table 3.3: Pre-processing and assembly parameters

| **Parameter** | **Value** | **Source and purpose** |
| ------------------- | ------------------- | ---------------------------------- |
| Sampling frequency (fs) | 60 MS/s | Project configuration; sample-to-time conversion. |
| Centre frequency (fc) | 2.4375 GHz | Project configuration; frequency metadata compatibility. |
| Activity window | 0.2 ms (12,000 samples) | Default configuration; moving average and mask smoothing. |
| Power threshold multiplier (k) | 5 | Default configuration; relative to median smoothed power. |
| Mask smoothing threshold | 0.5 (strictly greater) | Activity mask implementation; retain locally active regions. |
| Minimum joint gap | 0.5 ms (30,000 samples) | Default configuration; reject shorter candidate intervals. |
| Split ratios and seed | 60% / 20% / 20%; seed 7 | Default batch configuration; recording-level partitioning. Actual counts depend on corpus size. |
| Final build seed | 20261229 | Final dataset build configuration. |
| Pair selection | Different drone models by default | Batch implementation; same-model pairs are configurable. |

Partitioning by recording before constructing mixtures prevents samples derived from the same input recording from crossing the partitions within a batch. This is not a guarantee that drone models are exclusive to a partition or that separate runs across interference conditions are independent.

### 3.2.4 Validation

The data preparation procedure records source provenance and checks the produced signals against the expected format. The Phase B preparation evidence contains 48 distinct raw-file SHA-256 hashes and records matching file sizes and archive-entry hashes for all 48 selected recordings. These checks establish consistency with the documented local archives, rather than independently authenticating the dataset publisher or its labels.

The 36 newly conditioned interference recordings passed all 504 recorded historical integrity checks (14 per recording), including signal and mask lengths, data types, finite sample values, normalization tolerances and metadata consistency. The reference integrity and deterministic replay checks also passed for all 36 recordings, with replayed arrays matching the stored reference arrays in shape, data type and element values. These results establish data integrity and reproducibility for the prepared recordings. The computational environment and software version were recorded to support reproducibility. The independent verification results are presented in Section 6.3.6.

The batch implementation also contains unit tests for overlay addition, joint gap detection, minimum gap length, boundary cases and recording-level partitioning. For example, if the active intervals in A are \[0, 3) and \[10, 12) ms and those in B are \[2, 5) and \[15, 16) ms within a 20 ms recording, the expected joint gaps are \[5, 10), \[12, 15) and \[16, 20) ms. This known-mask test checks that gaps are identified only where neither mask is active.

The B6 data preparation procedure was integrated into Phase B. Independent verification confirmed matching file sizes and SHA-256 hashes for 21 recordings, while a separate run reproduced the conditioning integrity results for all 36 interference recordings. B6 interference recordings were prepared for interference experiments but were not included in the final CLEAN dataset; the B6 scientific gate remained incomplete. Validation and acceptance criteria are discussed in Sections 3.6 and 3.7.

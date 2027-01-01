<!-- Writer: Abdelhamid Ghannam (M3) · Reviewer: Mohammad Maali (M1) · Draft 2, 22 Dec 2026 (wording from Project1_Report_v2.docx) -->

## 3.4 Traffic Rules, Message Insertion and Labels

This section answers RQ1 by explaining where and when drone-to-drone messages are inserted and how their labels are generated. Section 3.3 describes the message bits and modulation.

### 3.4.1 Problem

Messages must not overlap recorded drone bursts. Their timing must also resemble real swarm communication: drones report their state at fixed rates, respond to events, wait for access to the channel, and resend commands that are not acknowledged. Unrealistic timing could become another shortcut for a model. Incorrect labels would also affect every model trained on the dataset.

### 3.4.2 Where a message may go: gaps and time slots

Algorithm 3.2 identifies valid insertion locations:

1.  A joint gap is a continuous run of at least min_gap_ms = 0.5 ms in which neither drone's activity mask is active.
2.  Remove a 0.1 ms margin from both ends of each gap so that inserted messages do not touch recorded bursts.
3.  Divide time into TDMA slots of slot_ms = 2 ms. The nodes own the slots in turn: drone 1, drone 2, and, when present, ground station id 255. Slot k belongs to node k mod (number of nodes).
4.  A message containing L samples may start at sample s only when \[s, s + L) fits completely within both a shortened gap and one of the sender's slots.

Message length is calculated from the number of bits. With QPSK at 2 bits per symbol and sps = 20 samples per symbol:

$$L = \left\lceil \frac{n_{\mathrm{bits}}}{2} \right\rceil \cdot \mathrm{sps} \qquad (3.2)$$

At 60 MS/s, this produces messages from 0.20 ms for a beacon to 0.26 ms for a task assignment (Table 3.3, Section 3.3).

TDMA applies only to the inserted messages. The recorded drone bursts remain unchanged and may overlap, following the supervisor's requirement that the source recordings must not be altered.

### 3.4.3 When a message is sent: two traffic modes

Mode 1: one message per gap (per_gap, the reference mode). For each gap, a random trial with insert_prob = 0.4 decides whether to insert a message. A random point in the gap determines the sender's slot, and the message is placed at a random valid position within that slot. If the message does not fit, the gap is logged with a reason: gap_too_short, did_not_fit, or outside_slot.

Mode 2: simulated traffic (simulated, the realistic mode). A small discrete-event simulation decides what each node sends, who receives it, and when it is sent.

Algorithm 3.3 simulates the traffic as follows:

1.  Periodic timers. Every node sends a BEACON to show that it is active, and every drone broadcasts a POSITION_REPORT to all nodes using id 0. Each timer starts at a random point in its first period T. Later intervals use $I_k = M (1 - U_k)$ seconds, where $U_k$ is uniformly distributed in $[0, J]$. Following RFC 5148 \[6\], J = 25 %, so jitter can shorten an interval by no more than one quarter. To keep the average message rate at the sourced value 1/T, the system uses $M = T / (1 - J/2)$, because the mean interval is $M (1 - J/2) = T$. An earlier version used M = T and produced 1.14 Hz instead of 1 Hz. Comparison with autopilot behaviour revealed the error, which was then corrected.
2.  Random events. TASK_ASSIGN and COLLISION_WARNING messages follow Poisson processes. A task is sent by the ground station or one drone to another drone. A collision warning is sent only to the drone at risk, so only that drone responds.
3.  Queue and priority. A ready message enters its node's queue. The node always sends the most urgent message first, using the order ACK \> COLLISION_WARNING \> TASK_ASSIGN \> POSITION_REPORT \> BEACON. A new periodic report replaces an older unsent report. Any message that waits longer than 1 s is dropped as expired.
4.  Channel access. Under the default TDMA method, a message starts at the first sample that meets Algorithm 3.2. Under CSMA, the node waits for an idle period within a gap, applies a random back-off of 0--15 units of 20 µs, and then transmits. A 0.02 ms guard interval separates messages, and two messages are never transmitted at the same time.
5.  Acknowledgement and retry. The receiver of a TASK_ASSIGN or COLLISION_WARNING sends an ACK after 1--5 ms. The ACK identifies the original message by type and sequence number. If the sender does not receive the expected ACK within 250 ms, it retries the message with the same sequence number, up to three times, following the MAVLink command pattern \[4\].
6.  Insertion. Each transmitted message passes through the message chain described in Section 3.5 and is added to the stream at its selected start sample. The insertion log records its type, sender, receiver, sequence number, retry number, first and last sample, power, and SNR.

Table 3.3: Traffic parameters.

  ------------------------------------------------------------------------------------------------------------------------------
  Parameter                       Value                  Source
  ------------------------------- ---------------------- -----------------------------------------------------------------------
  BEACON rate                     1 Hz                   MAVLink heartbeat, "typically 1 Hz" \[4\]; PX4 HEARTBEAT 1.0 Hz \[5\]

  POSITION_REPORT rate            5 Hz                   PX4 GLOBAL_POSITION_INT, 5.0 Hz in NORMAL mode \[5\]

  Timer jitter                    Shortened by 0--25 %   RFC 5148: jitter should not exceed one quarter of the interval \[6\]

  TDMA slot                       2 ms                   Design choice; longer than the longest message (0.26 ms)

  Gap minimum / margin            0.5 ms / 0.1 ms        design choice

  Task / warning rates            12 / 4 per minute      Placeholder for a busy mission

  ACK delay / timeout / resends   1--5 ms / 250 ms / 3   Placeholder values based on the MAVLink command pattern \[4\]

  CSMA back-off                   0--15 × 20 µs          Placeholder based on an 802.11-style back-off

  Queue limit                     1 s                    Design choice
  ------------------------------------------------------------------------------------------------------------------------------

The first realistic scenario uses only beacon and position messages between two drones. Its settings are stored in configs/simple_beacon_position.yaml.

### 3.4.4 Labels

Algorithm 3.4 divides and labels the output as follows:

1.  Divide the stream into non-overlapping examples of example_ms = 5 ms, equal to 300,000 samples at 60 MS/s.
2.  For every logged message that overlaps an example, calculate the proportion of the message inside that example. A message counts as present when at least 50 % of it is inside, as set by min_packet_overlap. A smaller fragment sets interdrone_partial, and the example is excluded from scoring because a short edge fragment may not be detectable.
3.  Generate labels only from the messages that meet the overlap threshold. The labels include interdrone_present, num_packets, interdrone_msg_types (for example, BEACON;ACK), interdrone_links (sender → receiver, for example, Mavic_Air-\>Mavic_Pro), msg_snr_db, overlaps_band (Section 3.5), and the Phase B fields distance_m, shadow_db, fade_db, and scenario.
4.  Generate drone-activity labels from the activity masks. A drone counts as active when it transmits during at least 2 % of the example. The output includes drones_active and each drone's active proportion.
5.  Assign complete recordings to the training, validation, and test sets using a 60 / 20 / 20 % split. Build pairs only from different drone models within the same split so that no recording appears in more than one set.

### 3.4.5 Validation

- Label audit. Independent code recalculates every label from the insertion log for both traffic modes. All labels matched, with 0 differences. The audit also detects a log shifted by one example.
- Placement. Every message was checked to confirm that it lies within a shortened gap and the sender's slot. No messages overlap. The checks passed for 100 % of messages in both traffic modes and under CSMA.
- Timing. In the simple scenario using real Mavic Air and Mavic Pro recordings with seed 7, the system produced 24 messages in 2 s: 19 POSITION_REPORT and 5 BEACON messages, with 12 messages from each drone and no drops. Position-report intervals were 179--225 ms, within the expected 171--229 ms range. Beacon intervals were 858--1030 ms, within the expected 857--1143 ms range. The median waiting time before transmission was 0.41 ms, the maximum was 2.31 ms, and the channel was busy for 0.27 % of the time.
- Average rate. Over a 2000 s simulation, the beacon and position-report rates remained within 1 % of their 1 Hz and 5 Hz targets.
- Acknowledgement and retry. Every command received an ACK when no packets were lost. When losses were introduced, retries kept the original sequence number and occurred after the first transmission.
- Acknowledgement loss. Since Phase B, whether a message or its ACK is received comes from the drone-to-drone link (B8, Section 3.6.7) instead of a fixed loss probability.
- Identified limitation. At realistic message rates, only about 6 % of the 5 ms examples contain a message. The team must therefore confirm the final example length before producing the complete dataset.
- Identified limitation (whole-dataset check W1, Member 1). In the one-message-per-gap mode, a classifier that sees only the stream before any message is added predicts which examples will hold a message slightly better than allowed (AUC 0.551, 95 % interval 0.542–0.561, limit 0.55). The diagnosis points to placement: examples with more, shorter gaps receive more messages. The simulated traffic mode places messages by time instead, and the check is being repeated with it (rules first).

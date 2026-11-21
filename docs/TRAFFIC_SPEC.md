# Traffic Spec (v1) — who sends what, to whom, and when

Implements Stage B of *Protocol_Remaining_Updates* (items 3–6). Stage A (ACK
fields, addressing in the protocol) is Member 2's. Code:
`src/swarmrf/traffic.py`. Turn it on with `traffic_mode: simulated`
(default stays `per_gap`, which Member 4's audit checks; switching the default
is a team decision).

## Nodes (flat swarm)
- The pair's two drones: ids **1** and **2**.
- The ground control station (GCS): id **255** (`include_gcs: true`).
- **0** = broadcast. These ids come from the protocol (`BROADCAST_ID`, `GCS_ID` in
  `messages.py`). No leader/follower: every node talks to every node.
- All nodes share **one channel** (assumption: real systems often use separate
  radios for the ground link and the drone-to-drone link).

## Message types (item 4: the current five are enough)

| Type | Trigger | Rate (setting) | Sender | Receiver | Needs ACK | Source |
|---|---|---|---|---|---|---|
| BEACON | periodic, RFC 5148 jitter, random start | 1 Hz (`beacon_hz`) | every node | all (0) | no | MAVLink heartbeat "typically 1 Hz"; PX4 HEARTBEAT 1 Hz (verified) |
| POSITION_REPORT | periodic, RFC 5148 jitter | 5 Hz (`position_hz`) | each drone | all (0) | no | PX4 GLOBAL_POSITION_INT 5 Hz, NORMAL mode (verified) |
| COLLISION_WARNING | random event (Poisson) | 4 / min (`collision_warning_per_min`) | a drone | **the one drone at risk** | yes, from that drone | rate: placeholder; unicast: TCAS-style coordination |
| TASK_ASSIGN | random event (Poisson) | 12 / min (`task_assign_per_min`) | GCS or a drone | one other drone | yes | placeholder, "busy mission" |
| ACK | reply | one per received command | each receiver | the command's sender | no | MAVLink COMMAND_ACK pattern |

- MISSION_CMD is dropped: a GCS command is a TASK_ASSIGN from id 255.
- TASK_STATUS stays optional (not added).
- A newer periodic report replaces an older one still waiting (`superseded`).

## Timer jitter
Each periodic interval is shortened by a random 0–25% (`timer_jitter`), never
lengthened, as RFC 5148 recommends for periodic messages in ad hoc networks
(jitter SHOULD NOT exceed a quarter of the interval). Each timer also starts at a
random moment.

**Average rate (fix, 20 Nov):** shortening the nominal period itself makes the
average interval 0.875 × period, i.e. 1.14 Hz instead of 1 Hz and 5.7 Hz instead
of 5 Hz. So RFC 5148's MESSAGE_INTERVAL is set to period / (1 − jitter/2)
(1.143 s for BEACON, 0.229 s for POSITION_REPORT). Each interval is then
0.857–1.143 s (BEACON) or 0.171–0.229 s (POSITION_REPORT), still only shortened
and by at most 1/4, and the **average** rate is exactly the sourced 1 Hz / 5 Hz,
as an autopilot sending at that rate would show (`traffic.periodic_times`).

## Simple scenario
`configs/simple_beacon_position.yaml`: drones only, BEACON + POSITION_REPORT, no
events, no ACKs. Report: `docs/MEMBER3_TRAFFIC_REPORT.md`.

## ACK rules (item 3)
- `ack_required`: TASK_ASSIGN and COLLISION_WARNING.
- The receiver replies after a processing delay of 1–5 ms (`ack_delay_ms`, placeholder).
- ACKs are built with the protocol's `make_ack()`: the on-air payload names the
  answered message (`ref_msg_type`, `ref_seq_no`), the result (ACCEPTED), and
  `time_boot_ms` (the sender's clock: ms since the start of the recording). The
  log repeats them (`ref_msg_id`, `ref_seq_no`, `ref_msg_type`, `payload_hex`).
- COLLISION_WARNING is unicast to the drone at risk (review fix): a broadcast that
  needs an ACK from every receiver, resent to everyone when one ACK is missing,
  grows into an ACK storm as the swarm grows. Broadcast awareness is already
  covered by POSITION_REPORT.
- No ACK from every expected receiver within 250 ms (`ack_timeout_ms`) → **resend**,
  same `seq_no`, `retry + 1`, at most 3 times (`max_retries`).
- `loss_prob` (default 0, Level 0) drops packets at the receiver only to exercise
  resends; a lost packet is still on air.

## Channel access (item 6)
Messages are only on air inside the recording's silent gaps (0.1 ms margin), never
two at once. A node with several ready messages sends the most urgent first:
ACK > COLLISION_WARNING > TASK_ASSIGN > POSITION_REPORT > BEACON (design choice).

- **TDMA** (`mac: tdma`, default): `slot_ms` (2 ms) slots rotate over the nodes
  1, 2, 255, 1, 2, 255, … A message must lie fully inside its sender's slot.
- **CSMA** (`mac: csma`): listen before talk. When the channel is idle, wait a random
  back-off of 0–15 units of 20 µs (`csma_cw`, `csma_backoff_us`, placeholders), check
  again, then send. Sensing is perfect, so there are no collisions (Level 0).
- A message waiting more than 1 s (`max_queue_delay_ms`) is dropped as `expired`.

## Log fields (insertion_log.csv, simulated mode)
`msg_id, inserted, skip_reason, msg_type, src_id, dst_id, seq_no, retry,
pkt_start, pkt_end, ready_sample, msg_power, mac`, plus `slot_index, slot_owner`
(TDMA) and `ref_msg_id, ref_seq_no, ref_msg_type` (ACK).

## Real-data check (simple scenario)
Run: `swarmrf --config configs/simple_beacon_position.yaml build`, seed 7, DJI Mavic Air + Mavic Pro (2 s each).
24 messages (19 POSITION_REPORT, 5 BEACON; drone 1: 12, drone 2: 12), none dropped;
channel busy 0.27% of the time; never two messages on air at once. Same numbers as
`docs/MEMBER3_TRAFFIC_REPORT.md`. ACKs and resends (events on, with loss) are
covered by `tests/test_traffic.py`.

## ⚠️ Open: example length
Examples are 5 ms (`example_ms`). With realistic rates the channel is busy ~0.3–0.5%
of the time, so most 5 ms examples hold no message, and swarm patterns (a command
and its ACK, periodic reports) span hundreds of ms. The team must choose: longer
examples, longer examples filtered to the swarm channel, or higher (justified) rates.

## Assumptions
- BEACON 1 Hz and POSITION_REPORT 5 Hz are sourced; event rates, ACK delay,
  timeout, retries and CSMA values are placeholders.
- Payload content does not matter yet (random), only types, sizes, who, and when.

# Member 3 Report — Traffic Rules (Stage B) and the Simple Scenario

Branch `member3/traffic-rules` · 7 November 2026

## 1. Goal
Make the drone-to-drone messages behave like a real swarm: **which** message,
**who** sends it, **to whom**, and **when**. Start with the simplest realistic
scenario, as the supervisor asked: **only beacons and positions**.

## 2. The simple scenario
The two drones exchange two message types. No tasks, no warnings, no ACKs, no
ground station. Clean (Level 0): no noise, every message at the same power.

| Message | Meaning | Sender → receiver | How often | Source (checked) |
|---|---|---|---|---|
| BEACON | "I'm alive" | each drone → everyone | 1 per second | MAVLink heartbeat docs: "typically publish their heartbeat at 1 Hz"; PX4 code: `configure_stream("HEARTBEAT", 1.0f)` |
| POSITION_REPORT | "I'm here" | each drone → everyone | 5 per second | PX4 code, NORMAL (radio) mode: `{"GLOBAL_POSITION_INT", 5.0f}` |

Settings file: `configs/simple_beacon_position.yaml`.

## 3. How messages are placed
1. Each drone has two timers: one for BEACON (1 s) and one for POSITION_REPORT (0.2 s).
2. Each timer starts at a **random moment**, and each interval is **shortened by a
   random 0–25%** (RFC 5148, see section 4), so the two drones don't stay in sync.
   The base interval is slightly longer than 1 s / 0.2 s (1.143 s / 0.229 s) so the
   **average** stays exactly 1 per second / 5 per second (fix of 20 Nov: before it,
   the average was 1.14 / 5.7 per second).
3. When a timer fires, the message waits for **its drone's turn** (TDMA: 2 ms turns,
   drone 1, drone 2, drone 1, …) **and** a **silent moment** in the recording.
4. It is sent at the first moment both are true. Never two messages at once, and
   never on top of a recorded drone signal.
5. If a newer position is ready before an older one was sent, the newer one
   replaces it (the old one is logged as `superseded`).

## 4. Where every choice comes from

| Choice | Based on | Status |
|---|---|---|
| Beacon 1 per second | MAVLink heartbeat docs + PX4 source code | verified |
| Position 5 per second | PX4 source code (`mavlink_main.cpp`, NORMAL mode) | verified |
| Random shortening of each interval, at most 25% | RFC 5148 (jitter for ad hoc networks): jitter "SHOULD NOT be greater than MESSAGE_INTERVAL/4" and is applied by reducing the delay | verified |
| Base interval = period / (1 − jitter/2), so the average rate is the sourced rate | Arithmetic: shorten-only jitter alone gives 1.14 Hz, not 1 Hz | design choice |
| Taking turns (TDMA, 2 ms) | Supervisor's decision: TDMA applies to the messages only | team rule |
| Only in silent moments | Team rule: messages never land on a recorded burst | team rule |
| Same power for every message | Clean pipeline, Level 0 | team rule |
| Random start of each timer | So the drones don't start in sync (RFC 5148's purpose) | design choice |

Sources:
- MAVLink heartbeat: https://mavlink.io/en/services/heartbeat.html
- MAVLink command protocol (ACK + resend, for later stages): https://mavlink.io/en/services/command.html
- PX4 default streams: https://github.com/PX4/PX4-Autopilot/blob/main/src/modules/mavlink/mavlink_main.cpp
- RFC 5148, Jitter Considerations in MANETs: https://www.rfc-editor.org/rfc/rfc5148

## 5. Results on the real recordings (DJI Mavic Air + Mavic Pro, 2 s)

Run: `swarmrf --config configs/simple_beacon_position.yaml build`, seed 7, DJI Mavic Air + Mavic Pro (2 s each).

| Check | Result |
|---|---|
| Messages sent | 24 (19 POSITION_REPORT, 5 BEACON); drone 1: 12, drone 2: 12 |
| Messages lost / dropped | 0 |
| Time between positions (per drone) | 179–225 ms (target 171–229 ms) ✅ |
| Time between beacons (per drone) | 858–1030 ms (target 857–1143 ms) ✅ |
| Wait before sending | median 0.41 ms, max 2.31 ms (tiny vs 200 ms) ✅ |
| Each message in its own drone's turn | yes ✅ |
| Two messages on air at once | never ✅ |
| Channel busy | 0.27% of the time (realistic: radios are mostly quiet) |
| Labeled 5 ms examples with a message | 24 of 400 (6%) |

Tests: **156 pass**, including 10 traffic tests (`tests/test_traffic.py`): messages
only in gaps, never overlapping, fixed power, nothing else changed, own TDMA slot,
beacon rate, RFC 5148 jitter, the simple scenario file, ACKs and resends, and the
same seed giving the same traffic.

## 6. Beyond the simple scenario (built, off in the simple file)
The same code also supports, as settings (see `docs/TRAFFIC_SPEC.md`):
- TASK_ASSIGN and COLLISION_WARNING at random times, with **ACK replies**,
  a 250 ms timeout and up to 3 resends (MAVLink command pattern). A warning goes
  to the one drone at risk (TCAS-style), not to everyone.
- The ACK itself names the message it answers (Member 2's `make_ack`).
- The ground station (id 255) on the same channel.
- Channel sharing by **TDMA** (turns) or **CSMA** (listen, random wait, then talk).

Their exact rates and timeouts are **placeholders**, not yet sourced.

## 7. What is NOT ready yet (honest)
1. **The audit doesn't support this mode yet.** Member 4's audit
   (`scripts/check_clean_dataset.py`) only understands the old `per_gap` mode, so on
   simulated output it stops with "log length mismatch". The data is generated, but
   not independently audited. Needed: extend the audit (Member 4).
2. **Example length (team decision).** Only 6% of the 5 ms examples hold a message,
   because realistic traffic is sparse. Options: longer examples, or accept it.
3. **Only 2 recordings.** Enough for a sample, not for model generalization tests.

## 8. How to run
```bash
swarmrf --config configs/simple_beacon_position.yaml build \
        --catalog corpus_catalog.csv --outdir out_simple
pytest
```
The default mode (`per_gap`) is unchanged, so existing runs and Member 4's audit
keep working.

## 9. Files changed
- `src/swarmrf/traffic.py` (new): the traffic simulation
- `configs/simple_beacon_position.yaml` (new): the simple scenario
- `docs/TRAFFIC_SPEC.md` (new), this report (new)
- `src/swarmrf/config.py`, `configs/default.yaml`: traffic settings
- `src/swarmrf/assembly.py`: chooses the traffic mode; labels name `GCS` / `ALL`
- `src/swarmrf/validation.py`: the data card mentions the traffic mode
- `tests/test_traffic.py` (new): 10 tests
- Protocol files (`messages.py`, `PROTOCOL_SPEC.md`): **unchanged** (Member 2's);
  the traffic code uses its `BROADCAST_ID`, `GCS_ID` and `make_ack`

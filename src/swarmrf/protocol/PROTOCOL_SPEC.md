# Inter-Drone Communication Protocol Spec (v3.3)

**Status:** v3.3 — protocol review points 1, 4, 8 (v3), 3 (whitening, v3.1), 9
(preamble, v3.2) and 10 (durations documented, v3) implemented, plus Stage A of
*Protocol_Remaining_Updates* (v3.3): ACK fields and flat-swarm addressing.
Traffic rules (who sends what, when; ACK rules; channel access) are in
`docs/TRAFFIC_SPEC.md`.
**Scope:** This protocol is entirely synthetic, designed for this project. It does not
represent any real, standardized, or manufacturer-specific drone-to-drone protocol.

## What changed from v2

| Review point | v2 | v3 |
|---|---|---|
| 1. Vote ties | POSITION_REPORT 10, COLLISION_WARNING 12, TASK_ASSIGN 6 repeats (even: a vote could tie, and ties always resolved to 0) | All repeat counts odd |
| 4. Finding the type | Type byte repeated inside every copy; decoder guessed the type by trying every type's total length, so all lengths had to be unique | Type and length sent first in a short header; decoder reads them, then splits the body |
| 8. Checksum | CRC-8 (1 byte) | CRC-16/MCRF4XX (2 bytes), the CRC MAVLink uses |
| 3. Whitening (v3.1) | Repeated copies identical on air: sharp spectral lines 21–30 dB above the band's typical level | Everything after the preamble XORed with a pseudo-random stream; lines at about 10 dB, the same as random bits |
| Stage A item 2: Addressing (v3.3) | `dst_id = 0` meant broadcast, no id for the ground station; ids were silently cut to one byte (`id & 0xFF`, so 256 became 0 = broadcast) | Broadcast 0, GCS 255, drones 1–254 (MAVLink convention); invalid ids and a broadcast sender are rejected |
| Stage A item 1: ACK fields (v3.3) | 2 random payload bytes: an ACK did not say what it acknowledged | `[ref_msg_type][ref_seq_no][result][time_boot_ms]`, 7 bytes; result codes = MAVLink `MAV_RESULT`; ACK repeats 21 → 13 |
| 9. Preamble (v3.2) | 32-bit pattern made of one 16-bit pattern written twice: a misaligned match reached ~48% of the true peak; decoder demanded an exact match | 13-chip Barker code (26 bits): misaligned matches at most ~13.5%; up to 3 wrong bits accepted |

## Transport Layer

Unacknowledged datagram (UDP-like), connectionless. No handshake, no session state,
no retransmission.

## On-Air Packet Structure

```
[ PREAMBLE 26 bits ][ HEADER x 7 ][ BODY x N ]
                    |<-------- whitened -------->|

HEADER (2 bytes) = [msg_type][payload_len]
BODY             = [src_id][dst_id][seq_no][payload][crc16 lo][crc16 hi]
```

- **Preamble:** the 13-chip Barker code `+ + + + + − − + + − + − +`, one chip per
  QPSK symbol: +1 → bits `00` (1+1j), −1 → bits `10` (−1−1j), the opposite point under
  `synthesis.py`'s constellation. 26 bits, identical on every packet, never whitened.
  - A receiver finds a packet by sliding the known preamble along the signal and
    looking for the best match. A Barker code matches strongly at exactly one position:
    on the shaped waveform, every misaligned match is at most ~13.5% of the true peak
    (the old pattern reached ~48%). Barker codes are real sync sequences; 802.11b uses
    an 11-chip one.
  - The decoder accepts the preamble with up to 3 of its 26 bits wrong, instead of
    demanding an exact match. Random bits pass that test with chance
    (1 + 26 + 325 + 2600) / 2²⁶ ≈ 4.4 × 10⁻⁵.
- **Header:** message type and payload length, repeated a fixed 7 times and
  majority-voted. Because its length is fixed, the decoder always knows where it
  ends, reads the type, and from the type knows the body's size and repeat count. No
  length guessing. The header is repeated because losing it loses the whole packet;
  7 copies protect it at least as well as the least-repeated body (TASK_ASSIGN, 7).
  Real radios do the same: the 802.11a SIGNAL field is always sent at the most robust
  rate.
- **Body:** repeated N times (odd, per type) and majority-voted bit by bit.
- **CRC-16:** computed over header + body (everything except the CRC itself), stored
  low byte first as in MAVLink. A header that votes to a wrong value fails the CRC.
- **Whitening:** after building the repeated header and body, the sender XORs all of
  it with one continuous pseudo-random bit stream; the receiver XORs the same stream
  off again before voting. Because the stream keeps running across copies, every copy
  is XORed with a different stretch of it, so no two copies look alike on air.
  - Generator: 7-bit shift register, polynomial x⁷ + x⁴ + 1, seed `0x7F`. This is the
    polynomial Bluetooth uses for data whitening (this is not a bit-exact Bluetooth
    implementation: Bluetooth seeds it from the channel number). The stream repeats
    every 127 bits.
  - The preamble is not whitened: the receiver has to know it in advance to find the
    packet.
  - No airtime is added, and a bit flipped on air is exactly one flipped bit after
    de-whitening, so the majority vote behaves as before.

## Message Format

| Field       | Size     | Where  | Notes                                                        |
|-------------|----------|--------|--------------------------------------------------------------|
| msg_type    | 1 byte   | header | BEACON, ACK, POSITION_REPORT, COLLISION_WARNING, TASK_ASSIGN |
| payload_len | 1 byte   | header | must equal the type's payload size                           |
| src_id      | 1 byte   | body   | sender: drone 1–254 or GCS 255 (never 0)                     |
| dst_id      | 1 byte   | body   | 0 = broadcast, drone 1–254, or GCS 255                       |
| seq_no      | 1 byte   | body   | increments per message, wraps at 256                         |
| payload     | varies   | body   | size depends on msg_type                                     |
| checksum    | 2 bytes  | body   | CRC-16/MCRF4XX over header + body; check value 0x6F91        |

## Addressing (flat swarm)

| Id | Meaning |
|---|---|
| 0 | Broadcast: every node (`BROADCAST_ID`). Only valid as a receiver |
| 1–254 | Drones (`MAX_DRONE_ID` = 254) |
| 255 | Ground control station (`GCS_ID`) |

Same convention as MAVLink (target 0 = broadcast, GCS system id 255). Every
node may send to every node; there is no leader. Ids outside 0–255, and a
packet whose sender is 0, are rejected by both `serialize()` and `deserialize()`.

## ACK Payload

An ACK names the message it answers. It is sent to that message's sender
(also when the message was a broadcast), so no extra address field is needed.

| Byte | Field | Notes |
|---|---|---|
| 0 | ref_msg_type | type of the acknowledged message; never ACK (ACKs are not acknowledged) |
| 1 | ref_seq_no | its `seq_no`. A resend keeps its `seq_no`, so it is acknowledged the same way |
| 2 | result | MAVLink `MAV_RESULT` value: 0 accepted, 1 temporarily rejected, 2 denied, 3 unsupported, 4 failed, 5 in progress, 6 cancelled |
| 3–6 | time_boot_ms | sender's clock (ms since start, uint32, low byte first, wraps) |

Build one with `make_ack(for_msg, src_id, seq_no, result, time_boot_ms)`; read one
with `Message.ack_fields()`. A malformed ACK payload (unknown type or result, or
an ACK of an ACK) is rejected even if its CRC is correct. Which messages need an
ACK, and the timeout and resends, are traffic rules (`docs/TRAFFIC_SPEC.md`).

## Message Types, Sizes, and Repeat Counts

At the pipeline's 3 Msym/s (60 MS/s, 20 samples/symbol), QPSK (2 bits/symbol).
Total bits = 26 preamble + 112 header (16 × 7) + body bits × N.

| msg_type          | Payload | Body bytes | Repeats (N) | Total bits | Duration |
|-------------------|---------|------------|-------------|------------|----------|
| BEACON            | 4 B     | 9 B        | 15          | 1218       | 0.203 ms |
| ACK               | 7 B     | 12 B       | 13          | 1386       | 0.231 ms |
| POSITION_REPORT   | 12 B    | 17 B       | 9           | 1362       | 0.227 ms |
| COLLISION_WARNING | 8 B     | 13 B       | 11          | 1282       | 0.214 ms |
| TASK_ASSIGN       | 20 B    | 25 B       | 7           | 1538       | 0.256 ms |

All packets last 0.20–0.26 ms. With the insertion step's 0.1 ms margin on each side,
the longest needs 0.456 ms, inside the 0.5 ms minimum gap. Total lengths happen to
be unique, but the decoder no longer depends on that.

## Justification

- **Repetition, not padding with junk bits:** repeating the real message gives
  redundancy against bit errors and fills the airtime the pipeline was tuned for.
- **Whitening:** real radios scramble data so the signal looks like noise whatever the
  content. Without it, our repetition made each packet one short pattern played 7–21
  times, which left spectral lines a model could learn to spot instead of real signal
  features.
- **Odd repeat counts:** with an even count and exactly half the copies wrong, the
  vote ties. In testing, v2's even counts lost 145 of 300 packets with that much
  damage; odd counts lost none.
- **Uniform durations (deliberate, not realistic):** real messages vary in length with
  their content. All types are kept at about 0.2–0.26 ms so every message fits the
  smallest gap and a model cannot identify the type from duration alone. This is a
  dataset design choice, not a property of real drone traffic.

## Explicitly Out of Scope

- Task-specific labels (friendly/foe, threat level) — a future phase.
- Acknowledgement/retry logic — modeled as unacknowledged/best-effort.
- Forward error correction beyond repetition.

## Open Decisions For Team Review

1. ~~Preamble length.~~ **Decided:** 13-symbol Barker code, up to 3 wrong bits accepted.
2. ~~Cluster at ~0.2 ms or spread to 1.0 ms.~~ **Decided:** keep clustered (0.20–0.26 ms),
   see Justification.
3. ~~CRC-8 sufficient?~~ **Decided:** CRC-16/MCRF4XX.
4. Compatibility with the insertion step: compared with v2, packet lengths changed by
   at most +0.051 ms (TASK_ASSIGN, 0.205 → 0.256 ms), and all stay within the 0.5 ms
   minimum gap. Member 3 to confirm against the current fixed-level insertion step.
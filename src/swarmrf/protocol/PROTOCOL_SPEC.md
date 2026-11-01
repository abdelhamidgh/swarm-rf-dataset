# Inter-Drone Communication Protocol Spec (v3.1)

**Status:** v3.1 — protocol review points 1, 4, 8 (v3) and 3 (whitening, v3.1)
implemented. Remaining review points (preamble, ACK fields, new message types) are
separate changes.
**Scope:** This protocol is entirely synthetic, designed for this project. It does not
represent any real, standardized, or manufacturer-specific drone-to-drone protocol.

## What changed from v2

| Review point | v2 | v3 |
|---|---|---|
| 1. Vote ties | POSITION_REPORT 10, COLLISION_WARNING 12, TASK_ASSIGN 6 repeats (even: a vote could tie, and ties always resolved to 0) | All repeat counts odd |
| 4. Finding the type | Type byte repeated inside every copy; decoder guessed the type by trying every type's total length, so all lengths had to be unique | Type and length sent first in a short header; decoder reads them, then splits the body |
| 8. Checksum | CRC-8 (1 byte) | CRC-16/MCRF4XX (2 bytes), the CRC MAVLink uses |
| 3. Whitening (v3.1) | Repeated copies identical on air: sharp spectral lines 21–30 dB above the band's typical level | Everything after the preamble XORed with a pseudo-random stream; lines at about 10 dB, the same as random bits |

## Transport Layer

Unacknowledged datagram (UDP-like), connectionless. No handshake, no session state,
no retransmission.

## On-Air Packet Structure

```
[ PREAMBLE 32 bits ][ HEADER x 7 ][ BODY x N ]
                    |<-------- whitened -------->|

HEADER (2 bytes) = [msg_type][payload_len]
BODY             = [src_id][dst_id][seq_no][payload][crc16 lo][crc16 hi]
```

- **Preamble:** fixed 32-bit (16-symbol) sync pattern, identical on every packet.
  Unchanged from v2.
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
| src_id      | 1 byte   | body   | sender id                                                    |
| dst_id      | 1 byte   | body   | 0 = broadcast, or a specific node id                         |
| seq_no      | 1 byte   | body   | increments per message, wraps at 256                         |
| payload     | varies   | body   | size depends on msg_type                                     |
| checksum    | 2 bytes  | body   | CRC-16/MCRF4XX over header + body; check value 0x6F91        |

## Message Types, Sizes, and Repeat Counts

At the pipeline's 3 Msym/s (60 MS/s, 20 samples/symbol), QPSK (2 bits/symbol).
Total bits = 32 preamble + 112 header (16 × 7) + body bits × N.

| msg_type          | Payload | Body bytes | Repeats (N) | Total bits | Duration |
|-------------------|---------|------------|-------------|------------|----------|
| BEACON            | 4 B     | 9 B        | 15          | 1224       | 0.204 ms |
| ACK               | 2 B     | 7 B        | 21          | 1320       | 0.220 ms |
| POSITION_REPORT   | 12 B    | 17 B       | 9           | 1368       | 0.228 ms |
| COLLISION_WARNING | 8 B     | 13 B       | 11          | 1288       | 0.215 ms |
| TASK_ASSIGN       | 20 B    | 25 B       | 7           | 1544       | 0.257 ms |

All packets last 0.20–0.26 ms. With the insertion step's 0.1 ms margin on each side,
the longest needs 0.457 ms, inside the 0.5 ms minimum gap. Total lengths happen to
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

1. ~~Preamble length.~~ Replacing the preamble pattern is review point 9 (separate change).
2. ~~Cluster at ~0.2 ms or spread to 1.0 ms.~~ **Decided:** keep clustered (0.20–0.26 ms),
   see Justification.
3. ~~CRC-8 sufficient?~~ **Decided:** CRC-16/MCRF4XX.
4. Compatibility with the insertion step: packet lengths changed by at most +0.052 ms
   (TASK_ASSIGN, 0.205 → 0.257 ms) and all stay within the 0.5 ms minimum gap. Member 3 to confirm against the
   current fixed-level insertion step.
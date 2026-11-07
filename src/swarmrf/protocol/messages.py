"""
messages.py  (v3.3 -- matches PROTOCOL_SPEC.md v3.3)

Inter-drone message format and on-air packet builder/decoder.

v3 changes (protocol review, points 1, 4 and 8):
  - The message type and payload length now travel in a short header that is
    read BEFORE the body, so the decoder no longer guesses the type from the
    packet's total length.
  - The checksum is CRC-16/MCRF4XX (the CRC MAVLink uses) instead of CRC-8.
  - Every repeat count is odd, so the majority vote can never tie.

v3.1 change (protocol review, point 3):
  - Everything after the preamble is whitened: XORed with a pseudo-random bit
    stream from a 7-bit shift register (polynomial x^7 + x^4 + 1, the same
    polynomial Bluetooth uses for data whitening). The repeated copies are then
    no longer identical on air, which removes the sharp spectral lines a plain
    repeated pattern makes. The receiver XORs the same stream back off before
    voting, so decoding and bit-error behaviour are unchanged, and no airtime
    is added.

v3.2 change (protocol review, point 9):
  - The preamble is now the 13-chip Barker code (26 bits), which matches
    sharply at one position only, and the decoder accepts it with up to
    PREAMBLE_MAX_ERRORS wrong bits instead of demanding an exact match.

v3.3 change (Protocol_Remaining_Updates, Stage A: items 1 and 2):
  - Addressing for a flat swarm: BROADCAST_ID = 0, GCS_ID = 255, drones 1..254
    (the MAVLink convention). Ids outside 0..255, and a broadcast sender, are
    rejected instead of being silently cut to one byte.
  - The ACK payload now says which message it answers and how:
    [ref_msg_type][ref_seq_no][result][time_boot_ms (4 bytes)], 7 bytes. The
    result codes are MAVLink's MAV_RESULT values. ACK repeats 21 -> 13 so the
    ACK still lasts 0.20-0.26 ms. Build one with make_ack(), read it with
    Message.ack_fields().

On-air packet:

    [ PREAMBLE 26 bits ][ HEADER x HEADER_REPEATS ][ BODY x N ]
                        |<----------- whitened ------------->|

    HEADER (2 bytes) = [msg_type][payload_len]
    BODY             = [src_id][dst_id][seq_no][payload][crc16 lo][crc16 hi]

The CRC covers the header and the body (everything except itself), so a
header that votes to a wrong value is still caught. The preamble is not
whitened: the receiver must know it in advance to find the packet.
"""

from dataclasses import dataclass
from enum import Enum, IntEnum
import random


class MsgType(Enum):
    BEACON = "BEACON"
    ACK = "ACK"
    POSITION_REPORT = "POSITION_REPORT"
    COLLISION_WARNING = "COLLISION_WARNING"
    TASK_ASSIGN = "TASK_ASSIGN"


# Addressing (flat swarm, MAVLink convention): 0 = everyone, 255 = the ground
# control station, 1..254 = drones.
BROADCAST_ID = 0
GCS_ID = 255
MAX_DRONE_ID = 254


class AckResult(IntEnum):
    """ACK result codes: the MAVLink MAV_RESULT values (same numbers)."""
    ACCEPTED = 0               # valid and executed
    TEMPORARILY_REJECTED = 1   # valid, cannot run right now; retry later
    DENIED = 2                 # invalid parameters; retrying will not help
    UNSUPPORTED = 3            # unknown / not supported
    FAILED = 4                 # valid, but execution failed
    IN_PROGRESS = 5            # valid and running; a final ACK follows
    CANCELLED = 6              # cancelled


# Payload sizes in bytes, per PROTOCOL_SPEC.md.
PAYLOAD_SIZES = {
    MsgType.BEACON: 4,
    MsgType.ACK: 7,            # [ref_msg_type][ref_seq_no][result][time_boot_ms x4]
    MsgType.POSITION_REPORT: 12,
    MsgType.COLLISION_WARNING: 8,
    MsgType.TASK_ASSIGN: 20,
}

HEADER_BYTES = 2          # [msg_type][payload_len]
BODY_OVERHEAD = 5         # src_id + dst_id + seq_no (3) + crc16 (2)

# The header is short and fixed-length, so it gets its own fixed repetition.
# It must be at least as well protected as the body: if it is lost, the whole
# packet is lost. (Real radios do the same: the 802.11a SIGNAL field is sent
# at the most robust rate, whatever rate the data uses.)
HEADER_REPEATS = 7

# Body repeat counts per type. All odd (no vote ties), chosen so every packet
# lasts 0.20-0.26 ms at the pipeline's 3 Msym/s QPSK rate, which fits the
# 0.5 ms minimum gap with the insertion step's 0.1 ms margin on each side.
# See PROTOCOL_SPEC.md for the table.
REPEAT_COUNTS = {
    MsgType.BEACON: 15,
    MsgType.ACK: 13,          # 7-byte payload since v3.3 (was 21 with 2 bytes)
    MsgType.POSITION_REPORT: 9,
    MsgType.COLLISION_WARNING: 11,
    MsgType.TASK_ASSIGN: 7,
}

# Sync preamble: the 13-chip Barker code  + + + + + - - + + - + - +
# A receiver finds a packet by sliding this known pattern along the signal and
# looking for the best match. A Barker code matches strongly at exactly one
# position and weakly everywhere else (Barker codes are real sync sequences;
# 802.11b uses an 11-chip one). Each chip is one QPSK symbol: +1 -> bits "00"
# (1+1j) and -1 -> bits "10" (-1-1j), the opposite point under synthesis.py's
# constellation, so the preamble is sent as two opposite symbols, like BPSK.
# Replaces v3's 32-bit pattern, which was one 16-bit pattern written twice and
# still matched about 48% of its peak when misaligned by half its length.
BARKER_13 = (1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1)
PREAMBLE_BITS = "".join("00" if chip > 0 else "10" for chip in BARKER_13)

# The receiver accepts the preamble when at most this many of its bits are
# wrong, instead of demanding an exact match (real receivers compare the match
# score against a threshold). Random bits pass this test with chance ~4.4e-5.
PREAMBLE_MAX_ERRORS = 3

_MSG_TYPE_LIST = list(MsgType)  # fixed order, used for compact integer encoding

assert all(n % 2 == 1 for n in REPEAT_COUNTS.values()), "repeat counts must be odd"
assert HEADER_REPEATS % 2 == 1, "HEADER_REPEATS must be odd"


def crc16(data: bytes) -> int:
    """CRC-16/MCRF4XX, the checksum MAVLink uses.

    Polynomial 0x1021 (bit-reflected 0x8408), initial value 0xFFFF, no final
    XOR. Standard check value: crc16(b"123456789") == 0x6F91.
    """
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc


# Whitening: 7-bit shift register, polynomial x^7 + x^4 + 1. This polynomial is
# primitive, so the register steps through all 127 non-zero states before the
# stream repeats. The seed is fixed so sender and receiver produce the same
# stream; it only has to be non-zero.
WHITENING_SEED = 0x7F


def whitening_bits(n: int, seed: int = WHITENING_SEED) -> str:
    """First n bits of the whitening stream, as a '0'/'1' string."""
    if not 0 < seed < 0x80:
        raise ValueError("whitening seed must be a non-zero 7-bit value")
    state, out = seed, []
    for _ in range(n):
        bit = ((state >> 6) ^ (state >> 3)) & 1      # taps for x^7 and x^4
        out.append("1" if bit else "0")
        state = ((state << 1) | bit) & 0x7F
    return "".join(out)


def _xor_bits(a: str, b: str) -> str:
    return "".join("1" if x != y else "0" for x, y in zip(a, b))


def whiten(bits: str) -> str:
    """XOR bits with the whitening stream. Applying it twice gives the input back."""
    return _xor_bits(bits, whitening_bits(len(bits)))


def _bytes_to_bits(data: bytes) -> str:
    return "".join(f"{b:08b}" for b in data)


def _bits_to_bytes(bits: str) -> bytes:
    if len(bits) % 8 != 0:
        raise ValueError(f"Bit string length {len(bits)} is not a multiple of 8")
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))


def preamble_errors(bits: str) -> int:
    """How many of the first len(PREAMBLE_BITS) bits differ from the preamble."""
    head = bits[:len(PREAMBLE_BITS)]
    if len(head) < len(PREAMBLE_BITS):
        return len(PREAMBLE_BITS)
    return sum(a != b for a, b in zip(head, PREAMBLE_BITS))


def _majority_vote(bits: str, unit: int, n: int) -> str:
    """Split `bits` into n copies of `unit` bits and vote each position."""
    copies = [bits[i * unit:(i + 1) * unit] for i in range(n)]
    return "".join("1" if sum(c[pos] == "1" for c in copies) * 2 > n else "0"
                   for pos in range(unit))


def body_bits(msg_type: MsgType) -> int:
    """Bits in ONE copy of the body for this message type."""
    return (PAYLOAD_SIZES[msg_type] + BODY_OVERHEAD) * 8


def on_air_bits(msg_type: MsgType) -> int:
    """Total on-air bits (preamble + repeated header + repeated body)."""
    return (len(PREAMBLE_BITS) + HEADER_BYTES * 8 * HEADER_REPEATS
            + body_bits(msg_type) * REPEAT_COUNTS[msg_type])


def check_addresses(src_id: int, dst_id: int) -> None:
    """Raise ValueError unless src is a real node (1..255) and dst is 0..255."""
    if not 1 <= src_id <= GCS_ID:
        raise ValueError(f"src_id {src_id} is not a node id (drones 1..{MAX_DRONE_ID}, "
                         f"GCS {GCS_ID}); {BROADCAST_ID} means broadcast and cannot send")
    if not 0 <= dst_id <= GCS_ID:
        raise ValueError(f"dst_id {dst_id} is outside 0..{GCS_ID}")


@dataclass(frozen=True)
class AckFields:
    """What an ACK says: which message it answers, and the outcome."""
    ref_msg_type: MsgType      # type of the message being acknowledged
    ref_seq_no: int            # its seq_no (0..255)
    result: AckResult
    time_boot_ms: int          # sender's clock when it sent the ACK (uint32, wraps)

    def pack(self) -> bytes:
        if self.ref_msg_type is MsgType.ACK:
            raise ValueError("an ACK cannot acknowledge another ACK")
        if not 0 <= self.ref_seq_no <= 255:
            raise ValueError(f"ref_seq_no {self.ref_seq_no} is outside 0..255")
        return (bytes([_MSG_TYPE_LIST.index(self.ref_msg_type), self.ref_seq_no,
                       int(AckResult(self.result))])
                + (self.time_boot_ms % 2 ** 32).to_bytes(4, "little"))

    @staticmethod
    def unpack(payload: bytes) -> "AckFields":
        if len(payload) != PAYLOAD_SIZES[MsgType.ACK]:
            raise ValueError(f"ACK payload must be {PAYLOAD_SIZES[MsgType.ACK]} bytes, "
                             f"got {len(payload)}")
        if payload[0] >= len(_MSG_TYPE_LIST):
            raise ValueError(f"ACK names unknown message-type byte {payload[0]}")
        ref = _MSG_TYPE_LIST[payload[0]]
        if ref is MsgType.ACK:
            raise ValueError("an ACK cannot acknowledge another ACK")
        try:
            result = AckResult(payload[2])
        except ValueError:
            raise ValueError(f"unknown ACK result code {payload[2]}") from None
        return AckFields(ref, payload[1], result, int.from_bytes(payload[3:7], "little"))


def on_air_ms(msg_type: MsgType, symbol_rate: float = 3_000_000) -> float:
    """On-air duration in ms (QPSK = 2 bits/symbol)."""
    return on_air_bits(msg_type) / 2 / symbol_rate * 1000


@dataclass
class Message:
    msg_type: MsgType
    src_id: int          # sender id
    dst_id: int          # BROADCAST_ID (0), a drone (1..254) or GCS_ID (255)
    seq_no: int          # increments per message, wraps at 256
    payload: bytes
    checksum: int = 0    # CRC-16, computed by serialize(); not set by hand

    # -- one logical message ---------------------------------------------

    def serialize(self) -> bytes:
        """[msg_type][payload_len][src][dst][seq][payload][crc16 lo][crc16 hi]"""
        expected_len = PAYLOAD_SIZES[self.msg_type]
        if len(self.payload) != expected_len:
            raise ValueError(
                f"{self.msg_type.value} expects {expected_len}-byte payload, "
                f"got {len(self.payload)} bytes")
        check_addresses(self.src_id, self.dst_id)
        if self.msg_type is MsgType.ACK:
            AckFields.unpack(self.payload)                  # an ACK must be well-formed
        data = bytes([
            _MSG_TYPE_LIST.index(self.msg_type),
            expected_len,
            self.src_id,
            self.dst_id,
            self.seq_no & 0xFF,
        ]) + self.payload
        self.checksum = crc16(data)
        return data + self.checksum.to_bytes(2, "little")   # low byte first, as MAVLink

    @staticmethod
    def deserialize(data: bytes) -> "Message":
        """Inverse of serialize(). Raises ValueError on any inconsistency."""
        if len(data) < HEADER_BYTES + BODY_OVERHEAD:
            raise ValueError("Data too short to be a valid message")
        if data[0] >= len(_MSG_TYPE_LIST):
            raise ValueError(f"Unknown message-type byte {data[0]}")
        msg_type = _MSG_TYPE_LIST[data[0]]
        if data[1] != PAYLOAD_SIZES[msg_type]:
            raise ValueError(f"{msg_type.value} expects payload length "
                             f"{PAYLOAD_SIZES[msg_type]}, header says {data[1]}")
        if len(data) != HEADER_BYTES + data[1] + BODY_OVERHEAD:
            raise ValueError("Message length does not match its header")
        checksum = int.from_bytes(data[-2:], "little")
        recomputed = crc16(data[:-2])
        if recomputed != checksum:
            raise ValueError(f"Checksum mismatch: expected {checksum:#06x}, "
                             f"computed {recomputed:#06x}")
        src_id, dst_id, seq_no = data[2], data[3], data[4]
        check_addresses(src_id, dst_id)
        if msg_type is MsgType.ACK:
            AckFields.unpack(data[5:-2])
        return Message(msg_type, src_id, dst_id, seq_no, data[5:-2], checksum)

    def ack_fields(self) -> AckFields:
        """The decoded ACK payload. Only valid for ACK messages."""
        if self.msg_type is not MsgType.ACK:
            raise ValueError(f"{self.msg_type.value} is not an ACK")
        return AckFields.unpack(self.payload)

    # -- on-air packet ----------------------------------------------------

    def build_on_air_bits(self) -> str:
        """PREAMBLE + whitened(HEADER x HEADER_REPEATS + BODY x N), as a bit string.

        This is what the QPSK/RRC modulator in synthesis.py turns into IQ.
        """
        raw = self.serialize()
        header = _bytes_to_bits(raw[:HEADER_BYTES])
        body = _bytes_to_bits(raw[HEADER_BYTES:])
        return PREAMBLE_BITS + whiten(header * HEADER_REPEATS
                                      + body * REPEAT_COUNTS[self.msg_type])

    @staticmethod
    def parse_on_air_bits(bits: str) -> "Message":
        """Inverse of build_on_air_bits().

        1. Check the preamble (up to PREAMBLE_MAX_ERRORS wrong bits allowed).
        2. Remove the whitening from everything after it.
        3. Vote the header copies -> message type and payload length.
        4. Use the type to split the body copies, vote them.
        5. Check the CRC over header + body.

        Raises ValueError if any step fails.
        """
        errors = preamble_errors(bits)
        if errors > PREAMBLE_MAX_ERRORS:
            raise ValueError(f"Preamble mismatch ({errors} wrong bits, at most "
                             f"{PREAMBLE_MAX_ERRORS} allowed) -- not a valid on-air packet")
        bits = PREAMBLE_BITS + whiten(bits[len(PREAMBLE_BITS):])
        pos = len(PREAMBLE_BITS)

        h_unit = HEADER_BYTES * 8
        h_len = h_unit * HEADER_REPEATS
        if len(bits) < pos + h_len:
            raise ValueError("Packet too short to hold a header")
        header = _bits_to_bytes(_majority_vote(bits[pos:pos + h_len], h_unit, HEADER_REPEATS))
        pos += h_len

        if header[0] >= len(_MSG_TYPE_LIST):
            raise ValueError(f"Unknown message-type byte {header[0]}")
        msg_type = _MSG_TYPE_LIST[header[0]]
        if header[1] != PAYLOAD_SIZES[msg_type]:
            raise ValueError(f"Header says payload length {header[1]}, "
                             f"{msg_type.value} needs {PAYLOAD_SIZES[msg_type]}")

        unit, n = body_bits(msg_type), REPEAT_COUNTS[msg_type]
        if len(bits) - pos != unit * n:
            raise ValueError(f"{msg_type.value} packet should carry {unit * n} body bits, "
                             f"got {len(bits) - pos}")
        body = _bits_to_bytes(_majority_vote(bits[pos:], unit, n))
        return Message.deserialize(header + body)


def make_random_message(
    msg_type: MsgType,
    rng: random.Random,
    src_id: int = 1,
    dst_id: int = 0,
    seq_no: int = 0,
) -> Message:
    """Generate a Message of the given type with a random (but valid-size) payload.

    A random ACK still has a well-formed payload: it names a random non-ACK
    message type and seq_no, result ACCEPTED, and a random clock value.
    """
    if msg_type is MsgType.ACK:
        ref = rng.choice([t for t in _MSG_TYPE_LIST if t is not MsgType.ACK])
        payload = AckFields(ref, rng.randint(0, 255), AckResult.ACCEPTED,
                            rng.randint(0, 2 ** 32 - 1)).pack()
    else:
        payload = bytes(rng.randint(0, 255) for _ in range(PAYLOAD_SIZES[msg_type]))
    return Message(msg_type, src_id, dst_id, seq_no, payload)


def make_ack(
    for_msg: Message,
    src_id: int,
    seq_no: int,
    result: AckResult = AckResult.ACCEPTED,
    time_boot_ms: int = 0,
) -> Message:
    """The ACK that node `src_id` sends back for `for_msg`.

    Goes to the original sender, and names the acknowledged message by its
    type and seq_no (a resend keeps its seq_no, so it is acknowledged the same
    way). `seq_no` is the ACK's own sequence number, from the ACK sender's counter.
    """
    if for_msg.msg_type is MsgType.ACK:
        raise ValueError("an ACK cannot acknowledge another ACK")
    if src_id == for_msg.src_id:
        raise ValueError("a node cannot acknowledge its own message")
    fields = AckFields(for_msg.msg_type, for_msg.seq_no & 0xFF, result, time_boot_ms)
    return Message(MsgType.ACK, src_id, for_msg.src_id, seq_no, fields.pack())


def random_msg_type(rng: random.Random) -> MsgType:
    """Pick a uniformly random message type."""
    return rng.choice(_MSG_TYPE_LIST)
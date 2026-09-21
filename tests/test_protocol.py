"""Protocol round-trip and redundancy tests (Stage 3)."""
import random
import pytest
from swarmrf.protocol.messages import (
    MsgType, Message, PAYLOAD_SIZES, REPEAT_COUNTS, PREAMBLE_BITS,
    make_random_message,
)


def test_single_message_roundtrip():
    rng = random.Random(42)
    for mt in MsgType:
        msg = make_random_message(mt, rng, src_id=1, dst_id=2, seq_no=7)
        back = Message.deserialize(msg.serialize())
        assert back.msg_type == mt and back.payload == msg.payload


def test_corruption_detected():
    rng = random.Random(1)
    raw = bytearray(make_random_message(MsgType.BEACON, rng, 1, 0, 1).serialize())
    raw[4] ^= 0xFF
    with pytest.raises(ValueError):
        Message.deserialize(bytes(raw))


def test_on_air_lengths_are_unique():
    """The bug that was fixed: BEACON and POSITION_REPORT must NOT collide."""
    lengths = {mt: len(make_random_message(mt, random.Random(0), 1, 2, 0).build_on_air_bits())
               for mt in MsgType}
    assert len(set(lengths.values())) == len(lengths), f"length collision: {lengths}"


def test_decoder_never_crashes_and_is_correct():
    rng = random.Random(0)
    for _ in range(500):
        mt = random.choice(list(MsgType))
        msg = make_random_message(mt, rng, 1, 2, rng.randint(0, 255))
        rec = Message.parse_on_air_bits(msg.build_on_air_bits())   # must not raise
        assert rec.msg_type == mt and rec.payload == msg.payload


def test_redundancy_survives_bit_flips():
    rng = random.Random(3)
    msg = make_random_message(MsgType.TASK_ASSIGN, rng, 1, 2, 9)
    bits = list(msg.build_on_air_bits())
    for pos in rng.sample(range(len(PREAMBLE_BITS), len(bits)), 5):
        bits[pos] = "1" if bits[pos] == "0" else "0"
    rec = Message.parse_on_air_bits("".join(bits))
    assert rec.payload == msg.payload

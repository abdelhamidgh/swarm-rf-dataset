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


# ===========================================================================
# v3 tests -- protocol review, points 1 (odd repeats), 4 (header first) and
# 8 (CRC-16). Everything above this line is unchanged from v2.
# ===========================================================================
from swarmrf.config import Config                                    # noqa: E402
from swarmrf.protocol.messages import (                              # noqa: E402
    HEADER_BYTES, HEADER_REPEATS, body_bits, crc16, on_air_bits, on_air_ms,
)

HEADER_START = len(PREAMBLE_BITS)
BODY_START = HEADER_START + HEADER_BYTES * 8 * HEADER_REPEATS


def _flip(bits, i):
    bits[i] = "1" if bits[i] == "0" else "0"


def _packet(mt, seed=0):
    msg = make_random_message(mt, random.Random(seed), src_id=1, dst_id=2, seq_no=seed % 256)
    return msg, list(msg.build_on_air_bits())


# ---- point 8: CRC-16 ------------------------------------------------------

def test_crc16_is_mavlinks_crc():
    """Standard check value for CRC-16/MCRF4XX, the CRC MAVLink uses."""
    assert crc16(b"123456789") == 0x6F91


@pytest.mark.parametrize("mt", list(MsgType))
def test_crc16_catches_every_one_and_two_bit_error(mt):
    raw = make_random_message(mt, random.Random(1), 1, 2, 3).serialize()
    bits = int.from_bytes(raw, "big")
    n = len(raw) * 8
    for i in range(n):
        for j in range(i, n):
            bad = bits ^ (1 << i) ^ ((1 << j) if j != i else 0)
            with pytest.raises(ValueError):
                Message.deserialize(bad.to_bytes(len(raw), "big"))


def test_checksum_is_two_bytes_low_byte_first():
    msg = make_random_message(MsgType.ACK, random.Random(2), 1, 2, 3)
    raw = msg.serialize()
    assert raw[-2:] == msg.checksum.to_bytes(2, "little")
    assert crc16(raw[:-2]) == msg.checksum


# ---- point 1: odd repeat counts, no vote ties ------------------------------

def test_all_repeat_counts_are_odd():
    assert all(n % 2 == 1 for n in REPEAT_COUNTS.values())
    assert HEADER_REPEATS % 2 == 1


@pytest.mark.parametrize("mt", list(MsgType))
def test_just_under_half_the_copies_wrong_is_always_recovered(mt):
    """Regression for the tie bug: with N=10 and 5 wrong copies the old code
    lost about half the packets. Now (N-1)/2 wrong copies must never matter."""
    n, unit = REPEAT_COUNTS[mt], body_bits(mt)
    for seed in range(50):
        msg, bits = _packet(mt, seed)
        for pos in (0, unit // 2, unit - 1):              # first, middle, last body bit
            for copy in range((n - 1) // 2):
                _flip(bits, BODY_START + copy * unit + pos)
        rec = Message.parse_on_air_bits("".join(bits))
        assert rec.payload == msg.payload and rec.msg_type == mt


@pytest.mark.parametrize("mt", list(MsgType))
def test_more_than_half_wrong_is_rejected_not_misread(mt):
    """When the vote really is lost, the CRC must reject the packet."""
    n, unit = REPEAT_COUNTS[mt], body_bits(mt)
    msg, bits = _packet(mt, 4)
    for copy in range((n + 1) // 2):
        _flip(bits, BODY_START + copy * unit + 30)
    with pytest.raises(ValueError):
        Message.parse_on_air_bits("".join(bits))


# ---- point 4: type read from the header, not guessed from length ----------

def test_header_carries_type_and_length():
    for i, mt in enumerate(MsgType):
        raw = make_random_message(mt, random.Random(0), 1, 2, 0).serialize()
        assert raw[0] == i and raw[1] == PAYLOAD_SIZES[mt]


@pytest.mark.parametrize("mt", list(MsgType))
def test_header_is_as_robust_as_the_weakest_body(mt):
    """Losing the header loses the packet, so it must survive at least as much
    damage as the least-repeated body: (min N - 1)/2 whole copies wrecked."""
    wrecked = (min(REPEAT_COUNTS.values()) - 1) // 2      # 3 copies with TASK_ASSIGN's N=7
    msg, bits = _packet(mt, 5)
    for copy in range(wrecked):
        for pos in range(HEADER_BYTES * 8):
            _flip(bits, HEADER_START + copy * HEADER_BYTES * 8 + pos)
    rec = Message.parse_on_air_bits("".join(bits))
    assert rec.msg_type == mt and rec.payload == msg.payload


def test_a_tie_would_lose_packets():
    """Why counts must be odd: with an even count and exactly half the copies
    wrong, the vote ties. Shown here on a hand-made even count."""
    from swarmrf.protocol.messages import _majority_vote
    copies = ["1"] * 5 + ["0"] * 5                        # true bit 1, half the copies wrong
    assert _majority_vote("".join(copies), 1, 10) == "0"  # tie -> wrong answer
    assert _majority_vote("".join(copies[:9]), 1, 9) == "1"  # odd count: 5 vs 4 -> right


def test_header_saying_another_type_is_rejected():
    """Rewrite every header copy so it names a different (valid) type with its
    correct length. The body length then no longer fits, so the decoder must
    raise -- never return a message of the wrong type."""
    from swarmrf.protocol.messages import whiten
    msg, bits = _packet(MsgType.BEACON, 6)
    plain = list(whiten("".join(bits[HEADER_START:])))    # undo whitening to edit the header
    fake = format(list(MsgType).index(MsgType.ACK), "08b") + format(PAYLOAD_SIZES[MsgType.ACK], "08b")
    for copy in range(HEADER_REPEATS):
        plain[copy * 16:copy * 16 + 16] = list(fake)
    forged = PREAMBLE_BITS + whiten("".join(plain))
    # sanity: the forged header really decodes as ACK (so the test checks the right thing)
    from swarmrf.protocol.messages import _majority_vote
    h = _majority_vote(whiten(forged[HEADER_START:])[:16 * HEADER_REPEATS], 16, HEADER_REPEATS)
    assert h == fake
    with pytest.raises(ValueError, match="body bits"):
        Message.parse_on_air_bits(forged)


def test_truncated_or_padded_packet_is_rejected():
    _, bits = _packet(MsgType.POSITION_REPORT, 7)
    s = "".join(bits)
    for bad in (s[:-8], s + "0" * 8, s[:BODY_START - 1]):
        with pytest.raises(ValueError):
            Message.parse_on_air_bits(bad)


def test_decoder_does_not_need_unique_lengths(monkeypatch):
    """Point 4's purpose: give two types the SAME total length and the decoder
    must still tell them apart, because the type comes from the header."""
    import swarmrf.protocol.messages as m
    # The v2 collision: 72-bit BEACON body x 17 == 136-bit POSITION_REPORT body x 9.
    monkeypatch.setitem(m.REPEAT_COUNTS, MsgType.BEACON, 17)          # 72 x 17 = 1224
    monkeypatch.setitem(m.REPEAT_COUNTS, MsgType.POSITION_REPORT, 9)  # 136 x 9 = 1224
    assert m.on_air_bits(MsgType.BEACON) == m.on_air_bits(MsgType.POSITION_REPORT)
    for mt in (MsgType.BEACON, MsgType.POSITION_REPORT):
        msg = make_random_message(mt, random.Random(8), 1, 2, 9)
        rec = Message.parse_on_air_bits(msg.build_on_air_bits())
        assert rec.msg_type == mt and rec.payload == msg.payload


# ---- durations still fit the pipeline --------------------------------------

@pytest.mark.parametrize("mt", list(MsgType))
def test_duration_fits_gap_budget(mt):
    """0.2 ms floor of the validated envelope; packet + 0.1 ms margin on each
    side must fit the smallest gap Member 1's gap finder keeps."""
    cfg = Config()
    ms = on_air_ms(mt, symbol_rate=cfg.fs_hz / cfg.sps)
    assert 0.2 <= ms
    assert ms + 2 * 0.1 <= cfg.min_gap_ms


def test_durations_stay_close_together():
    """Point 10: types must not be told apart by duration alone."""
    ms = [on_air_ms(mt) for mt in MsgType]
    assert max(ms) - min(ms) < 0.06


def test_synthesis_packet_length_matches_protocol():
    """End-to-end: the IQ burst synthesis.py makes is exactly the protocol's length."""
    import numpy as np
    from swarmrf.synthesis import generate_packet
    cfg = Config()
    for seed in range(20):
        iq, name = generate_packet(cfg, np.random.default_rng(seed), cfg.fs_hz)
        mt = MsgType(name)
        assert len(iq) == on_air_bits(mt) // 2 * cfg.sps


# ===========================================================================
# v3.1 tests -- protocol review, point 3 (whitening).
# ===========================================================================
from swarmrf.protocol.messages import whiten, whitening_bits     # noqa: E402


def _spectral_lines_db(bitstr):
    """How far the strongest spectral lines rise above the typical level inside
    the signal's band, after the same QPSK/RRC shaping synthesis.py uses."""
    import numpy as np
    from swarmrf.synthesis import _qpsk_shape
    cfg = Config()
    iq = _qpsk_shape(np.array([int(c) for c in bitstr]), cfg.sps, cfg.rrc_beta)
    spec = np.abs(np.fft.fft(iq, 1 << 18)) ** 2
    band = spec[np.abs(np.fft.fftfreq(1 << 18)) < 0.5 / cfg.sps]
    return 10 * np.log10(np.percentile(band, 99.9) / np.median(band))


def test_whitening_stream_is_maximal_length():
    """x^7 + x^4 + 1 is primitive: the stream repeats only after 127 bits and
    each period holds 64 ones and 63 zeros."""
    s = whitening_bits(127 * 2)
    assert s[:127] == s[127:]
    assert s[:127].count("1") == 64
    # 127 different 7-bit windows in one period -> it cannot repeat any sooner
    windows = {s[i:i + 7] for i in range(127)}            # every non-zero 7-bit pattern once
    assert len(windows) == 127 and "0000000" not in windows


def test_whitening_undoes_itself():
    rng = random.Random(9)
    for n in (1, 16, 127, 128, 2000):
        x = "".join(rng.choice("01") for _ in range(n))
        assert whiten(whiten(x)) == x


@pytest.mark.parametrize("mt", list(MsgType))
def test_preamble_untouched_and_no_extra_airtime(mt):
    s = make_random_message(mt, random.Random(1), 1, 2, 3).build_on_air_bits()
    assert s.startswith(PREAMBLE_BITS)
    assert len(s) == on_air_bits(mt)


@pytest.mark.parametrize("mt", list(MsgType))
def test_repeated_copies_differ_on_air(mt):
    """The point of whitening: no two copies look the same on the channel."""
    s = make_random_message(mt, random.Random(2), 1, 2, 3).build_on_air_bits()
    h = [s[HEADER_START + k * 16:HEADER_START + (k + 1) * 16] for k in range(HEADER_REPEATS)]
    u = body_bits(mt)
    b = [s[BODY_START + k * u:BODY_START + (k + 1) * u] for k in range(REPEAT_COUNTS[mt])]
    assert len(set(h)) == HEADER_REPEATS
    assert len(set(b)) == REPEAT_COUNTS[mt]


def test_one_flipped_bit_on_air_is_one_flipped_bit_after_dewhitening():
    """Whitening must not spread errors, or the majority vote would get worse."""
    s = make_random_message(MsgType.TASK_ASSIGN, random.Random(3), 1, 2, 3).build_on_air_bits()
    for i in (HEADER_START, BODY_START, len(s) - 1):
        bad = list(s); _flip(bad, i)
        diff = [a != b for a, b in zip(whiten(s[HEADER_START:]), whiten("".join(bad)[HEADER_START:]))]
        assert sum(diff) == 1 and diff[i - HEADER_START]


@pytest.mark.parametrize("mt", list(MsgType))
def test_whitening_removes_spectral_lines(mt):
    """Identical repeated copies put lines 21-30 dB above the band's typical
    level; whitened packets must look like random bits (about 10 dB)."""
    for seed in range(5):
        s = make_random_message(mt, random.Random(seed), 1, 2, seed).build_on_air_bits()
        plain = PREAMBLE_BITS + whiten(s[HEADER_START:])  # the same packet without whitening
        assert _spectral_lines_db(plain) > 18             # the measurement does see the problem
        assert _spectral_lines_db(s) < 13


# ===========================================================================
# v3.2 tests -- protocol review, point 9 (preamble).
# ===========================================================================
from swarmrf.protocol.messages import (                              # noqa: E402
    BARKER_13, PREAMBLE_MAX_ERRORS, preamble_errors,
)

OLD_PREAMBLE = "11010010111001011101001011100101"     # v3.1: one 16-bit pattern written twice
AGREED_TOLERANCE = 3     # protocol review: accept the preamble with up to 3 wrong bits


def _waveform_sidelobe(bits):
    """Receiver's view: slide the shaped preamble over itself one symbol at a
    time; return the best misaligned match as a fraction of the aligned match."""
    import numpy as np
    from swarmrf.synthesis import _qpsk_shape
    cfg = Config()
    w = _qpsk_shape(np.array([int(c) for c in bits]), cfg.sps, cfg.rrc_beta)
    peak = abs(np.vdot(w, w))
    return max(abs(np.vdot(w[:len(w) - k], w[k:]))
               for k in range(cfg.sps, len(w), cfg.sps)) / peak


def test_preamble_is_barker_13():
    """Barker property: every misaligned match of the chips is at most 1 (of 13)."""
    assert len(BARKER_13) == 13
    for k in range(1, 13):
        assert abs(sum(a * b for a, b in zip(BARKER_13, BARKER_13[k:]))) <= 1
    pairs = [PREAMBLE_BITS[i:i + 2] for i in range(0, len(PREAMBLE_BITS), 2)]
    assert pairs == ["00" if c > 0 else "10" for c in BARKER_13]


def test_preamble_symbols_are_exact_opposites():
    """'00' and '10' must land on opposite QPSK points in synthesis.py, or the
    Barker property is lost after modulation."""
    import numpy as np
    from swarmrf.synthesis import _qpsk_shape
    a = _qpsk_shape(np.array([0, 0] * 8), 1, 0.35)
    b = _qpsk_shape(np.array([1, 0] * 8), 1, 0.35)
    assert np.allclose(a, -b)


def test_preamble_matches_sharply_on_the_waveform():
    assert _waveform_sidelobe(OLD_PREAMBLE) > 0.4      # the old problem is visible (~48%)
    assert _waveform_sidelobe(PREAMBLE_BITS) < 0.2     # Barker-13: ~13.5%


@pytest.mark.parametrize("mt", list(MsgType))
@pytest.mark.parametrize("wrong", range(AGREED_TOLERANCE + 1))
def test_preamble_with_a_few_wrong_bits_is_accepted(mt, wrong):
    rng = random.Random(wrong)
    msg, bits = _packet(mt, 10 + wrong)
    for i in rng.sample(range(len(PREAMBLE_BITS)), wrong):
        _flip(bits, i)
    assert preamble_errors("".join(bits)) == wrong
    rec = Message.parse_on_air_bits("".join(bits))
    assert rec.msg_type == mt and rec.payload == msg.payload


def test_preamble_with_too_many_wrong_bits_is_rejected():
    rng = random.Random(11)
    for trial in range(20):
        _, bits = _packet(MsgType.BEACON, trial)
        for i in rng.sample(range(len(PREAMBLE_BITS)), AGREED_TOLERANCE + 1):
            _flip(bits, i)
        with pytest.raises(ValueError, match="Preamble"):
            Message.parse_on_air_bits("".join(bits))


def test_random_bits_almost_never_pass_as_a_preamble():
    """Exact chance is (1 + 26 + 325 + 2600) / 2**26 = 4.4e-5 per try."""
    from math import comb
    n = len(PREAMBLE_BITS)
    exact = sum(comb(n, k) for k in range(PREAMBLE_MAX_ERRORS + 1)) / 2 ** n
    assert exact < 1e-4
    rng = random.Random(12)
    tries = 100_000
    hits = sum(preamble_errors("".join(rng.choice("01") for _ in range(n))) <= PREAMBLE_MAX_ERRORS
               for _ in range(tries))
    assert hits < 20                                    # expected about 4


def test_too_short_input_is_rejected():
    for bad in ("", PREAMBLE_BITS[:10]):
        with pytest.raises(ValueError):
            Message.parse_on_air_bits(bad)


# ---------------------------------------------------------------------------
# v3.3 tests -- Protocol_Remaining_Updates, Stage A: item 1 (ACK fields) and
# item 2 (addressing for a flat swarm).
# ---------------------------------------------------------------------------
from swarmrf.protocol import (
    BROADCAST_ID, GCS_ID, MAX_DRONE_ID, AckResult, AckFields, make_ack, check_addresses,
)


# ---- item 2: addressing ----------------------------------------------------

def test_addressing_follows_the_mavlink_convention():
    assert (BROADCAST_ID, GCS_ID, MAX_DRONE_ID) == (0, 255, 254)


def test_traffic_uses_the_same_ids_as_the_protocol():
    """traffic.py defined its own ids before Stage A; they must not drift apart."""
    from swarmrf import traffic
    assert traffic.BROADCAST_ID == BROADCAST_ID and traffic.GCS_ID == GCS_ID


@pytest.mark.parametrize("mt", list(MsgType))
@pytest.mark.parametrize("src,dst", [(GCS_ID, 3), (3, GCS_ID), (1, BROADCAST_ID),
                                     (GCS_ID, BROADCAST_ID), (MAX_DRONE_ID, 1)])
def test_gcs_and_broadcast_survive_the_air(mt, src, dst):
    msg = make_random_message(mt, random.Random(5), src, dst, 9)
    rec = Message.parse_on_air_bits(msg.build_on_air_bits())
    assert (rec.src_id, rec.dst_id, rec.seq_no, rec.payload) == (src, dst, 9, msg.payload)


@pytest.mark.parametrize("src,dst", [(BROADCAST_ID, 1), (256, 1), (-1, 1), (1, 256), (1, -1)])
def test_bad_addresses_are_rejected_not_cut_to_one_byte(src, dst):
    """v3.2 silently did `id & 0xFF`, so 256 became 0 (= broadcast)."""
    with pytest.raises(ValueError):
        make_random_message(MsgType.BEACON, random.Random(0), src, dst, 0).serialize()


def test_received_packet_from_broadcast_id_is_rejected():
    """A packet claiming to come from 0 (everyone) is invalid even with a correct CRC."""
    data = bytearray(make_random_message(MsgType.BEACON, random.Random(0), 1, 2, 0).serialize())
    data[2] = BROADCAST_ID
    data[-2:] = crc16(bytes(data[:-2])).to_bytes(2, "little")
    with pytest.raises(ValueError, match="src_id"):
        Message.deserialize(bytes(data))


def test_check_addresses_accepts_every_valid_pair():
    for src in (1, 2, MAX_DRONE_ID, GCS_ID):
        for dst in (BROADCAST_ID, 1, MAX_DRONE_ID, GCS_ID):
            check_addresses(src, dst)


# ---- item 1: ACK fields ----------------------------------------------------

def test_result_codes_are_mavlinks_mav_result_values():
    assert {r.name: int(r) for r in AckResult} == {
        "ACCEPTED": 0, "TEMPORARILY_REJECTED": 1, "DENIED": 2, "UNSUPPORTED": 3,
        "FAILED": 4, "IN_PROGRESS": 5, "CANCELLED": 6}


def test_ack_payload_layout():
    """[ref_msg_type][ref_seq_no][result][time_boot_ms, 4 bytes, low byte first]"""
    f = AckFields(MsgType.TASK_ASSIGN, 42, AckResult.IN_PROGRESS, 0x01020304)
    raw = f.pack()
    assert len(raw) == PAYLOAD_SIZES[MsgType.ACK] == 7
    assert raw == bytes([list(MsgType).index(MsgType.TASK_ASSIGN), 42, 5, 4, 3, 2, 1])
    assert AckFields.unpack(raw) == f


def test_ack_clock_wraps_like_a_uint32():
    f = AckFields(MsgType.BEACON, 0, AckResult.ACCEPTED, 2 ** 32 + 7)
    assert AckFields.unpack(f.pack()).time_boot_ms == 7


@pytest.mark.parametrize("ref", [t for t in MsgType if t is not MsgType.ACK])
@pytest.mark.parametrize("result", list(AckResult))
def test_ack_answers_its_message_over_the_air(ref, result):
    cmd = make_random_message(ref, random.Random(3), GCS_ID, 4, 77)
    ack = make_ack(cmd, src_id=4, seq_no=12, result=result, time_boot_ms=123456)
    assert (ack.msg_type, ack.src_id, ack.dst_id, ack.seq_no) == (MsgType.ACK, 4, GCS_ID, 12)
    rec = Message.parse_on_air_bits(ack.build_on_air_bits())
    assert rec.ack_fields() == AckFields(ref, 77, result, 123456)


def test_ack_to_a_broadcast_goes_back_to_its_sender():
    warn = make_random_message(MsgType.COLLISION_WARNING, random.Random(1), 2, BROADCAST_ID, 5)
    assert make_ack(warn, src_id=3, seq_no=0).dst_id == 2


def test_a_resend_is_acknowledged_by_the_same_seq_no():
    cmd = make_random_message(MsgType.TASK_ASSIGN, random.Random(4), 1, 2, 30)
    resend = Message(cmd.msg_type, cmd.src_id, cmd.dst_id, cmd.seq_no, cmd.payload)
    assert make_ack(cmd, 2, 0).ack_fields() == make_ack(resend, 2, 0).ack_fields()


def test_make_ack_rejects_nonsense():
    cmd = make_random_message(MsgType.TASK_ASSIGN, random.Random(0), 1, 2, 0)
    with pytest.raises(ValueError, match="own"):
        make_ack(cmd, src_id=1, seq_no=0)                       # acknowledging yourself
    with pytest.raises(ValueError, match="another ACK"):
        make_ack(make_ack(cmd, 2, 0), src_id=1, seq_no=1)       # ACK of an ACK


@pytest.mark.parametrize("byte,value,why", [(0, 99, "unknown message-type"),
                                            (0, list(MsgType).index(MsgType.ACK), "another ACK"),
                                            (2, 7, "result code")])
def test_malformed_ack_is_rejected_even_with_a_correct_crc(byte, value, why):
    cmd = make_random_message(MsgType.TASK_ASSIGN, random.Random(0), 1, 2, 0)
    data = bytearray(make_ack(cmd, 2, 0).serialize())
    data[5 + byte] = value                                      # payload starts at byte 5
    data[-2:] = crc16(bytes(data[:-2])).to_bytes(2, "little")
    with pytest.raises(ValueError, match=why):
        Message.deserialize(bytes(data))


def test_ack_fields_only_on_acks():
    with pytest.raises(ValueError, match="not an ACK"):
        make_random_message(MsgType.BEACON, random.Random(0), 1, 2, 0).ack_fields()


def test_random_acks_are_well_formed():
    """synthesis.py and traffic.py make ACKs with make_random_message: they must decode."""
    rng = random.Random(8)
    for _ in range(500):
        ack = make_random_message(MsgType.ACK, rng, 1, 2, rng.randint(0, 255))
        f = Message.parse_on_air_bits(ack.build_on_air_bits()).ack_fields()
        assert f.ref_msg_type is not MsgType.ACK and f.result is AckResult.ACCEPTED


def test_longer_ack_still_fits_the_duration_window():
    assert REPEAT_COUNTS[MsgType.ACK] % 2 == 1
    assert 0.20 <= on_air_ms(MsgType.ACK) <= 0.26
    assert on_air_bits(MsgType.ACK) == 26 + 16 * 7 + (7 + 5) * 8 * 13      # 1386 bits, 0.231 ms
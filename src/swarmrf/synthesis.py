"""Stage 4 — Message synthesis + injection  (Members 2 / C).

Turn protocol messages into baseband IQ bursts and insert them into a subset of
the silent gaps.

Clean stage: messages are inserted with one fixed power and no added noise.
Noise, SNR and radio impairments are applied later, in a separate stage, on
top of this validated clean output.
"""
import random
import numpy as np

from .protocol.messages import MsgType, make_random_message

RANDOM_PACKET_S = 0.2e-3   # random-bit packets last as long as a real protocol message


def rrc_taps(beta, sps, span_symbols=8):
    """Root-raised-cosine filter taps (narrowband, distinguishable from bursts)."""
    N = span_symbols * sps
    t = np.arange(-N / 2, N / 2 + 1) / sps
    taps = np.zeros_like(t)
    for i, ti in enumerate(t):
        if ti == 0.0:
            taps[i] = 1.0 - beta + 4 * beta / np.pi
        elif beta != 0 and abs(ti) == 1 / (4 * beta):
            taps[i] = (beta / np.sqrt(2)) * (
                (1 + 2 / np.pi) * np.sin(np.pi / (4 * beta))
                + (1 - 2 / np.pi) * np.cos(np.pi / (4 * beta)))
        else:
            num = np.sin(np.pi * ti * (1 - beta)) + 4 * beta * ti * np.cos(np.pi * ti * (1 + beta))
            den = np.pi * ti * (1 - (4 * beta * ti) ** 2)
            taps[i] = num / den
    return (taps / np.sqrt(np.sum(taps ** 2))).astype(np.float32)


def _qpsk_shape(bits, sps, beta):
    """Map a bit array to QPSK symbols and RRC pulse-shape -> unit-power IQ."""
    if len(bits) % 2:
        bits = np.append(bits, 0)
    idx = bits.reshape(-1, 2)[:, 0] * 2 + bits.reshape(-1, 2)[:, 1]
    const = np.array([1 + 1j, -1 + 1j, -1 - 1j, 1 - 1j]) / np.sqrt(2)
    symbols = const[idx]
    up = np.zeros(len(symbols) * sps, dtype=np.complex64)
    up[::sps] = symbols
    pulse = np.convolve(up, rrc_taps(beta, sps), mode="same").astype(np.complex64)
    p = np.mean(np.abs(pulse) ** 2)
    return pulse / np.sqrt(p) if p > 0 else pulse


def generate_packet(cfg, rng, fs, src_id=1, dst_id=2, seq_no=0):
    """Make one inter-drone packet -> (iq_burst, msg_type_name).

    Real protocol message (default) from drone `src_id` to drone `dst_id`, or a
    random-bit QPSK burst of the same length (~0.2 ms). Clean: no frequency
    drift or other impairments (those belong to the later noise stage).
    Returns unit average power.
    """
    if cfg.use_real_messages:
        std_rng = random.Random(int(rng.integers(0, 1_000_000)))
        mt = std_rng.choice(list(MsgType))
        msg = make_random_message(mt, std_rng, src_id=src_id, dst_id=dst_id, seq_no=seq_no)
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        name = mt.value
    else:
        nsym = int(RANDOM_PACKET_S * fs / cfg.sps)          # same length as a real message
        bits = rng.integers(0, 2, size=nsym * 2)
        name = "RANDOM_QPSK"

    return _qpsk_shape(bits, cfg.sps, cfg.rrc_beta), name


def gap_background_power(iq, s, e):
    """Natural background power inside a silent gap (what the receiver hears
    there). Logged for information only -- the later noise stage uses it."""
    return float(np.mean(np.abs(iq[s:e]) ** 2)) + 1e-12


def synthesize_and_insert(combined_iq, gap_list, cfg, rng, fs, chain=None):
    """Insert protocol messages into a subset of the silent gaps (CLEAN).

    Clean means: no noise is added and every message has the same, fixed
    power (cfg.msg_power). Signals add up in the air, so inserting a message
    is simply adding its samples onto the stream.

    TDMA applies to the MESSAGES only: time is cut into slots of cfg.slot_ms,
    alternating drone 1, drone 2, drone 1, ... from sample 0. A drone's message
    must sit inside a silent gap AND inside its own slot; otherwise it is skipped
    (`outside_slot`). The slot owner is the sender.

    Returns (injected_iq, insertion_log). The insertion log is the ground
    truth: one record per gap, saying whether a message went in (and if not,
    why: not_selected / gap_too_short / did_not_fit / outside_slot), the slot
    and its owner, and if inserted: type, sender, receiver, sequence number,
    exact position, power, and the gap's background power.
    """
    iq = combined_iq.copy()
    margin = int(0.1e-3 * fs)          # keep 0.1 ms away from the gap edges
    if chain is None:                  # Phase A message chain (all steps off by default:
        from .realism import MessageChain   # then it is exactly sqrt(msg_power) * packet)
        chain = MessageChain(cfg, fs)
    slot_len = int(cfg.slot_ms * 1e-3 * fs)
    seq = {1: 0, 2: 0}                 # each drone counts its own messages (like a real radio)
    insertions = []

    for gi, gap in enumerate(gap_list):
        s, e = int(gap["start_sample"]), int(gap["end_sample"])
        a, b = s + margin, e - margin  # where a message may go inside this gap
        rec = {"gap_id": gi, "gap_start": s, "gap_end": e, "inserted": False}

        if rng.random() >= cfg.insert_prob:
            rec["skip_reason"] = "not_selected"          # the coin said no
        elif b <= a:
            rec["skip_reason"] = "gap_too_short"         # no room after the margins
        else:
            # TDMA for messages: slot k belongs to drone 1 if k is even, drone 2 if odd.
            spot = int(rng.integers(a, b))               # random spot in the gap ...
            k = spot // slot_len                         # ... decides whose slot (turn) it is
            src = 1 if k % 2 == 0 else 2
            dst = 2 if src == 1 else 1
            lo = max(a, k * slot_len)                    # the part of the gap inside
            hi = min(b, (k + 1) * slot_len)              # the sender's own slot
            packet, name = generate_packet(cfg, rng, fs, src, dst, seq[src] % 256)
            plen = len(packet)
            rec.update({"slot_index": k, "slot_owner": src})
            if plen > b - a:
                rec["skip_reason"] = "did_not_fit"       # longer than the whole gap
            elif plen > hi - lo:
                rec["skip_reason"] = "outside_slot"      # fits the gap, not the sender's slot
            else:
                background = gap_background_power(iq, s, e)
                offset = lo + int(rng.integers(0, hi - lo - plen + 1))
                add, info = chain.apply(packet, src, dst_id=dst, start=offset)
                iq[offset:offset + plen] += add
                rec.update({"inserted": True, "skip_reason": "",
                            "msg_type": name, "src_id": src, "dst_id": dst,
                            "seq_no": seq[src] % 256,
                            "pkt_start": int(offset), "pkt_end": int(offset + plen),
                            "gap_background_power": background, **info})
                seq[src] += 1
        insertions.append(rec)

    return iq, insertions

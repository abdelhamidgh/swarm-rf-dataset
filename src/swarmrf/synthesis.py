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


def generate_packet(cfg, rng, fs):
    """Make one inter-drone packet -> (iq_burst, msg_type_name).

    Real protocol message (default) or a random-bit QPSK burst. Clean: no
    frequency drift or other impairments (those belong to the later noise
    stage). Returns unit average power.
    """
    if cfg.use_real_messages:
        std_rng = random.Random(int(rng.integers(0, 1_000_000)))
        mt = std_rng.choice(list(MsgType))
        msg = make_random_message(mt, std_rng, src_id=1, dst_id=2)
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        name = mt.value
    else:
        dur = rng.uniform(cfg.packet_min_ms * 1e-3 if hasattr(cfg, "packet_min_ms") else 0.2e-3,
                          0.5e-3)
        nsym = max(4, int(dur * fs / cfg.sps))
        bits = rng.integers(0, 2, size=nsym * 2)
        name = "RANDOM_QPSK"

    return _qpsk_shape(bits, cfg.sps, cfg.rrc_beta), name


def gap_background_power(iq, s, e):
    """Natural background power inside a silent gap (what the receiver hears
    there). Logged for information only -- the later noise stage uses it."""
    return float(np.mean(np.abs(iq[s:e]) ** 2)) + 1e-12


def synthesize_and_insert(combined_iq, gap_list, cfg, rng, fs):
    """Insert protocol messages into a subset of the silent gaps (CLEAN).

    Clean means: no noise is added and every message has the same, fixed
    power (cfg.msg_power). Signals add up in the air, so inserting a message
    is simply adding its samples onto the stream.

    Returns (injected_iq, insertion_log). The insertion log is the ground
    truth: one record per gap, saying whether a message went in and, if so,
    its type, exact position, power, and the gap's natural background power.
    """
    iq = combined_iq.copy()
    margin = int(0.1e-3 * fs)          # keep 0.1 ms away from the gap edges
    amp = np.sqrt(cfg.msg_power)       # power = amplitude squared
    insertions = []

    for gi, gap in enumerate(gap_list):
        s, e = int(gap["start_sample"]), int(gap["end_sample"])
        usable = (e - s) - 2 * margin
        rec = {"gap_id": gi, "gap_start": s, "gap_end": e, "inserted": False}

        if rng.random() < cfg.insert_prob and usable > 0:
            packet, name = generate_packet(cfg, rng, fs)
            plen = len(packet)
            if plen <= usable:
                background = gap_background_power(iq, s, e)
                offset = s + margin + int(rng.integers(0, usable - plen + 1))
                iq[offset:offset + plen] += (amp * packet).astype(np.complex64)
                rec.update({"inserted": True, "msg_type": name,
                            "pkt_start": int(offset), "pkt_end": int(offset + plen),
                            "msg_power": float(cfg.msg_power),
                            "gap_background_power": background})
        insertions.append(rec)

    return iq, insertions

"""Stage 4 — Message synthesis + injection  (Members 2 / C).

Turn protocol messages into baseband IQ bursts and inject them into a subset of
the silent gaps at controlled, correctly-referenced SNRs.

SNR fix: every packet is scaled against ONE consistent noise-floor power (the
same floor added to the stream), so the logged snr_db is the SNR the packet
actually has -- not the power of whatever sat next to the gap.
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


def generate_packet(cfg, rng, fs, max_cfo_hz=500.0):
    """Make one inter-drone packet -> (iq_burst, msg_type_name).

    Real protocol message (default) or a random-bit QPSK burst. Adds a small
    carrier-frequency offset for realism. Returns unit average power.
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

    pulse = _qpsk_shape(bits, cfg.sps, cfg.rrc_beta)
    # carrier frequency offset (hardware drift)
    cfo = rng.uniform(-max_cfo_hz, max_cfo_hz)
    t = np.arange(len(pulse)) / fs
    pulse = pulse * np.exp(1j * 2 * np.pi * cfo * t).astype(np.complex64)
    p = np.mean(np.abs(pulse) ** 2)
    return (pulse / np.sqrt(p) if p > 0 else pulse), name


def noise_floor_power(combined_iq, noise_frac):
    """One consistent noise-floor power = fraction of active signal power.
    This is the reference every packet's SNR is measured against."""
    return (float(np.mean(np.abs(combined_iq) ** 2)) + 1e-12) * noise_frac


def synthesize_and_insert(combined_iq, gap_list, cfg, rng, fs):
    """Inject packets into a subset of gaps -> (injected_iq, insertion_log).

    insertion_log is the ground truth: one record per gap, marking whether a
    packet went in and (if so) its type, location, and true SNR.
    """
    iq = combined_iq.copy()
    floor_p = noise_floor_power(combined_iq, cfg.noise_frac)
    margin = int(0.1e-3 * fs)
    insertions = []

    for gi, gap in enumerate(gap_list):
        s, e = int(gap["start_sample"]), int(gap["end_sample"])
        usable = (e - s) - 2 * margin
        rec = {"gap_id": gi, "gap_start": s, "gap_end": e, "inserted": False}

        if rng.random() < cfg.insert_prob and usable > 0:
            packet, name = generate_packet(cfg, rng, fs)
            plen = len(packet)
            if plen <= usable:
                offset = s + margin + int(rng.integers(0, usable - plen + 1))
                snr_db = rng.uniform(cfg.snr_min_db, cfg.snr_max_db)
                packet = packet * np.sqrt(floor_p * (10 ** (snr_db / 10)))
                iq[offset:offset + plen] += packet.astype(np.complex64)
                rec.update({"inserted": True, "msg_type": name,
                            "pkt_start": int(offset), "pkt_end": int(offset + plen),
                            "snr_db": float(snr_db)})
        insertions.append(rec)

    if cfg.variant == "hard":
        noise = (rng.standard_normal(len(iq)) + 1j * rng.standard_normal(len(iq))).astype(np.complex64)
        iq = iq + noise * np.sqrt(floor_p / 2)

    return iq, insertions

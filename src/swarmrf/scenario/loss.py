"""Packet loss between nodes  (owner: Member 3, Abdelhamid). Layer B8.

Whether the addressed node decodes a message. It changes only who hears what (ACKs, resends,
labels), never the recorded IQ.

1. Link SNR (Es/N0 at the receiving node, dB):
       Es/N0 = P_tx - PL(d) + S + F - (-174 + 10 log10(R_s) + NF)
   PL = free space at 1 m + 10 n log10(d) (n = cfg.a2a_ple, 2 = free space), S = B2 shadowing of
   the link, F = B3 fading power, R_s = fs / sps.
2. Packet error rate, exact for OUR receiver (protocol.Message.parse_on_air_bits):
   per symbol, I and Q are wrong independently with p = Q(sqrt(Es/N0)). Our QPSK mapping is NOT
   Gray (00->1+j, 01->-1+j, 10->-1-j, 11->1-j): bit b0 is wrong when Q is wrong, b1 when exactly
   one of I, Q is wrong (BER 1.5p - p^2). The receiver accepts the preamble with <= 3 wrong bits,
   majority-votes the header and body copies (one bit's copies are in different symbols, so
   independent; b0 and b1 of one symbol position are not), then checks the CRC (a wrong voted bit
   always fails; the CRC misses 2^-16 of them, neglected).
3. A draw against the PER.

Sources: ETSI EN 300 328 (power), USRP B210 / AD9361 (NF), Khawaja et al. 2019 and Liu et al. 2019
(air-to-air path loss). Validation: docs/validation/B8_loss.md.
"""
import math
from functools import lru_cache

import numpy as np

from ..protocol.messages import (HEADER_BYTES, HEADER_REPEATS, PREAMBLE_BITS, PREAMBLE_MAX_ERRORS,
                                 REPEAT_COUNTS, MsgType, body_bits)

LOSS_MODELS = ("off", "a2a_qpsk")
C = 299_792_458.0


def q_func(x):
    return 0.5 * math.erfc(x / math.sqrt(2))


def symbol_error_p(esn0_db):
    """Per-dimension (I or Q) decision error of coherent QPSK: p = Q(sqrt(Es/N0))."""
    return q_func(math.sqrt(10 ** (esn0_db / 10)))


def ber_our_mapping(p):
    """Bit error rate of our (non-Gray) mapping: b0 wrong w.p. p, b1 w.p. 2p(1-p)."""
    return 1.5 * p - p * p


def preamble_ok(p, n_bits=len(PREAMBLE_BITS), max_errors=PREAMBLE_MAX_ERRORS):
    """P(at most max_errors wrong preamble bits). Per symbol: 0 wrong bits (1-p)^2, 1 wrong bit
    p (I only -> b1; both -> b0), 2 wrong bits p(1-p) (Q only)."""
    dist = np.array([1.0])
    per_symbol = np.array([(1 - p) ** 2, p, p * (1 - p)])
    for _ in range(n_bits // 2):
        dist = np.convolve(dist, per_symbol)
    return float(dist[:max_errors + 1].sum())


def voted_pair_ok(p, n):
    """P(both majority-voted bits of one symbol position are right) over n independent copies.
    Per copy: right (1-p)^2; Q only p(1-p) -> b0, b1 wrong; I only p(1-p) -> b1 wrong;
    both p^2 -> b0 wrong."""
    w = ((1 - p) ** 2, p * (1 - p), p * (1 - p), p * p)
    t = (n - 1) // 2
    total = 0.0
    for b in range(n + 1):                 # Q only
        for c in range(n + 1 - b):         # I only
            for d in range(n + 1 - b - c):  # both
                a = n - b - c - d
                if b + d <= t and b + c <= t:
                    multi = math.factorial(n) // (math.factorial(a) * math.factorial(b)
                                                  * math.factorial(c) * math.factorial(d))
                    total += multi * w[0] ** a * w[1] ** b * w[2] ** c * w[3] ** d
    return total


@lru_cache(maxsize=65536)
def _per_cached(esn0_db_rounded, msg_type):
    return packet_error_rate_exact(esn0_db_rounded, msg_type)


def packet_error_rate_exact(snr_db, msg_type):
    p = symbol_error_p(snr_db)
    ok = (preamble_ok(p)
          * voted_pair_ok(p, HEADER_REPEATS) ** (HEADER_BYTES * 8 // 2)
          * voted_pair_ok(p, REPEAT_COUNTS[msg_type]) ** (body_bits(msg_type) // 2))
    return float(min(max(1.0 - ok, 0.0), 1.0))


def packet_error_rate(snr_db, msg_type):
    """Probability that our receiver fails to decode a `msg_type` message at Es/N0 = snr_db.
    (Cached on a 0.001 dB grid.)"""
    mt = msg_type if isinstance(msg_type, MsgType) else MsgType(msg_type)
    return _per_cached(round(float(snr_db), 3), mt)


def a2a_path_loss_db(d_m, cfg):
    d = max(float(d_m), 1.0)
    return 20 * math.log10(4 * math.pi * cfg.fc_hz / C) + 10 * cfg.a2a_ple * math.log10(d)


def noise_dbm(cfg):
    return -174.0 + 10 * math.log10(cfg.fs_hz / cfg.sps) + cfg.a2a_noise_figure_db


def a2a_snr_db(d_m, cfg):
    """Es/N0 at a receiving node d_m metres away (mean link budget, without shadowing / fading)."""
    return cfg.a2a_tx_power_dbm - a2a_path_loss_db(d_m, cfg) - noise_dbm(cfg)

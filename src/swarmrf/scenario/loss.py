"""Packet loss between drones  (owner: Member 3, Abdelhamid). Layer B8.

Whether the addressed node decodes a message: drone-to-drone (air-to-air) distance -> SNR at the
receiving drone -> QPSK bit error rate -> packet error rate for the message's bits -> a draw.
It changes only who hears what (ACKs, resends, labels), never the recorded IQ.

Validation: docs/validation/B8_loss.md (V1 PER matches the formula; loss vs distance; resends
follow the loss; "off" must fail).
"""
from ..realism._todo import not_built

LOSS_MODELS = ("off", "a2a_qpsk")


def packet_error_rate(snr_db, n_bits):
    """Probability that a QPSK packet of n_bits has at least one bit error at snr_db (Es/N0)."""
    not_built("packet_error_rate", "Member 3")


def a2a_snr_db(d_m, cfg):
    """SNR at a receiving drone d_m metres away (air-to-air link budget)."""
    not_built("a2a_snr_db", "Member 3")

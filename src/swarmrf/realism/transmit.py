"""Transmitter effects on our messages  (owner: Member 2, Mohammad Ghabboun).

Validation: docs/validation/A3_freq_shift.md (V1 measured shift = set shift; the ppm
range is assumed from hardware tolerance, not measured on drones).
"""
import numpy as np


def apply_freq_shift(msg, fs, shift_hz, phase_rad=0.0):
    """Shift a message by `shift_hz` (the transmitter's clock is slightly off) and turn
    it by the carrier's start phase `phase_rad`: y[n] = x[n] * exp(j(2 pi shift n / fs + phase)).

    Only the phase changes, so loudness and length stay the same. Returns complex64;
    shift_hz == 0 and phase_rad == 0 returns `msg` itself, unchanged."""
    if shift_hz == 0 and phase_rad == 0:
        return msg
    n = np.arange(len(msg), dtype=np.float64)      # float64: the phase stays exact to the end
    return (msg * np.exp(1j * (2 * np.pi * shift_hz * n / fs + phase_rad))).astype(np.complex64)

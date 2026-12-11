"""Transmitter effects on our messages  (owner: Member 2, Mohammad Ghabboun).

Validation: V1 measured shift = set shift (error < 1% of the shift); the ppm range
is stated from hardware tolerance.
"""
from ._todo import not_built


def apply_freq_shift(msg, fs, shift_hz):
    """Shift a message by `shift_hz` (the transmitter's clock is slightly off).
    shift_hz == 0 returns `msg` unchanged."""
    if shift_hz == 0:
        return msg
    not_built("apply_freq_shift", "Member 2")

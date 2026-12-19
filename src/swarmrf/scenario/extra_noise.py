"""Extra background noise  (owner: Member 2, Mohammad Ghabboun). Layer B5.

Noise on the WHOLE signal, raising the floor by cfg.extra_noise_db (a noisier place), of type
cfg.extra_noise_type ("awgn" or "fitted", the Phase A noise models). msg_snr_db stays the SNR
over the receiver noise (team decision P1); the raised floor is reported like the SINR.

Design point (plan section 10): 12-bit rounding currently rounds only our messages, so extra
noise together with adc_bits is refused until the team agrees how to round the whole stream.

Validation: docs/validation/B5_extra_noise.md (V1 the floor rise comes back as set).
"""
from ..realism._todo import not_built

EXTRA_NOISE_TYPES = ("awgn", "fitted")


def raise_floor(iq, rise_db, floor_power, noise_type, rng, model=None):
    """iq plus noise so the floor rises by rise_db over floor_power. rise_db 0 returns iq."""
    if rise_db == 0:
        return iq
    not_built("raise_floor", "Member 2")

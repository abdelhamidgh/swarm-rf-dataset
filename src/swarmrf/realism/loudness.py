"""Message loudness  (owner: Member 3, Abdelhamid).

snr_mode "fixed": every message at cfg.msg_power (as before).
snr_mode "floor": message power = floor_power * 10**(msg_snr_db / 10), so the same
SNR means the same thing in every recording.

Validation: V1 measured SNR = target +- 0.5 dB over a range of targets;
V4 fixed power gives different SNRs per recording (why the step is needed).
"""
from ._todo import not_built


def scale_to_snr(msg, floor_power, snr_db):
    """Scale `msg` so its mean power is floor_power * 10**(snr_db/10)."""
    not_built("scale_to_snr", "Member 3")

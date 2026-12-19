"""Message loudness  (owner: Member 3, Abdelhamid).

snr_mode "fixed": every message at cfg.msg_power (as before).
snr_mode "floor": message power = floor_power * 10**(msg_snr_db / 10), so the same
SNR means the same thing in every recording (their noise floors differ by ~19 dB).

Validation: docs/validation/A2_loudness.md (V1 known truth, V2 blind SNR check on
held-out real data, V4 negative controls, V5 ablation).
"""
import numpy as np


def scale_to_snr(msg, floor_power, snr_db):
    """Scale `msg` so its mean power is floor_power * 10**(snr_db/10).

    One real, positive gain for the whole message: the phase, the length and the shape
    stay the same. The gain uses the message's own measured power, so the SNR is exact
    whatever power the message had before (e.g. after a frequency shift)."""
    if floor_power is None or not np.isfinite(floor_power) or not floor_power > 0:
        raise ValueError(f"floor_power must be a positive number, got {floor_power!r} "
                         "(snr_mode 'floor' needs the measurement files)")
    if not np.isfinite(snr_db):
        raise ValueError(f"snr_db must be a finite number, got {snr_db!r}")
    msg = np.asarray(msg)
    power = float(np.mean(np.abs(msg.astype(np.complex128)) ** 2)) if len(msg) else 0.0
    if not power > 0:
        raise ValueError("the message has no power (all zero or empty)")
    gain = np.sqrt(floor_power * 10.0 ** (snr_db / 10.0) / power)
    return msg * gain

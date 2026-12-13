"""The message chain: what happens to one message before it is added  (owner: Member 3).

Order: frequency shift (M2) -> loudness (M3) -> receiver flaws (M2).
With the default config every step is off and the result is exactly
`(sqrt(msg_power) * pkt).astype(complex64)`, as before.

The chain has its own random stream, so switching a step on never changes which
messages are sent, where, or when.
"""
import numpy as np

from .loudness import scale_to_snr
from .receiver import apply_receiver_flaws
from .transmit import apply_freq_shift


class MessageChain:
    def __init__(self, cfg, fs, rng=None, floor_power=None, flaws=None):
        self.cfg, self.fs = cfg, fs
        self.rng = rng if rng is not None else np.random.default_rng(0)
        self.floor_power = floor_power      # noise floor the messages sit on (None = unknown)
        self.flaws = flaws                  # measurement dict of the background recording
        self.amp = np.sqrt(cfg.msg_power)
        self._shift = {}

    def shift_hz(self, src_id):
        """Each drone's fixed frequency offset, drawn once per pair (0 when off)."""
        ppm = self.cfg.freq_shift_ppm
        if ppm == 0:
            return 0.0
        if src_id not in self._shift:
            self._shift[src_id] = float(self.rng.uniform(-ppm, ppm) * 1e-6 * self.cfg.fc_hz)
        return self._shift[src_id]

    def apply(self, pkt, src_id):
        """Returns (iq to add, info for the insertion log)."""
        shift = self.shift_hz(src_id)
        # a radio's carrier phase is random at each packet; nothing is drawn when the step is off
        phase = float(self.rng.uniform(0, 2 * np.pi)) if self.cfg.freq_shift_ppm != 0 else 0.0
        x = apply_freq_shift(pkt, self.fs, shift, phase)
        if self.cfg.snr_mode == "floor":
            x = scale_to_snr(x, self.floor_power, self.cfg.msg_snr_db)
            snr = float(self.cfg.msg_snr_db)
            power = float(self.floor_power * 10 ** (snr / 10))
        else:
            x = self.amp * x
            power = float(self.cfg.msg_power)
            snr = float(10 * np.log10(power / self.floor_power)) if self.floor_power else None
        x = apply_receiver_flaws(x, self.flaws if self.cfg.apply_receiver_flaws else None)
        info = {"msg_power": power, "freq_shift_hz": shift}
        if self.cfg.freq_shift_ppm != 0:
            info["start_phase_rad"] = phase
        if snr is not None:                 # left out while the noise floor is unknown
            info["msg_snr_db"] = snr
        # "overlaps_band" is added once Member 1's band times exist (unknown until then)
        return x.astype(np.complex64), info

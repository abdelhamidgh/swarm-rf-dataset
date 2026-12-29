"""The message chain: what happens to one message before it is added  (owner: Member 3).

Order: frequency shift (M2) -> receiver flaws (M2) -> loudness (M3). The loudness is last
so the SNR the receiver sees is exactly msg_snr_db (the filter changes the power a little).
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
    def __init__(self, cfg, fs, rng=None, floor_power=None, flaws=None, channel=None):
        self.cfg, self.fs = cfg, fs
        self.rng = rng if rng is not None else np.random.default_rng(0)
        self.floor_power = floor_power      # noise floor the messages sit on (None = unknown)
        self.flaws = flaws                  # measurement dict of the background recording
        self.amp = np.sqrt(cfg.msg_power)
        self.channel = channel if (channel is not None and channel.active) else None  # Phase B
        self._shift = {}
        # every sender has its own random stream (see _sender_rng), all made from this one number
        self._sender_key = int(self.rng.integers(2 ** 63))
        self._sender_rngs = {}

    def _sender_rng(self, src_id):
        """This sender's own random stream: its offset and start phases never depend on how
        many messages the others sent, or on who sent first."""
        if src_id not in self._sender_rngs:
            self._sender_rngs[src_id] = np.random.default_rng([self._sender_key, src_id])
        return self._sender_rngs[src_id]

    def shift_hz(self, src_id):
        """Each drone's fixed frequency offset, drawn once per pair (0 when off)."""
        ppm = self.cfg.freq_shift_ppm
        if ppm == 0:
            return 0.0
        if src_id not in self._shift:
            self._shift[src_id] = float(self._sender_rng(src_id).uniform(-ppm, ppm)
                                        * 1e-6 * self.cfg.fc_hz)
        return self._shift[src_id]

    def start_phase(self, src_id):
        """The carrier's phase at the start of one message: new for every message, because a
        radio does not restart its carrier for each packet (0 when the step is off)."""
        if self.cfg.freq_shift_ppm == 0:
            return 0.0
        return float(self._sender_rng(src_id).uniform(0, 2 * np.pi))

    def apply(self, pkt, src_id, dst_id=None, start=None):
        """Returns (iq to add, info for the insertion log). dst_id and start (sample) are used
        by the Phase B scenario channel only."""
        m = self.channel.for_message(src_id, dst_id, start) if self.channel is not None else None
        shift = self.shift_hz(src_id)           # always before start_phase: the sender's first draw
        phase = self.start_phase(src_id)
        x = apply_freq_shift(pkt, self.fs, shift, phase)
        if m is not None:                       # Phase B: echoes (B4) and the fading phase (B3)
            from ..scenario.fading import apply_echoes
            x = apply_echoes(x, m["taps"], self.fs)
            if m["phase"]:
                x = x * np.exp(1j * m["phase"])
        # receiver flaws BEFORE the loudness: the receiver's filter changes the message's power a
        # little, and the SNR is what the receiver sees, so it is set last (A5, docs/validation)
        x = apply_receiver_flaws(x, self.flaws if self.cfg.apply_receiver_flaws else None, self.fs)
        extra = m["snr_extra_db"] if m is not None else 0.0   # Phase B: distance + shadowing + fading
        if self.cfg.snr_mode == "floor":
            x = scale_to_snr(x, self.floor_power, self.cfg.msg_snr_db + extra)
            snr = float(self.cfg.msg_snr_db + extra)
            power = float(self.floor_power * 10 ** (snr / 10))
        elif m is None:                         # fixed: the set power (nominal, as before)
            x = self.amp * x
            power = float(self.cfg.msg_power)
            snr = float(10 * np.log10(power / self.floor_power)) if self.floor_power else None
        else:                                   # fixed + Phase B: the set power moved by the channel
            power = float(self.cfg.msg_power * 10 ** (extra / 10))
            x = np.sqrt(power) * x
            snr = float(10 * np.log10(power / self.floor_power)) if self.floor_power else None
        info = {"msg_power": power, "freq_shift_hz": shift}
        if self.cfg.freq_shift_ppm != 0:
            info["start_phase_rad"] = phase
        if snr is not None:                 # left out while the noise floor is unknown
            info["msg_snr_db"] = snr
        if m is not None:
            info.update(m["info"])
        # "overlaps_band" is added once Member 1's band times exist (unknown until then)
        return x.astype(np.complex64), info

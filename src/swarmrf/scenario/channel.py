"""The scenario channel: joins the Phase B layers for one message  (owner: Member 3).

for_message(src, dst, start) gives, for one message on its way to the ground receiver:
    snr_extra_db  distance (B1) + shadowing (B2) + fading power 10 log10 |h|^2 (B3), added to
                  the message's SNR by the loudness step (which runs last)
    phase         the fading gain's phase (B3), turns the message
    taps          the echo taps (B4), or None
    info          per-message values for the insertion log (distance_m, shadow_db, fade_db)
received(sender, receiver, n_bits) decides whether a drone decodes a message (B8).

Each layer has its own random stream, so switching one layer on never changes the others.
With every layer off, `active` is False and the chain does exactly what it did before.
"""
import numpy as np

from . import fading, loss, pathloss
from .geometry import distance, draw_positions, receiver_position
from .shadowing import ShadowProcess


def channel_active(cfg):
    return (cfg.distance_model != "off" or cfg.shadow_sigma_db != 0 or cfg.fading != "off"
            or cfg.echoes != "off" or cfg.loss_model != "off")


class ScenarioChannel:
    def __init__(self, cfg, fs, rng=None):
        self.cfg, self.fs = cfg, fs
        base = rng if rng is not None else np.random.default_rng(0)
        key = self._key = int(base.integers(2 ** 63))
        self._rng = {name: np.random.default_rng([key, k]) for k, name in
                     enumerate(("geometry", "shadow", "fading", "echoes", "loss"))}
        self.active = channel_active(cfg)
        self._pos = {}
        self._shadow = ShadowProcess(cfg, self._rng["shadow"])

    def position(self, node):
        if node not in self._pos:    # own stream per node: the order of the messages does not matter
            rng = np.random.default_rng([self._key, 0, int(node)])
            self._pos.update(draw_positions(self.cfg, rng, [node]))
        return self._pos[node]

    def for_message(self, src, dst, start):
        cfg, info = self.cfg, {}
        extra = 0.0
        if cfg.distance_model != "off":
            pos = self.position(src)
            d = distance(pos, receiver_position(cfg))
            extra += pathloss.snr_offset_db(d, cfg, h_tx_m=float(pos[2]))
            info["distance_m"] = d
        if cfg.shadow_sigma_db != 0:
            h = float(self.position(src)[2]) if cfg.shadow_model != "fixed" else None
            s = self._shadow.shadow_db((src, "rx"), (start or 0) / self.fs, h_m=h)
            extra += s
            info["shadow_db"] = s
        phase = 0.0
        if cfg.fading != "off":
            h = fading.rician_gain(cfg.rician_k_db, self._rng["fading"])
            fade_db = float(10 * np.log10(max(abs(h) ** 2, 1e-30)))
            extra += fade_db
            phase = float(np.angle(h))
            info["fade_db"] = fade_db
        taps = fading.echo_taps(cfg, self._rng["echoes"], self.fs) if cfg.echoes != "off" else None
        return {"snr_extra_db": float(extra), "phase": phase, "taps": taps, "info": info}

    def received(self, sender, receiver, n_bits):
        """True if `receiver` decodes a message of n_bits from `sender` (B8)."""
        d = distance(self.position(sender), self.position(receiver))
        per = loss.packet_error_rate(loss.a2a_snr_db(d, self.cfg), n_bits)
        return bool(self._rng["loss"].random() >= per)

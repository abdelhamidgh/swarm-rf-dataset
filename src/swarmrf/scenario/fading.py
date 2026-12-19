"""Fading + echoes  (owner: Member 2, Mohammad Ghabboun). Layers B3, B4.

B3 fading: one Rician gain h per message (E|h|^2 = 1), K factor cfg.rician_k_db. Its phase
turns the message; its power |h|^2 goes into the message's SNR (the loudness is set last).
B4 echoes: a 2-3 tap filter (taps with total power 1), cfg.echoes.

Validation: docs/validation/B3_fading.md, B4_echoes.md (V1 K / delay spread come back as set;
inside published ranges; similar to real hovering bursts; "off" must fail).
"""
from ..realism._todo import not_built

FADING_MODELS = ("off", "rician")
ECHO_MODELS = ("off", "two_ray", "taps")


def rician_gain(k_db, rng):
    """One complex Rician gain with E|h|^2 = 1."""
    not_built("rician_gain", "Member 2")


def echo_taps(cfg, rng, fs):
    """[(delay_samples, complex gain), ...] with total power 1 (cfg.echoes)."""
    not_built(f"echo_taps(echoes={cfg.echoes!r})", "Member 2")


def apply_echoes(msg, taps, fs):
    """The message through the echo taps (same length). taps None returns `msg` unchanged."""
    if taps is None:
        return msg
    not_built("apply_echoes", "Member 2")

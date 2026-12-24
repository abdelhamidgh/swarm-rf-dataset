"""Fading + echoes  (owner: Member 2, Mohammad Ghabboun). Layers B3, B4.

B3 fading: one Rician gain h per message (E|h|^2 = 1), K factor cfg.rician_k_db. Its phase
turns the message; its power |h|^2 goes into the message's SNR (the loudness is set last).
B4 echoes: 3 paths per message (direct + 2 echoes, total power 1), cfg.echoes = "taps", with RMS
delay spread cfg.echo_delay_spread_ns (direct path included, the 3GPP definition). They change only
the message's shape: its power is kept.

Validation: docs/validation/B3_fading.md, B4_echoes.md (V1 K / delay spread come back as set;
inside published ranges; similar to real hovering bursts; "off" must fail).
"""
import numpy as np

from ..realism._todo import not_built

FADING_MODELS = ("off", "rician")
ECHO_MODELS = ("off", "two_ray", "taps")
ECHO_DELAY_RATIO = (1.5, 3.0)        # second echo's delay / first echo's delay, drawn per message


def rician_gain(k_db, rng):
    """One complex Rician gain with E|h|^2 = 1: a steady direct part with power K / (K + 1) and a
    random phase, plus a normal scattered part with power 1 / (K + 1). K = 10^(k_db / 10)."""
    if not np.isfinite(k_db):
        raise ValueError(f"rician_k_db must be a number (dB), got {k_db!r}")
    k = 10.0 ** (k_db / 10.0)
    scattered = complex(rng.standard_normal(), rng.standard_normal()) * np.sqrt(0.5 / (k + 1.0))
    theta = rng.uniform(0.0, 2.0 * np.pi)
    return complex(np.exp(1j * theta) * (np.sqrt(k / (k + 1.0)) + scattered))


def delay_spread(delays, gains):
    """RMS delay spread of all paths (same unit as `delays`): sqrt(sum(P t^2) - sum(P t)^2) with the
    path powers P = |gain|^2 scaled to sum 1."""
    t = np.asarray(delays, float)
    p = np.abs(np.asarray(gains)) ** 2
    p = p / p.sum()
    return float(np.sqrt(max(np.sum(p * t ** 2) - np.sum(p * t) ** 2, 0.0)))


def echo_taps(cfg, rng, fs):
    """[(delay_samples, complex gain), ...] with total power 1 (cfg.echoes), new for every message.

    "taps": a direct path at delay 0 with power K / (K + 1), K = cfg.rician_k_db, and two echoes
    that share 1 / (K + 1): delays t1 and r t1 (r even in ECHO_DELAY_RATIO), exponential profile
    (P2 / P1 = exp(-(r - 1))), random phases. t1 makes the delay spread of all three paths equal
    cfg.echo_delay_spread_ns exactly. Delays are usually not whole samples.
    "two_ray" is not built (B1's two_ray path loss already holds the ground reflection)."""
    if cfg.echoes != "taps":
        not_built(f"echo_taps(echoes={cfg.echoes!r}; use \"taps\")", "Member 2")
    k = 10.0 ** (cfg.rician_k_db / 10.0)
    r = float(rng.uniform(*ECHO_DELAY_RATIO))
    phases = rng.uniform(0.0, 2.0 * np.pi, 2)
    share = np.array([1.0, np.exp(-(r - 1.0))])
    power = np.concatenate(([k], share / share.sum())) / (k + 1.0)
    gains = np.sqrt(power) * np.exp(1j * np.concatenate(([0.0], phases)))
    unit = np.array([0.0, 1.0, r])                       # delays in units of t1
    t1 = cfg.echo_delay_spread_ns * 1e-9 * fs / delay_spread(unit, gains)
    return [(float(d), complex(g)) for d, g in zip(unit * t1, gains)]


def apply_echoes(msg, taps, fs):
    """The message through the echo taps (same length). taps None returns `msg` unchanged.

    Sum of the delayed, weighted copies (fractional delays as a phase slope over frequency; zeros
    are added first, so the end never wraps to the start), cut to the message's length and scaled
    back to the message's own power: the loudness is set by the other layers only."""
    if taps is None:
        return msg
    msg = np.asarray(msg)
    delays = np.array([d for d, _ in taps], float)
    gains = np.array([g for _, g in taps], complex)
    if not len(delays) or np.any(delays < 0) or not np.all(np.isfinite(delays)):
        raise ValueError("echo taps need delays >= 0 (samples)")
    x = msg.astype(np.complex128)
    p_in = float(np.mean(np.abs(x) ** 2)) if len(x) else 0.0
    if not p_in > 0:
        raise ValueError("the message has no power (all zero or empty)")
    n = len(x)
    nfft = 2 * (n + int(np.ceil(delays.max())))
    f = np.fft.fftfreq(nfft)                             # cycles per sample
    h = np.exp(-2j * np.pi * f[:, None] * delays[None, :]) @ gains
    y = np.fft.ifft(np.fft.fft(x, nfft) * h)[:n]
    p_out = float(np.mean(np.abs(y) ** 2))
    if not p_out > 0:
        raise ValueError("the echoes cancel the whole message")
    y *= np.sqrt(p_in / p_out)
    return y.astype(msg.dtype) if np.iscomplexobj(msg) else y

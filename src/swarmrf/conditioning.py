"""Stage 1 — Conditioning  (originally Member A / task-1).

Read one raw recording, normalise it, and detect when the drone is actually
transmitting (the activity mask). Produces the per-drone artifact every later
stage builds on.
"""
import numpy as np
from scipy.ndimage import uniform_filter1d

from .io import read_iq_dat


def normalize(iq):
    """Zero mean, unit variance -- so no drone is 'louder' by recording gain."""
    return ((iq - iq.mean()) / np.sqrt(iq.var())).astype(np.complex64)


def activity_mask(iq, fs, win_ms=0.2, k=5.0):
    """Boolean mask: True where the drone is transmitting.

    Smooth the instantaneous power into an envelope, threshold at k*median
    (median ~ the quiet noise floor), then clean so each burst is one block.
    """
    win = max(1, int(win_ms / 1000 * fs))
    power = (iq.real ** 2 + iq.imag ** 2).astype(np.float32)
    env = uniform_filter1d(power, size=win)
    mask = env > (k * np.median(env))
    # clean: fill tiny holes / drop specks by smoothing the bool and re-thresholding
    mask = uniform_filter1d(mask.astype(np.float32), size=win) > 0.5
    return mask


def condition_file(path, cfg, drone, condition="clean"):
    """Full Stage-1 pipeline for one recording -> (iq, mask, meta)."""
    iq = normalize(read_iq_dat(path))
    mask = activity_mask(iq, cfg.fs_hz, cfg.activity_win_ms, cfg.activity_k)
    meta = {"fs_hz": cfg.fs_hz, "fc_hz": cfg.fc_hz, "drone": drone,
            "condition": condition, "source_file": path}
    return iq, mask, meta

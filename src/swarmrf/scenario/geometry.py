"""Where the drones are  (owner: Member 3, Abdelhamid). Layer B1 (with pathloss.py).

The ground receiver stands at (0, 0, cfg.rx_height_m). Each node gets one position per pair
(a 2 s recording is too short for a drone to move far; at 15 m/s it moves 30 m, which changes
the free-space loss by < 0.6 dB at 500 m and is stated as a limit):
    horizontal distance r ~ uniform(cfg.drone_horizontal_m)
    direction           phi ~ uniform(0, 2 pi)
    altitude            z ~ uniform(cfg.drone_altitude_m)
Uniform in r (not in area) on purpose: every distance in the range is equally common in the
dataset, so a model trained on it sees near and far drones equally often.

Validation: docs/validation/B1_distance.md (V1a: the drawn values follow the stated ranges).
"""
import numpy as np


def draw_positions(cfg, rng, nodes):
    """{node: np.array([x, y, z]) in metres} for every node id in `nodes`."""
    (r_lo, r_hi), (z_lo, z_hi) = cfg.drone_horizontal_m, cfg.drone_altitude_m
    out = {}
    for node in nodes:
        r = rng.uniform(r_lo, r_hi)
        phi = rng.uniform(0.0, 2 * np.pi)
        z = rng.uniform(z_lo, z_hi)
        out[node] = np.array([r * np.cos(phi), r * np.sin(phi), z])
    return out


def distance(a, b):
    """Straight-line distance between two positions, in metres."""
    return float(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)))


def receiver_position(cfg):
    return np.array([0.0, 0.0, float(cfg.rx_height_m)])

"""Where the drones are  (owner: Member 3, Abdelhamid). Layer B1 (with pathloss.py).

The ground receiver stands at (0, 0, cfg.rx_height_m). Each node gets one position per pair
(2 s is too short for a drone to move far): horizontal distance in cfg.drone_horizontal_m,
altitude in cfg.drone_altitude_m.

Validation: docs/validation/B1_distance.md (V1: the drawn distances follow the stated ranges).
"""
import numpy as np

from ..realism._todo import not_built


def draw_positions(cfg, rng, nodes):
    """{node: np.array([x, y, z]) in metres} for every node id in `nodes`."""
    not_built("draw_positions", "Member 3")


def distance(a, b):
    """Straight-line distance between two positions, in metres."""
    return float(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)))


def receiver_position(cfg):
    return np.array([0.0, 0.0, float(cfg.rx_height_m)])

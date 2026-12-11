"""Background of a pair  (owner: Member 4, Ahmad Milhem).

modes:
  "zero"      gaps exact zero (Level 0; the overlay's own output)
  "both_real" both recordings' real background (x + y; same as background: recorded)
  "one_real"  recording A's real gaps kept, recording B's gaps zeroed (B's bursts stay),
              so the gaps hold ONE real background, not two

Validation: V1 floor in the gaps = A's own floor (+- 0.5 dB);
V4 "both_real" shows the floor rise of two backgrounds.
"""
import numpy as np

from ._todo import not_built


def build_background(x, y, mask_x, mask_y, mode, zeroed=None):
    """The pair's stream before messages are added.

    x, y: the two recordings (complex); mask_x, mask_y: their activity masks;
    zeroed: the overlay's output with exact-zero gaps (used by mode "zero")."""
    if mode == "zero":
        return zeroed
    n = len(zeroed) if zeroed is not None else min(len(x), len(y))
    if mode == "both_real":
        return (x[:n] + y[:n]).astype(np.complex64)
    if mode == "one_real":
        not_built("build_background(mode='one_real')", "Member 4")
    raise ValueError(f"unknown background mode {mode!r}")

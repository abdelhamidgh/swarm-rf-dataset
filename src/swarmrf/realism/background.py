"""Background of a pair  (owner: Member 4, Ahmad Milhem).

modes:
  "zero"      gaps exact zero (Level 0; the overlay's own output)
  "both_real" both recordings added as they are (x + y; same as background: recorded).
              Every sample then holds TWO receiver noises (double noise).
  "one_real"  ONE real receiver noise, at ONE level, in every sample:
              1. scale recording B so its noise floor equals A's (floor_x / floor_y,
                 measured when the band is off); this is like drone B being nearer or
                 farther, which is unknown anyway;
              2. keep recording A everywhere;
              3. where only B transmits, use B's samples instead of A's;
              4. where both transmit at once, keep both (real overlap).

Validation (docs/validation/A1_background.md):
  V1  floor of the result in the gaps = A's floor (+- 0.5 dB); B's floor after scaling
      = A's floor (+- 0.5 dB); no sample holds two receiver noises except where both
      drones transmit (counted).
  V4  without level matching, a noise-level jump at the edges of B's bursts is detected;
      "both_real" shows the floor rise of two noises.
"""
import numpy as np



def build_background(x, y, mask_x, mask_y, mode, zeroed=None, floor_x=None, floor_y=None):
    """The pair's stream before messages are added.

    x, y: the two recordings A and B (complex); mask_x, mask_y: their activity masks;
    zeroed: the overlay's output with exact-zero gaps (used by mode "zero");
    floor_x, floor_y: A's and B's receiver noise floors (needed by "one_real")."""
    if mode == "zero":
        return zeroed
    n = len(zeroed) if zeroed is not None else min(len(x), len(y))
    if mode == "both_real":
        return (x[:n] + y[:n]).astype(np.complex64)
    if mode == "one_real":
        # Validate measured noise powers.
        for name, floor in (("floor_x", floor_x), ("floor_y", floor_y)):
            if floor is None or not np.isfinite(floor) or floor <= 0:
                raise ValueError(f"{name} must be finite and positive")

        if mask_x is None or mask_y is None:
            raise ValueError("one_real requires both activity masks")

        x = np.asarray(x)
        y = np.asarray(y)
        mx = np.asarray(mask_x, dtype=bool)
        my = np.asarray(mask_y, dtype=bool)

        if any(a.ndim != 1 for a in (x, y, mx, my)):
            raise ValueError("recordings and masks must be one-dimensional")

        if len(mx) != len(x) or len(my) != len(y):
            raise ValueError("activity masks must match recording lengths")

        if n > min(len(x), len(y)):
            raise ValueError("output length exceeds recording lengths")

        # Convert the power ratio to an amplitude ratio.
        scale = np.sqrt(float(floor_x) / float(floor_y))

        mx = mx[:n]
        my = my[:n]

        # Keep A as the default real background.
        out = x[:n].astype(np.complex64, copy=True)

        # Only B transmits: replace A with scaled B.
        only_b = ~mx & my
        out[only_b] = y[:n][only_b] * scale

        # Both transmit: preserve real overlap.
        both = mx & my
        out[both] += y[:n][both] * scale

        return out
    raise ValueError(f"unknown background mode {mode!r}")

"""Receiver effects  (owner: Member 2, Mohammad Ghabboun).

apply_receiver_flaws goes on OUR MESSAGES ONLY (the real bursts already carry the
real receiver's flaws). quantize goes on the TOTAL, once, at the end.

Validation:
  V1  mirror strength / edge measured on a message = the values applied;
      100% of quantized values on the grid, clipped-sample rate measured.
  V2-V5  (with Member 1) our messages' mirror and edges vs real bursts of a held-out
      recording, inside the real-vs-real margin; messages without flaws must fail;
      clipping rate <= the real files' rate.
"""
from ._todo import not_built


def apply_receiver_flaws(msg, flaws):
    """Apply I/Q imbalance + band-edge shape (`flaws`: dict from the measurement file).
    flaws None returns `msg` unchanged."""
    if flaws is None:
        return msg
    not_built("apply_receiver_flaws", "Member 2")


def quantize(iq, bits, full_scale=1.0):
    """Round the total stream to `bits`-bit ADC steps and clip at full scale.
    bits == 0 returns `iq` unchanged."""
    if bits == 0:
        return iq
    not_built("quantize", "Member 2")

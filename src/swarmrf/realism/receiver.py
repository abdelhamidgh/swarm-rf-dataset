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


def quantize(iq, bits, converter=None, before=None, rng=None, stats=None):
    """Round the total stream the way recording A's receiver rounds, once, at the end
    (docs/validation/A6_rounding.md).

    Only the samples where `iq` differs from `before` (the stream before our messages were
    added) are rounded, on recording A's own 12-bit codes: the background's lost fine value is
    filled in inside its code's box, our message is added, and the result is looked up in A's
    measured code table (codes the receiver never uses are never produced), then clipped at A's
    limits. Every other sample is returned bit for bit.

    `converter`: realism.converter.Converter of recording A; `rng`: numpy Generator for the
    fill-in; `stats`: optional dict, filled with the touched and clipped sample counts.
    bits == 0 returns `iq` unchanged. Stops with a ValueError when the background is not on A's
    codes (Level 0 silent gaps, both_real, or another recording's file)."""
    if bits == 0:
        return iq
    if converter is None or before is None:
        raise ValueError("quantize needs recording A's converter file (adc_converter_dir) and the "
                         "stream before the messages were added")
    if bits != converter.bits:
        raise ValueError(f"adc_bits {bits} does not match the converter file ({converter.bits} bits)")
    from .converter import round_touched
    import numpy as _np
    return round_touched(iq, before, converter, rng if rng is not None else _np.random.default_rng(0),
                         stats=stats)

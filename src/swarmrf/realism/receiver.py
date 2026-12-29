"""Receiver effects  (owner: Member 2, Mohammad Ghabboun).

apply_receiver_flaws goes on OUR MESSAGES ONLY (the real bursts already carry the
real receiver's flaws). quantize goes on the TOTAL, once, at the end.

Validation:
  docs/validation/A4_receiver_flaws.md (pass rules of apply_receiver_flaws)
  V1  mirror strength / edge measured on a message = the values applied;
      100% of quantized values on the grid, clipped-sample rate measured.
  V2-V5  (with Member 1) our messages' mirror and edges vs real bursts of a held-out
      recording, inside the real-vs-real margin; messages without flaws must fail;
      clipping rate <= the real files' rate.
"""
import numpy as np

from ._todo import not_built


def apply_receiver_flaws(msg, flaws, fs=None):
    """Pass one message through the receiver's flaws (`flaws`: dict from the measurement file):

    1. I/Q imbalance, in Member 1's convention: I stays, Q becomes
       q_gain * (Q cos(phi) + I sin(phi)), phi = iq_phase_deg. It adds a faint mirror of the
       message at the opposite frequency.
    2. Filter shape: every frequency is turned down as in filter_shape_db (dB at
       filter_shape_mhz), with the centre (0 Hz) set to 0 dB, so a message at the centre
       keeps its loudness.

    `fs`: the message's sample rate in Hz (needed for the filter). flaws None returns `msg`
    unchanged. Missing or impossible values stop with a ValueError, so a dataset is never
    built without the flaws by accident. Only a file marked "dummy" may lack the filter shape.
    Returns complex64, same length."""
    if flaws is None:
        return msg
    gain = _number(flaws, "q_gain")
    phi = np.radians(_number(flaws, "iq_phase_deg"))
    if not gain > 0:
        raise ValueError(f"receiver flaws: q_gain must be > 0, got {gain}")
    shape = _filter_shape(flaws)
    if shape is not None and not (fs is not None and fs > 0):
        raise ValueError("receiver flaws: the filter shape needs the sample rate fs (Hz)")

    msg = np.asarray(msg)
    i, q = msg.real.astype(np.float64), msg.imag.astype(np.float64)
    y = i + 1j * gain * (q * np.cos(phi) + i * np.sin(phi))
    if shape is not None:
        f_mhz, shape_db = shape
        n = len(y)                           # zeros after the message: its end never wraps to its start
        f = np.fft.fftfreq(2 * n, 1 / fs) / 1e6
        y = np.fft.ifft(np.fft.fft(y, 2 * n) * 10 ** (np.interp(f, f_mhz, shape_db) / 20))[:n]
    return y.astype(np.complex64)


# A recording whose own near-centre mirror values could not be measured (null in its measurement
# file) borrows them from the other run of the SAME drone (docs/validation/A4_receiver_flaws.md,
# sections 5 and 6). Only the mirror is borrowed: the filter shape and the floor stay the
# recording's own. Any other recording with a null mirror still stops (V1d rule 5).
MIRROR_BORROW = {"AIR_0010_00": "AIR_0010_01"}
MIRROR_KEYS = ("q_gain", "iq_phase_deg", "image_rejection_db")


def with_borrowed_mirror(meas, name, load):
    """The measurement dict `meas` of recording `name`, with its mirror values borrowed when needed.

    Borrows only if `name` is listed in MIRROR_BORROW AND both its own q_gain and iq_phase_deg are
    null. Then q_gain, iq_phase_deg and image_rejection_db come from the listed recording
    (`load(donor_name)` gives its measurement dict) and "mirror_borrowed_from" names it. In every
    other case `meas` itself (the same object) is returned, so the output stays bit for bit as
    before. A donor of another drone model, or a donor with a null mirror, stops with a ValueError."""
    donor = MIRROR_BORROW.get(name)
    if meas is None or donor is None or not all(meas.get(k) is None for k in MIRROR_KEYS[:2]):
        return meas
    if donor.split("_")[0] != name.split("_")[0]:
        raise ValueError(f"receiver flaws: {name} may borrow its mirror only from a run of the same "
                         f"drone, not from {donor}")
    d = load(donor)
    out = {**meas, **{k: d.get(k) for k in MIRROR_KEYS}, "mirror_borrowed_from": donor}
    for key in MIRROR_KEYS[:2]:
        if out[key] is None:
            raise ValueError(f"receiver flaws: {name} borrows its mirror from {donor}, but {donor}'s "
                             f"{key} is null too")
        _number(out, key)
    return out


def _number(flaws, key):
    """flaws[key] as a float; a missing, empty (null) or NaN value stops with a clear error."""
    value = flaws.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
        raise ValueError(f"receiver flaws: {key} is missing or not a number (got {value!r})")
    return float(value)


def _filter_shape(flaws):
    """(frequencies in MHz, dB with the centre at 0 dB), or None for a dummy file without a shape."""
    f_mhz, shape_db = flaws.get("filter_shape_mhz"), flaws.get("filter_shape_db")
    if not f_mhz and not shape_db and flaws.get("dummy") is True:
        return None
    if not f_mhz or not shape_db:
        raise ValueError("receiver flaws: filter_shape_db and filter_shape_mhz are both needed "
                         "(only a file marked \"dummy\" may leave them out)")
    try:
        f_mhz, shape_db = np.asarray(f_mhz, float), np.asarray(shape_db, float)
    except (TypeError, ValueError):
        raise ValueError("receiver flaws: the filter shape holds a value that is not a number") from None
    if f_mhz.ndim != 1 or f_mhz.shape != shape_db.shape:
        raise ValueError("receiver flaws: filter_shape_db and filter_shape_mhz differ in length")
    if not (np.isfinite(f_mhz).all() and np.isfinite(shape_db).all()):
        raise ValueError("receiver flaws: the filter shape holds an empty value")
    if not (np.diff(f_mhz) > 0).all() or not f_mhz[0] <= 0 <= f_mhz[-1]:
        raise ValueError("receiver flaws: filter_shape_mhz must go up and include the centre (0 MHz)")
    return f_mhz, shape_db - np.interp(0.0, f_mhz, shape_db)


def quantize(iq, bits, converter=None, before=None, rng=None, stats=None, whole=False):
    """Round the total stream the way recording A's receiver rounds, once, at the end
    (docs/validation/A6_rounding.md).

    Only the samples where `iq` differs from `before` (the stream before our messages were
    added) are rounded, on recording A's own 12-bit codes: the background's lost fine value is
    filled in inside its code's box, our message is added, and the result is looked up in A's
    measured code table (codes the receiver never uses are never produced), then clipped at A's
    limits. Every other sample is returned bit for bit.

    `converter`: realism.converter.Converter of recording A; `rng`: numpy Generator for the
    fill-in; `stats`: optional dict, filled with the touched and clipped sample counts.
    `whole`: every sample is rounded again (B5: extra noise was added to the whole stream).
    bits == 0 returns `iq` unchanged. Stops with a ValueError when the background is not on A's
    codes (Level 0 silent gaps, both_real, or another recording's file)."""
    if bits == 0:
        return iq
    if converter is None or before is None:
        raise ValueError("quantize needs recording A's converter file (adc_converter_dir) and the "
                         "stream before the messages were added")
    if bits != converter.bits:
        raise ValueError(f"adc_bits {bits} does not match the converter file ({converter.bits} bits)")
    from .converter import round_touched, round_whole
    import numpy as _np
    return (round_whole if whole else round_touched)(
        iq, before, converter, rng if rng is not None else _np.random.default_rng(0), stats=stats)

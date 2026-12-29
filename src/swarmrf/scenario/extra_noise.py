"""Extra background noise  (owner: Member 2, Mohammad Ghabboun). Layer B5.

Noise on the WHOLE signal, raising the floor by cfg.extra_noise_db (a noisier place), of type
cfg.extra_noise_type:
  "fitted"  the noise has recording A's own measured noise shape (filter_shape_db of its measurement
            file): noise from outside passes the receiver's filter too. Use this one.
  "awgn"    flat over the whole band, for comparison (it lifts the band edges far too much).
msg_snr_db stays the SNR over the receiver noise (team decision P1).

With adc_bits the whole stream is then rounded again on recording A's codes
(realism.converter.round_whole), so swarm and no-swarm examples stay alike.

Validation: docs/validation/B5_extra_noise.md (V1 the floor rise and the noise shape come back as set).
"""
import numpy as np

EXTRA_NOISE_TYPES = ("awgn", "fitted")
SHAPE_TAPS = 1025            # length of the shaping filter (17 us at 60 MS/s)
NOISE_CHUNK = 4_000_000      # samples made at once (memory)


def shape_filter(model, fs):
    """FIR filter (sum |h|^2 = 1, so it keeps the noise power) with the noise shape of a measurement
    file (`model`: filter_shape_mhz, filter_shape_db)."""
    f_mhz = np.asarray((model or {}).get("filter_shape_mhz") or [], float)
    shape_db = np.asarray((model or {}).get("filter_shape_db") or [], float)
    if (f_mhz.size < 2 or f_mhz.shape != shape_db.shape or not np.all(np.diff(f_mhz) > 0)
            or not np.isfinite(shape_db).all()):
        raise ValueError("extra_noise_type 'fitted' needs the recording's measurement file with its "
                         "noise shape (filter_shape_mhz, filter_shape_db)")
    n = 4 * (SHAPE_TAPS - 1)
    f = np.fft.fftfreq(n, 1 / fs) / 1e6
    h = np.fft.fftshift(np.fft.ifft(10 ** (np.interp(f, f_mhz, shape_db) / 20)))
    half = SHAPE_TAPS // 2
    h = h[n // 2 - half:n // 2 + half + 1] * np.hanning(SHAPE_TAPS + 2)[1:-1]
    return h / np.sqrt(np.sum(np.abs(h) ** 2))


def _noise(n, power, h, rng):
    """Chunks (slice, complex64 noise) of one steady noise of the given power; h None = flat."""
    from scipy.signal import oaconvolve
    amp = np.float32(np.sqrt(power / 2))

    def white(m):
        return (rng.standard_normal(2 * m, dtype=np.float32) * amp).view(np.complex64)
    tail = None if h is None else white(len(h) - 1)
    for s in range(0, n, NOISE_CHUNK):
        sl = slice(s, min(n, s + NOISE_CHUNK))
        w = white(sl.stop - sl.start)
        if h is not None:                       # the filter runs on across the chunks: no seams
            x = np.concatenate((tail, w))
            tail = x[-(len(h) - 1):]
            w = oaconvolve(x, h.astype(np.complex64), mode="valid")
        yield sl, w.astype(np.complex64)


def raise_floor(iq, rise_db, floor_power, noise_type, rng, model=None, fs=60e6):
    """iq plus noise so the floor rises by rise_db over floor_power. rise_db 0 returns iq.

    Noise power = floor_power (10^(rise_db / 10) - 1). `model`: recording A's measurement dict
    (needed for "fitted"); `fs`: sample rate in Hz (for the shape)."""
    if rise_db == 0:
        return iq
    if noise_type not in EXTRA_NOISE_TYPES:
        raise ValueError(f"extra_noise_type must be one of {EXTRA_NOISE_TYPES}, got {noise_type!r}")
    if not rise_db > 0:
        raise ValueError(f"extra_noise_db must be >= 0, got {rise_db!r}")
    if floor_power is None or not np.isfinite(floor_power) or not floor_power > 0:
        raise ValueError("extra noise needs recording A's floor_power (set receiver_flaws_dir)")
    h = shape_filter(model, fs) if noise_type == "fitted" else None
    out = np.array(iq, dtype=np.complex64, copy=True)
    for sl, w in _noise(len(out), floor_power * (10 ** (rise_db / 10) - 1), h, rng):
        out[sl] += w
    return out

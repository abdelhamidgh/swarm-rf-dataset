"""Level 1 - fitted background noise  (Member 1).

White noise (noise.py) is the textbook reference. This module makes noise that
copies three measured properties of the quiet parts of our real recordings:

  1. spectrum shape   - the receiver's filter and any steady humps or lines
  2. I/Q imbalance    - I and Q have different spread (gain) and a small correlation (phase)
  3. power wobble     - the power drifts over ~0.06 ms windows more than steady noise.
                         How much it drifts changes from one quiet stretch to the next
                         (some stretches are calm, some jumpy), so the model keeps the
                         measured spread and draws a new wobble strength for every call
                         (in the pipeline: for every example).
  4. 0 Hz             - the receiver's own signal at the centre frequency: a constant
                         offset (plus a small random part per example) and a narrow,
                         wandering hump around 0 Hz, measured at 14.6 kHz resolution.
  5. converter steps  - the receiver's ADC uses a fixed step; in several recordings it is
                         only about half the noise level, so the noise has 12-15 values.
                         finish() rounds the WHOLE noisy example onto that grid (as the
                         real receiver does to signal plus noise); add_noise() calls it.

Fitting uses only quiet stretches of the ORIGINAL conditioned recordings (the
mask is off), never the zeroed Level 0 stream. The model stores only shapes and
ratios, normalised so that `generate(n, power, rng)` has mean power `power`;
the strength still comes from the SNR (noise.py), so the model never carries the
recording's own noise level.

Other radios: the "quiet" parts also hold short, narrow, frequency-hopping packets
from other devices (Bluetooth-like; 14-26 dB weaker than the drone bursts, so the
activity mask misses them). They are not receiver noise. remove_events() cuts them
out before fitting; they belong to the interference level (Level 5), not here.

What it does NOT copy: rare spikes (the shape is Gaussian times a slow envelope),
other radios' packets (cut out before fitting), and anything that only shows up
during a drone burst (we cannot measure noise under a burst). See the module tests
and docs for the held-out check. Version-1 model files (without 4 and 5) still load
and behave as before.
"""
import json

import numpy as np
from scipy import signal

MODEL_VERSION = 3
SUPPORTED_VERSIONS = (1, 2, 3)
DC_NFFT = 4096          # resolution for the 0 Hz hump (14.6 kHz bins at 60 MS/s)
DC_HALF_BINS = 32       # the hump is stored for +-32 of those bins (+-470 kHz)
MIN_WINDOWS = 8          # a stretch needs this many wobble windows to get its own wobble value


# ---------------------------------------------------------------------------
# finding and measuring quiet stretches
# ---------------------------------------------------------------------------
def quiet_segments(mask, fs, margin_ms=0.3, min_ms=2.0):
    """(start, end) of quiet stretches: mask off, trimmed by `margin_ms` at both
    ends (a burst's tail leaks into the gap), and at least `min_ms` long after trimming."""
    quiet = ~np.asarray(mask, dtype=bool)
    d = np.diff(np.concatenate(([0], quiet.astype(np.int8), [0])))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    m = int(round(margin_ms * 1e-3 * fs))
    need = int(round(min_ms * 1e-3 * fs))
    return [(int(s + m), int(e - m)) for s, e in zip(starts, ends) if (e - m) - (s + m) >= need]


def _psd(segments, fs, nfft):
    """Average two-sided Welch spectrum over the pieces (no joins across pieces),
    centred (fftshift order), normalised to mean 1."""
    acc, cnt = None, 0
    for seg in segments:
        if len(seg) < 2 * nfft:
            continue
        _, p = signal.welch(seg - seg.mean(), fs=fs, nperseg=nfft, return_onesided=False,
                            detrend=False)
        acc = p if acc is None else acc + p
        cnt += 1
    if not cnt:
        raise ValueError(f"no quiet piece is long enough (need >= {2 * nfft} samples)")
    p = np.fft.fftshift(acc / cnt)
    return p / p.mean()


def _window_powers(segments, win):
    """Mean power in non-overlapping windows of `win` samples, inside each piece."""
    out = []
    for seg in segments:
        m = len(seg) // win * win
        if m:
            out.append(np.mean(np.abs(seg[:m]).reshape(-1, win) ** 2, axis=1))
    if not out:
        raise ValueError("no quiet piece is longer than one wobble window")
    return np.concatenate(out)


def measure_noise(segments, fs, nfft=256, win_ms=0.06):
    """The numbers we compare real and generated noise on. `segments` is a list of
    complex arrays (quiet pieces). DC is removed from each piece first."""
    segs = [np.asarray(s, dtype=np.complex128) - np.mean(s) for s in segments]
    x = np.concatenate(segs)
    p = float(np.mean(np.abs(x) ** 2))
    i, q = x.real, x.imag
    win = max(1, int(round(win_ms * 1e-3 * fs)))
    wp = _window_powers(segs, win)
    zi = (i - i.mean()) / i.std()
    piece_cv = []
    for seg in segs:                                       # wobble of each stretch on its own
        w = _window_powers([seg], win) if len(seg) >= MIN_WINDOWS * win else None
        if w is not None:
            piece_cv.append(float(w.std() / w.mean()))
    return {
        "piece_power_cv": piece_cv,
        "power": p,
        "psd": _psd(segs, fs, nfft),
        "q_over_i_std": float(q.std() / i.std()),
        "iq_corr": float(np.corrcoef(i, q)[0, 1]),
        "power_cv": float(wp.std() / wp.mean()),
        "excess_kurtosis": float(np.mean(zi ** 4) - 3.0),
        "n_samples": int(len(x)),
    }


# ---------------------------------------------------------------------------
# the model
# ---------------------------------------------------------------------------
def _check_boxes(boxes):
    """Validated uneven-box table (or None): each channel's edges strictly increasing."""
    if not boxes:
        return None
    out = {}
    for c in ("i", "q"):
        v = boxes.get(c)
        if not v or len(v.get("edges", [])) == 0:
            continue
        e = np.asarray(v["edges"], dtype=np.float64)
        if not np.all(np.isfinite(e)) or np.any(np.diff(e) <= 0):
            raise ValueError(f"converter box edges for {c} must be finite and increasing")
        out[c] = {"kmin": int(v["kmin"]), "edges": [float(x) for x in e]}
    return out or None


def _round_on_grid(v, step, off, boxes=None):
    """Round values onto the grid (k + off) * step. With `boxes`, the grid values near zero
    get the measured, uneven boxes; further out (and without boxes) the boxes are even."""
    u = np.asarray(v, dtype=np.float64) / step - off
    k = np.round(u)
    if boxes:
        e = np.asarray(boxes["edges"])
        kmin = boxes["kmin"]
        lo, hi = u < e[0], u >= e[-1]
        mid = ~(lo | hi)
        k[mid] = kmin + np.searchsorted(e, u[mid], side="right")
        k[lo] = np.minimum(k[lo], kmin)
        k[hi] = np.maximum(k[hi], kmin + len(e))
    return (k + off) * step


class FittedNoise:
    """Noise with a measured spectrum, I/Q imbalance and power wobble.

    psd           relative power per frequency bin, centred (fftshift order), mean 1
    q_gain        std(Q) / std(I) of the measured noise
    iq_phase      phase error in radians: corr(I, Q) = sin(iq_phase)
    wobble_sigma  sigma of the log-normal power envelope (0 = steady); the typical value
    wobble_ms     length of one envelope step
    wobble_sigmas optional list: one wobble strength per measured quiet stretch. When
                  given, every generate() call draws one of them, so some examples get
                  calm noise and some jumpy noise, as in the recordings
    dc_offset     [re, im] constant offset at 0 Hz, in units of the noise rms
    dc_jitter     rms of an extra random offset drawn per generate() call (noise rms units)
    dc_profile    optional list of dB values: extra power around 0 Hz, one per bin of
                  dc_bin_hz, centred on 0 Hz (odd length); 0 dB = no change
    dc_bin_hz     bin width of dc_profile
    q_step        converter step in units of the noise rms (0 = no rounding)
    q_offset      [i, q] position of the grid inside one step (0..1)
    q_boxes       uneven converter boxes near zero (version 3, EXPERIMENTAL and off by default,
                  see fit_noise), or None for even boxes:
                  {"i": {"kmin": k, "edges": [...]}, "q": {...}}. edges[j] is the boundary
                  between grid values kmin+j and kmin+j+1, in steps; outside the edges the
                  rounding is even. Real converters do not cut their range into exactly equal
                  boxes; in several recordings the box around zero is very narrow.
    q_pre_gain    level of the noise before rounding, relative to the even-box case (version 3):
                  uneven boxes add more rounding power, so the noise going in is a little weaker
    """

    def __init__(self, psd, q_gain=1.0, iq_phase=0.0, wobble_sigma=0.0, wobble_ms=0.06,
                 fs_hz=None, info=None, wobble_sigmas=None, dc_offset=(0.0, 0.0), dc_jitter=0.0,
                 dc_profile=None, dc_bin_hz=None, q_step=0.0, q_offset=(0.0, 0.0), q_boxes=None,
                 q_pre_gain=1.0):
        psd = np.asarray(psd, dtype=float)
        if psd.ndim != 1 or len(psd) < 2 or np.any(psd < 0) or psd.sum() <= 0:
            raise ValueError("psd must be a 1-D array of >= 2 non-negative values")
        self.psd = psd / psd.mean()
        self.q_gain = float(q_gain)
        self.iq_phase = float(iq_phase)
        self.wobble_sigma = float(wobble_sigma)
        self.wobble_ms = float(wobble_ms)
        self.fs_hz = None if fs_hz is None else float(fs_hz)
        self.info = dict(info or {})
        self.wobble_sigmas = (None if wobble_sigmas is None
                              else [float(v) for v in wobble_sigmas])
        if self.wobble_sigmas is not None and (not self.wobble_sigmas or min(self.wobble_sigmas) < 0):
            raise ValueError("wobble_sigmas must be a non-empty list of values >= 0")
        if self.q_gain <= 0 or abs(self.iq_phase) >= np.pi / 2 or self.wobble_sigma < 0:
            raise ValueError("q_gain must be > 0, |iq_phase| < pi/2, wobble_sigma >= 0")
        self.dc_offset = complex(float(dc_offset[0]), float(dc_offset[1]))
        self.dc_jitter = float(dc_jitter)
        self.dc_profile = None if dc_profile is None else np.asarray(dc_profile, dtype=float)
        self.dc_bin_hz = None if dc_bin_hz is None else float(dc_bin_hz)
        self.q_step = float(q_step)
        self.q_offset = (float(q_offset[0]) % 1.0, float(q_offset[1]) % 1.0)
        self.q_boxes = _check_boxes(q_boxes) if self.q_step > 0 else None
        self.q_pre_gain = float(q_pre_gain) if self.q_boxes else 1.0
        if self.dc_jitter < 0 or self.q_step < 0:
            raise ValueError("dc_jitter and q_step must be >= 0")
        if abs(self.dc_offset) ** 2 + self.dc_jitter ** 2 >= 0.5:
            raise ValueError("the 0 Hz offset cannot carry half of the noise power or more")
        if self.dc_profile is not None:
            if self.dc_profile.ndim != 1 or len(self.dc_profile) % 2 != 1 or not self.dc_bin_hz \
                    or self.dc_bin_hz <= 0:
                raise ValueError("dc_profile must be an odd-length list with dc_bin_hz > 0")

    # -- generation ----------------------------------------------------------
    def _shape(self, n):
        """Amplitude response for an n-point FFT, interpolated from the stored bins."""
        k = len(self.psd)
        f_model = np.fft.fftshift(np.fft.fftfreq(k))          # cycles/sample, -0.5..0.5
        f_n = np.fft.fftfreq(n)
        h = np.interp(f_n, f_model, self.psd, period=1.0)
        return np.sqrt(h / h.mean())

    def _envelope(self, n, fs, rng):
        """Power envelope with mean 1: one log-normal step per wobble window. The
        strength is drawn from wobble_sigmas when the model has them."""
        sigma = (self.wobble_sigma if self.wobble_sigmas is None
                 else float(self.wobble_sigmas[rng.integers(len(self.wobble_sigmas))]))
        if sigma == 0:
            return None
        win = max(1, int(round(self.wobble_ms * 1e-3 * fs)))
        steps = rng.standard_normal(n // win + 1)
        p = np.exp(sigma * steps - sigma ** 2 / 2)
        return np.repeat(np.sqrt(p), win)[:n]

    def _dc_gain(self, n, fs):
        """Amplitude gain per n-point FFT bin for the hump around 0 Hz (1 elsewhere)."""
        if self.dc_profile is None:
            return None
        k = len(self.dc_profile) // 2
        centres = (np.arange(len(self.dc_profile)) - k) * self.dc_bin_hz
        f = np.fft.fftfreq(n, d=1.0 / fs)
        g_db = np.interp(f, centres, self.dc_profile, left=0.0, right=0.0)
        return np.sqrt(10 ** (g_db / 10))

    def generate(self, n, power, rng, fs=None):
        """`n` complex64 samples with mean power `power` (in expectation) once finish() has
        rounded them onto the converter grid; before rounding the power is lower by the
        rounding noise (q_step^2/6 of it: step^2/12 in I and in Q), which finish() adds back."""
        fs = fs or self.fs_hz
        if fs is None:
            raise ValueError("the model has no sample rate; pass fs")
        w = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
        h = self._shape(n)
        g = self._dc_gain(n, fs)
        if g is not None:
            h = h * g
            h = h / np.sqrt(np.mean(h ** 2))                      # keep power ~1
        x = np.fft.ifft(np.fft.fft(w) * h)                       # coloured, power ~1
        env = self._envelope(n, fs, rng)
        if env is not None:
            x = x * env
        i, q = x.real, x.imag                                   # each power ~1/2
        q2 = self.q_gain * (q * np.cos(self.iq_phase) + i * np.sin(self.iq_phase))
        off_share = abs(self.dc_offset) ** 2 + self.dc_jitter ** 2   # power share of the 0 Hz offset
        q_share = self.q_step ** 2 / 6          # finish() adds this back: step^2/12 in I and again in Q
        scale = np.sqrt(power * max(0.05, 1 - off_share - q_share) / ((1 + self.q_gain ** 2) / 2))
        out = scale * (i + 1j * q2)
        if off_share > 0:
            jit = self.dc_jitter * (rng.standard_normal() + 1j * rng.standard_normal()) / np.sqrt(2)
            out = out + (self.dc_offset + jit) * np.sqrt(power)
        if self.q_pre_gain != 1.0:
            out = out * self.q_pre_gain
        return out.astype(np.complex64)

    def finish(self, iq, power):
        """Round a noisy example (signal + this noise at `power`) onto the converter grid,
        whose step is q_step times the noise rms. Returns it unchanged when q_step is 0 or
        when there is no noise (power 0): the grid is tied to the noise level, so without
        noise there is no grid to round onto."""
        iq = np.asarray(iq)
        step = self.q_step * np.sqrt(power) if power > 0 else 0.0
        if not np.isfinite(step) or step <= 0:
            return iq.astype(np.complex64)
        oi, oq = self.q_offset
        b = self.q_boxes or {}
        re = _round_on_grid(iq.real, step, oi, b.get("i"))
        im = _round_on_grid(iq.imag, step, oq, b.get("q"))
        return (re + 1j * im).astype(np.complex64)

    def generate_finished(self, n, power, rng, fs=None):
        """Noise on its own, already rounded onto the converter grid (for checks)."""
        return self.finish(self.generate(n, power, rng, fs=fs), power)

    # -- saving --------------------------------------------------------------
    def to_dict(self):
        return {"model_version": MODEL_VERSION, "kind": "fitted_background",
                "psd": [round(float(v), 6) for v in self.psd],
                "q_gain": self.q_gain, "iq_phase": self.iq_phase,
                "wobble_sigma": self.wobble_sigma, "wobble_ms": self.wobble_ms,
                "wobble_sigmas": (None if self.wobble_sigmas is None
                                  else [round(v, 5) for v in self.wobble_sigmas]),
                "fs_hz": self.fs_hz,
                "dc_offset": [round(self.dc_offset.real, 6), round(self.dc_offset.imag, 6)],
                "dc_jitter": round(self.dc_jitter, 6),
                "dc_profile": (None if self.dc_profile is None
                               else [round(float(v), 3) for v in self.dc_profile]),
                "dc_bin_hz": self.dc_bin_hz,
                "q_step": round(self.q_step, 6), "q_offset": [round(v, 4) for v in self.q_offset],
                "q_boxes": (None if self.q_boxes is None else
                            {c: {"kmin": v["kmin"], "edges": [round(float(e), 5) for e in v["edges"]]}
                             for c, v in self.q_boxes.items()}),
                "q_pre_gain": round(self.q_pre_gain, 6),
                "info": self.info}

    @classmethod
    def from_dict(cls, d):
        if d.get("model_version") not in SUPPORTED_VERSIONS:
            raise ValueError(f"unsupported noise model version {d.get('model_version')!r}")
        return cls(d["psd"], d["q_gain"], d["iq_phase"], d["wobble_sigma"], d["wobble_ms"],
                   d.get("fs_hz"), d.get("info"), d.get("wobble_sigmas"),
                   d.get("dc_offset", (0.0, 0.0)), d.get("dc_jitter", 0.0), d.get("dc_profile"),
                   d.get("dc_bin_hz"), d.get("q_step", 0.0), d.get("q_offset", (0.0, 0.0)),
                   d.get("q_boxes"), d.get("q_pre_gain", 1.0))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1)

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))


# ---------------------------------------------------------------------------
# fitting
# ---------------------------------------------------------------------------
def _remove_lines(psd, threshold_db=6.0, size=31, keep_dc=False):
    """Replace narrow lines (bins more than `threshold_db` above a running median)
    with that median. The bin at 0 Hz (the receiver's DC) is always replaced unless keep_dc."""
    from scipy.ndimage import median_filter
    med = median_filter(psd, size=size, mode="wrap")
    out = psd.copy()
    lines = 10 * np.log10(psd / med) > threshold_db
    out[lines] = med[lines]
    if not keep_dc:
        c = len(psd) // 2                                       # 0 Hz in fftshift order
        out[c] = med[c]
    return out / out.mean(), np.flatnonzero(lines)


def _sigma_from_cv(cv, cv_plain):
    """Envelope strength from a measured window-power CV: the measured CV mixes the
    envelope and the plain randomness of coloured Gaussian noise, so solve
    (1 + CV_meas^2) = (1 + CV_env^2)(1 + CV_plain^2), with CV_env^2 = exp(sigma^2) - 1."""
    cv_env2 = max(0.0, (1 + cv ** 2) / (1 + cv_plain ** 2) - 1)
    return float(np.sqrt(np.log1p(cv_env2)))


def _fine_psd(segments, nfft):
    """Welch spectrum at nfft bins (fftshift order), each piece's own average removed,
    pieces weighted by length; None when no piece is long enough."""
    acc, w = None, 0
    for seg in segments:
        if len(seg) < 2 * nfft:
            continue
        _, p = signal.welch(seg - seg.mean(), fs=1.0, nperseg=nfft, return_onesided=False,
                            detrend=False)
        acc = p * len(seg) if acc is None else acc + p * len(seg)
        w += len(seg)
    return None if acc is None else np.fft.fftshift(acc / w)


def measure_dc(segments, fs, psd_coarse, nfft=DC_NFFT, half=DC_HALF_BINS):
    """The 0 Hz part of quiet pieces: (offset, jitter, profile_db, bin_hz), with offset and
    jitter in units of the noise rms. offset = length-weighted mean of the pieces' averages;
    jitter = the extra spread of those averages beyond what the noise itself gives; profile =
    the fine spectrum around 0 Hz over what the coarse model spectrum (DC bin smoothed) gives."""
    segs = [np.asarray(s, dtype=np.complex128) for s in segments if len(s)]
    lens = np.array([len(s) for s in segs], dtype=float)
    means = np.array([s.mean() for s in segs])
    p = float(np.sum([np.sum(np.abs(s) ** 2) for s in segs]) / lens.sum())
    rms = np.sqrt(p)
    offset = complex(np.sum(means * lens) / lens.sum()) / rms
    fine = _fine_psd(segs, nfft)
    profile, bin_hz, gain0 = None, fs / nfft, 1.0
    if fine is not None:
        c = nfft // 2
        f_fine = (np.arange(nfft) - c) / nfft                     # cycles/sample
        f_coarse = np.fft.fftshift(np.fft.fftfreq(len(psd_coarse)))
        base = np.interp(f_fine, f_coarse, psd_coarse, period=1.0)
        ratio = (fine / fine.mean()) / (base / base.mean())
        ref = np.median(np.r_[ratio[c - 4 * half:c - half], ratio[c + half + 1:c + 4 * half + 1]])
        profile = 10 * np.log10(np.maximum(ratio[c - half:c + half + 1] / ref, 1e-3))
        gain0 = 10 ** (profile[half] / 10)
    spread = float(np.sum(np.abs(means) ** 2 * lens) / lens.sum()) / p
    from_noise = gain0 * float(np.mean(1.0 / lens))               # a piece's average of the noise itself
    jitter = float(np.sqrt(max(0.0, spread - abs(offset) ** 2 - from_noise)))
    if abs(offset) ** 2 + jitter ** 2 >= 0.4:                     # implausible: leave the offset out
        offset, jitter = 0j, 0.0
    return offset, jitter, profile, bin_hz


def measure_steps(segments, min_share=0.95, max_levels=4096):
    """The converter grid of quiet pieces: (step, offset_i, offset_q) with step in units of the
    noise rms and offsets as a fraction of a step; step 0 when no regular grid is found."""
    x = np.concatenate([np.asarray(s) for s in segments])
    rms = float(np.sqrt(np.mean(np.abs(x.astype(np.complex128)) ** 2)))

    def grid(v):
        u = np.unique(v.astype(np.float64))
        if len(u) < 3 or len(u) > max_levels:
            return None
        step = float(np.median(np.diff(u)))
        if step <= 0:
            return None
        off = float(np.mod(np.angle(np.mean(np.exp(2j * np.pi * u / step))) / (2 * np.pi), 1.0))
        r = (u / step - off)
        if np.mean(np.abs(r - np.round(r)) < 0.05) < min_share:
            return None
        return step, off

    gi, gq = grid(x.real), grid(x.imag)
    if gi is None or gq is None or abs(gi[0] - gq[0]) > 0.02 * gi[0]:
        return 0.0, 0.0, 0.0
    return gi[0] / rms, gi[1], gq[1]


def measure_boxes(model, segments, max_k=8, min_count=50, n_samples=2_000_000, seed=0, min_width=0.01):
    """The real converter's uneven boxes near zero, for a model that rounds on a grid.

    For each of I and Q: how often the real quiet pieces use each grid value near zero
    (counted as the model's finish() rounds: grid step q_step x the pieces' rms, offset
    q_offset), then the box edges that give the model's own noise before rounding (sampled
    in pieces like the real ones, so wobble and the 0 Hz offset are included) exactly those
    shares. A value used less than even rounding would give gets a narrow box, one used
    more a wide box. Only values with at least `min_count` samples on both sides of an
    edge, and within +-max_k steps, get a measured edge; further out the boxes stay even.
    Because the shares match, the noise power after rounding matches the real one.
    The level of the noise before rounding is then chosen so that the boxes further from
    zero come out even (a real converter's outer boxes are), which keeps strong signals on
    the right scale. Returns (q_boxes table or None, pre_gain)."""
    if model.q_step <= 0:
        return None, 1.0
    segs = [np.asarray(s) for s in segments]
    x = np.concatenate(segs).astype(np.complex128)
    rms = float(np.sqrt(np.mean(np.abs(x) ** 2)))
    if rms <= 0:
        return None, 1.0
    rng = np.random.default_rng(seed)
    pre, total = [], 0
    while total < n_samples:                        # the model's noise before rounding, in pieces
        for s in segs:
            pre.append(model.generate(max(len(s), 256), 1.0, rng))
            total += len(pre[-1])
            if total >= n_samples:
                break
    pre = np.concatenate(pre).astype(np.complex128)
    found = {}
    for c, real, gen, off in (("i", x.real, pre.real, model.q_offset[0]),
                              ("q", x.imag, pre.imag, model.q_offset[1])):
        k = np.round(real / (model.q_step * rms) - off).astype(np.int64)
        g = gen / model.q_step                       # the model's noise in steps (power 1), before the gain
        n = len(k)
        ks, gq = [], []
        for kk in range(-max_k - 1, max_k + 1):
            below = int(np.sum(k <= kk))
            if below >= min_count and n - below >= min_count:
                ks.append(kk)
                gq.append(float(np.quantile(g, below / n)))
        if len(ks) >= 2:
            inside = float(np.mean((k > ks[0]) & (k <= ks[-1])))   # share of samples the edges decide
            found[c] = (np.array(ks), np.array(gq), off, inside)
    if not found:
        return None, 1.0
    # pre-rounding gain a: edges a*g - off should sit at k + 0.5 away from zero
    num = den = 0.0
    for lim in (2.5, 1.5):
        num = den = 0.0
        for ks, gq, off, _ in found.values():
            sel = np.abs(ks + 0.5) >= lim
            num += float(np.sum(gq[sel] * (ks[sel] + 0.5 + off)))
            den += float(np.sum(gq[sel] ** 2))
        if den > 0:
            break
    a = num / den if den > 0 else 1.0
    # the gain may only change when the measured boxes decide nearly every sample (coarse
    # steps): with fine steps most samples are rounded evenly further out, and a gain there
    # would just change the noise power
    if not (0.5 <= a <= 1.5) or min(v[3] for v in found.values()) < 0.99:
        a = 1.0
    out = {}
    for c, (ks, gq, off, _) in found.items():
        e = np.maximum.accumulate(a * gq - off)
        for j in range(1, len(e)):                   # strictly increasing, no empty box
            e[j] = max(e[j], e[j - 1] + min_width)
        out[c] = {"kmin": int(ks[0]), "edges": [float(v) for v in e]}
    return out, a


def _match_spectrum(model, segments, fs, target, nfft, seed, rounds=7, max_samples=6_000_000):
    """The model's spectrum shape corrected so that its FINISHED noise (rounded, with uneven
    boxes) shows the measured spectrum `target`. Rounds of: generate pieces like the real
    ones, measure, scale each bin by target / measured; the best round is kept. Uneven boxes
    spread part of the power over the whole band, so each round closes only part of the gap
    in the quiet parts of the band. The bins at 0 Hz are left to the 0 Hz model part."""
    psd = np.array(model.psd, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    c = len(psd) // 2
    keep = np.zeros(len(psd), bool)
    keep[c - 1:c + 2] = True
    like, total = [], 0
    for sg in segments:
        like.append(sg)
        total += len(sg)
        if total >= max_samples:
            break
    best, best_err = psd / psd.mean(), np.inf
    for r in range(rounds):
        model.psd = psd / psd.mean()
        got = measure_noise(generate_like(model, like, np.random.default_rng(seed + r)), fs, nfft=nfft)["psd"]
        err = float(np.mean(np.abs(10 * np.log10(np.maximum(got, 1e-12) / np.maximum(target, 1e-12)))[~keep]))
        if err < best_err:
            best, best_err = model.psd.copy(), err
        ratio = np.clip(target / np.maximum(got, 1e-12), 0.5, 2.0)
        ratio[keep] = 1.0
        psd = psd * ratio
    model.psd = best
    return best


def fit_noise(segments, fs, nfft=256, win_ms=0.06, remove_lines=False, seed=0,
              varying_wobble=True, dc=True, steps=True, boxes=False):
    """Fit a FittedNoise to quiet pieces (list of complex arrays) sampled at `fs`.

    remove_lines: also smooth away narrow lines (other signals in the air). The DC
    bin is always smoothed (receiver artefact). Default False keeps the in-air lines,
    because they are part of the real background; it is a team choice.
    varying_wobble: keep one wobble strength per quiet stretch (default) instead of one
    number for all; stretches shorter than MIN_WINDOWS wobble windows are not used for it.
    dc: also fit the 0 Hz offset and hump (measure_dc). steps: also fit the converter grid
    (measure_steps). Both default on; turn them off for a version-1 style model.
    boxes: also fit the converter's uneven boxes near zero (measure_boxes; needs steps).
        EXPERIMENTAL, off by default (review of PR 28): the real receivers' rarely used codes
        are fixed codes across their whole range, not only near zero, so this local copy
        cannot reproduce them; and because it lowers the noise before rounding and relies on
        the boxes to add the power back, a strong signal (one of our messages) moves the noise
        floor around it (simulated: -1.6 to +0.8 dB, against 0 dB with even boxes), which a
        detector could learn. The converter's codes belong to the 12-bit rounding step
        (realism.receiver.quantize). When used, the spectrum from before the box correction is
        kept in info["psd_even"], so a fair even-box version can be made (even_box_copy).
    """
    m = measure_noise(segments, fs, nfft=nfft, win_ms=win_ms)
    psd, line_bins = _remove_lines(m["psd"], keep_dc=False) if remove_lines else \
        _remove_lines(m["psd"], threshold_db=np.inf, keep_dc=False)
    psd_measured = np.array(psd, dtype=np.float64)       # what the finished noise should show
    q_gain = m["q_over_i_std"]
    iq_phase = float(np.arcsin(np.clip(m["iq_corr"], -0.99, 0.99)))

    # wobble: measure the plain randomness of this coloured noise on a model without
    # wobble, then remove it from the measured CV (overall, and per stretch)
    plain = FittedNoise(psd, q_gain, iq_phase, 0.0, win_ms, fs)
    rng = np.random.default_rng(seed)
    win = max(1, int(round(win_ms * 1e-3 * fs)))
    sim = plain.generate(max(200 * win, 4 * nfft), 1.0, rng)
    cv_plain = measure_noise([sim], fs, nfft=nfft, win_ms=win_ms)["power_cv"]
    sigma = _sigma_from_cv(m["power_cv"], cv_plain)
    sigmas = [_sigma_from_cv(cv, cv_plain) for cv in m["piece_power_cv"]]
    if not varying_wobble or not sigmas:
        sigmas = None

    info = {"n_samples": m["n_samples"], "n_pieces": len(segments),
            "measured_power_cv": m["power_cv"], "plain_power_cv": cv_plain,
            "measured_excess_kurtosis": m["excess_kurtosis"],
            "lines_removed": bool(remove_lines), "line_bins": [int(b) for b in line_bins],
            "nfft": nfft, "n_wobble_values": 0 if sigmas is None else len(sigmas)}
    typical = sigma if sigmas is None else float(np.median(sigmas))
    dc_off, dc_jit, dc_prof, dc_bin = (0j, 0.0, None, None)
    if dc:
        dc_off, dc_jit, dc_prof, dc_bin = measure_dc(segments, fs, psd)
    q_step, qo_i, qo_q = measure_steps(segments) if steps else (0.0, 0.0, 0.0)
    if q_step > 0:
        # the measured spectrum already holds the converter's flat rounding noise; take it
        # out, or finish() would add it a second time and lift the quiet parts of the band
        floor = q_step ** 2 / 6                 # step^2/12 in I plus the same in Q
        psd = np.maximum(psd - floor, 0.05 * floor)
        psd = psd / psd.mean()
    info.update({"dc_offset_db": float(10 * np.log10(abs(dc_off) ** 2 + 1e-30)),
                 "dc_jitter_db": float(10 * np.log10(dc_jit ** 2 + 1e-30)),
                 "dc_peak_db": None if dc_prof is None else float(dc_prof[len(dc_prof) // 2]),
                 "q_step": q_step})
    model = FittedNoise(psd, q_gain, iq_phase, typical, win_ms, fs, info, sigmas,
                        (dc_off.real, dc_off.imag), dc_jit, dc_prof, dc_bin, q_step, (qo_i, qo_q))
    if boxes and q_step > 0:
        table, gain = measure_boxes(model, segments, seed=seed + 7)
        model.q_boxes = _check_boxes(table)
        model.q_pre_gain = gain if model.q_boxes else 1.0
        model.info["q_pre_gain"] = model.q_pre_gain
        if model.q_boxes:
            # uneven boxes add more (and not quite flat) rounding noise than the even floor
            # taken out above: match the finished noise's spectrum to the measured one. The
            # even-box spectrum is kept, so a fair even-box version of this model can be made
            model.info["psd_even"] = [float(v) for v in model.psd]
            model.psd = _match_spectrum(model, segments, fs, psd_measured, nfft, seed + 11)
            model.info["spectrum_matched_after_boxes"] = True
    model.info["uneven_boxes"] = model.q_boxes is not None
    return model


def even_box_copy(model):
    """The same model with even converter boxes, for a FAIR comparison with a model fitted
    with uneven boxes: its spectrum must be the one from before the box correction (the
    corrected one is only right together with the uneven boxes; reusing it leaves the even
    version 0.7-1.4 dB low in the quiet parts of the band). A model without boxes is returned
    as it is. A model with boxes saved before info["psd_even"] existed cannot be made fair:
    it stops with a clear error (refit it without --uneven-boxes)."""
    if model.q_boxes is None:
        return model
    psd_even = model.info.get("psd_even")
    if not psd_even:
        raise ValueError("this model has uneven boxes but no info['psd_even'] (fitted before it "
                         "was kept): refit it without --uneven-boxes for an even-box version")
    d = model.to_dict()
    d["psd"], d["q_boxes"], d["q_pre_gain"] = list(psd_even), None, 1.0
    return FittedNoise.from_dict(d)


def compare(real, generated):
    """How close generated noise is to real noise, from two measure_noise() results.
    Returns plain numbers; the caller decides what is close enough."""
    db = lambda p: 10 * np.log10(np.maximum(p, 1e-12))
    return {
        "psd_mean_abs_diff_db": float(np.mean(np.abs(db(real["psd"]) - db(generated["psd"])))),
        "q_over_i_std_diff": float(generated["q_over_i_std"] - real["q_over_i_std"]),
        "iq_corr_diff": float(generated["iq_corr"] - real["iq_corr"]),
        "power_cv_real": real["power_cv"], "power_cv_generated": generated["power_cv"],
        "piece_cv_median_real": _q(real, 50), "piece_cv_median_generated": _q(generated, 50),
        "piece_cv_p90_real": _q(real, 90), "piece_cv_p90_generated": _q(generated, 90),
        "kurtosis_real": real["excess_kurtosis"], "kurtosis_generated": generated["excess_kurtosis"],
    }


def _q(stats, pct):
    v = stats.get("piece_power_cv") or [np.nan]
    return float(np.percentile(v, pct))


def generate_like(model, segments, rng):
    """Generated pieces with the same lengths as `segments` (one generate() call each,
    so each piece gets its own wobble strength, like one example in the pipeline),
    rounded onto the converter grid when the model has one, like the real pieces."""
    fin = getattr(model, "generate_finished", None)
    return [fin(len(s), 1.0, rng) if fin else model.generate(len(s), 1.0, rng) for s in segments]


def remove_events(segments, fs, win_ms=0.06, threshold_db=1.0, pad_windows=1, min_windows=8):
    """Cut short transmissions out of quiet pieces.

    In each piece, a 0.06 ms window whose power is more than `threshold_db` above
    the piece's median is marked as an event, together with `pad_windows` windows on
    each side. What is left is split into clean runs; runs shorter than `min_windows`
    windows are dropped. Only upward bumps are removed (packets add power).

    Returns (clean_pieces, stats) with stats: removed_fraction (share of the quiet
    time cut out), n_events (separate marked runs), n_clean_pieces and origin (for each
    clean piece, the index of the segment it came from).
    """
    win = max(1, int(round(win_ms * 1e-3 * fs)))
    limit = 10 ** (threshold_db / 10)
    clean, origin, total, removed, events = [], [], 0, 0, 0
    for i_seg, seg in enumerate(segments):
        seg = np.asarray(seg)
        nw = len(seg) // win
        total += nw * win
        if nw == 0:
            continue
        wp = np.mean(np.abs(seg[:nw * win]).reshape(nw, win) ** 2, axis=1)
        bad = wp > limit * np.median(wp)
        if bad.any():
            edges = np.diff(np.concatenate(([0], bad.astype(np.int8), [0])))
            events += int((edges == 1).sum())
            grown = bad.copy()
            for k in range(1, pad_windows + 1):
                grown[k:] |= bad[:-k]
                grown[:-k] |= bad[k:]
            bad = grown
        removed += int(bad.sum()) * win
        good = ~bad
        edges = np.diff(np.concatenate(([0], good.astype(np.int8), [0])))
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            if b - a >= min_windows:
                clean.append(seg[a * win:b * win])
                origin.append(i_seg)
            else:
                removed += (b - a) * win
    stats = {"removed_fraction": removed / total if total else 0.0,
             "n_events": events, "n_clean_pieces": len(clean), "origin": origin}
    return clean, stats


def spectrum_blocks(psds, fs, above_db=3.0, min_mhz=2.0, nbins=64, edge_mhz=27.0, min_others=3):
    """Bands where one recording's noise spectrum stands above the other recordings'.

    The recordings share one receiver, so their noise spectra share its shape (the six DJI
    drones agree within about 0.5 dB); a band signal belongs to one recording. A band that is
    on in (nearly) all of a recording's quiet time cannot be found inside that recording
    (remove_band_signals needs some clean time for its floor), but it stays in the fitted
    spectrum, where it stands as a block above the median of the other recordings.
    psds: {name: spectrum (any number of bins, fftshift order)}. Returns {name: band} for the
    recordings with at least `min_mhz` of neighbouring bins more than `above_db` above the
    others' median (the 0 Hz bins and the band edges beyond +-edge_mhz are left out), e.g.
    {"MA1_0010_01": "+6.0 to +16.3"}. Needs at least `min_others` other recordings."""
    names = list(psds)
    if len(names) < min_others + 1:
        return {}
    f = np.fft.fftshift(np.fft.fftfreq(nbins, 1 / fs)) / 1e6
    fs_mhz = fs / 1e6                                           # widths scale down at low sample rates
    use = (np.abs(f) > min(0.6, 0.02 * fs_mhz)) & (np.abs(f) <= min(edge_mhz, 0.45 * fs_mhz))
    min_mhz = min(min_mhz, fs_mhz / 16)
    db = {}
    for k in names:
        p = np.asarray(psds[k], dtype=np.float64)
        if len(p) != nbins:
            p = np.interp(np.linspace(0, 1, nbins, endpoint=False) + 0.5 / nbins,
                          np.linspace(0, 1, len(p), endpoint=False) + 0.5 / len(p), p)
        p = p / np.median(p[use])
        db[k] = 10 * np.log10(np.maximum(p, 1e-30))
    width = max(1, int(np.ceil(min_mhz / (fs / nbins / 1e6))))
    out = {}
    for k in names:
        ref = np.median(np.array([db[j] for j in names if j != k]), axis=0)
        hot = ((db[k] - ref) > above_db) & use
        gap = np.flatnonzero(~use & (np.abs(f) <= edge_mhz))      # the 0 Hz bins, never judged
        if len(gap) and gap[0] > 0 and gap[-1] + 1 < nbins and hot[gap[0] - 1] and hot[gap[-1] + 1]:
            hot[gap] = True                                       # a block across the centre stays one block
        edges = np.diff(np.concatenate(([0], hot.astype(np.int8), [0])))
        runs = [(a, b) for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)) if b - a >= width]
        if runs:
            a, b = max(runs, key=lambda r: r[1] - r[0])
            half = (f[1] - f[0]) / 2
            out[k] = f"{f[a] - half:+.1f} to {f[b - 1] + half:+.1f}"
    return out


def _two_group_split(v, min_gap=1.5, min_share=0.02, spreads=4.0):
    """The value that best splits v into a low and a high group (Otsu), or None when the two
    groups are not clearly apart: their means less than `min_gap` apart or less than `spreads`
    typical spreads apart (one bell-shaped group split in two gives about 2.7), or either
    group under `min_share` of the values."""
    v = np.sort(np.asarray(v, dtype=np.float64))
    n = len(v)
    if n < 20:
        return None
    c = np.cumsum(v)
    k = np.arange(1, n)                                       # split after k values
    m_lo, m_hi = c[:-1] / k, (c[-1] - c[:-1]) / (n - k)
    score = k * (n - k) * (m_hi - m_lo) ** 2
    lo_ok = (k >= max(2, min_share * n)) & (n - k >= max(2, min_share * n))
    if not lo_ok.any():
        return None
    j = int(np.argmax(np.where(lo_ok, score, -1)))
    split = (v[j] + v[j + 1]) / 2
    low, high = v[:j + 1], v[j + 1:]
    gap = float(high.mean() - low.mean())
    sd = float(np.sqrt((np.var(low) + np.var(high)) / 2))
    if gap < min_gap or gap < spreads * sd:
        return None
    return float(split)


def remove_band_signals(segments, fs, win_ms=0.06, above_db=3.0, nbins=64, min_bins=2,
                        floor_share=0.05, edge_mhz=27.0, pad_blocks=1, min_windows=8, nfft=256,
                        min_frames=8):
    """Cut out the moments when part of the spectrum is switched on: a signal in a band
    (for example a drone's 10 MHz video link that the burst detector does not mark as active).

    The quiet pieces are looked at in short blocks: one 0.06 ms window, or several when a window
    holds fewer than `min_frames` spectra of `nfft` samples (low sample rates), so every decision
    rests on a steady spectrum. Each block gets a coarse spectrum (`nbins` bins) with its own
    overall level taken out, so a change of the whole band (wobble, gain) is never cut. The floor
    is the average of the `floor_share` blocks with the least power. A block is a band-signal
    block when at least `min_bins` neighbouring bins are more than `above_db` above the floor.
    The 0 Hz bins and the outer band edges (beyond +-`edge_mhz`) are ignored. Marked blocks get
    `pad_blocks` neighbours on each side; the clean runs left must be at least `min_windows`
    windows long.

    The floor needs some truly clean time. It is found in two passes: first the `floor_share`
    (5%) blocks with the least extra power, which finds a band even when it is on about 95% of
    the quiet time; then the quietest 20% of the blocks NOT marked in the first pass (at least
    as many as in the first pass), which removes the bias of picking so few blocks; the blocks
    are then marked again. Once the band is known (the widest run of bins hot in many marked
    blocks), the blocks' average excess over the whole band is split into an "off" and an "on"
    group where the two are clearly apart (_two_group_split); averaged over the band, the
    excess is far steadier than bin by bin, so a band near the threshold is still found.
    When a band is on (nearly) ALL the time, nothing stands above the floor and nothing is
    cut: spectrum_blocks(), comparing recordings, is the check for that case.

    Returns (clean_pieces, stats) with stats: removed_fraction, n_band_events (separate marked
    runs), n_clean_pieces, band_mhz (the most often marked band, e.g. "-5.6 to +3.8", or ""),
    n_unchecked (pieces too short to judge, kept as they are) and origin (for each clean
    piece, the index of the segment it came from).
    """
    segs = [np.asarray(sg) for sg in segments]
    keep_all = {"removed_fraction": 0.0, "n_band_events": 0, "n_clean_pieces": len(segs), "band_mhz": "",
                "n_unchecked": len(segs), "origin": list(range(len(segs)))}
    win = max(1, int(round(win_ms * 1e-3 * fs)))
    nbins = min(nbins, nfft)
    per = nfft // nbins
    wpb = max(1, int(np.ceil(min_frames * nfft / win)))         # windows per block
    blk = wpb * win
    fpb = blk // nfft                                            # spectra per block
    f = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)).reshape(nbins, per).mean(axis=1) / 1e6
    use = (np.abs(f) > max(0.6, 1.5 * abs(f[1] - f[0]))) & (np.abs(f) <= edge_mhz)
    if use.sum() < min_bins + 2:
        return list(segs), keep_all
    hann = np.hanning(nfft)
    rel, level, owners = [], [], []
    for k, seg in enumerate(segs):
        nb = len(seg) // blk
        if nb == 0:
            continue
        x = seg[:nb * blk].reshape(nb, blk)[:, :fpb * nfft].reshape(nb, fpb, nfft)
        p = np.abs(np.fft.fft(x * hann, axis=2)) ** 2
        p = np.fft.fftshift(p.mean(axis=1), axes=1).reshape(nb, nbins, per).mean(axis=2) + 1e-30
        lvl = np.median(p[:, use], axis=1, keepdims=True)
        rel.append(p / lvl)
        level.append(p[:, use].mean(axis=1) / lvl[:, 0])          # extra power over the block's own level
        owners.append(k)
    if not rel:
        return list(segs), keep_all
    allr, alll = np.concatenate(rel), np.concatenate(level)
    low = alll <= np.quantile(alll, floor_share)                 # a band signal lifts part of the band: off blocks are lowest
    floor = allr[low].mean(axis=0)

    def marked(r, fl):
        hot = (10 * np.log10(r / fl) > above_db) & use
        run = hot.copy()
        for j in range(1, min_bins):                              # min_bins neighbouring hot bins
            run[:, :-j] &= hot[:, j:]
        return hot, run.any(axis=1)

    first = marked(allr, floor)[1]
    n_first = int(low.sum())
    if (~first).sum() >= n_first:                                 # second pass: the quietest unmarked blocks
        free = np.flatnonzero(~first)
        take = max(n_first, int(0.2 * len(free)))
        floor = allr[free[np.argsort(alll[free])[:take]]].mean(axis=0)
    total = sum(len(sg) for sg in segs)
    hot_all, bad_all = marked(allr, floor)
    counts = hot_all[bad_all].sum(axis=0)
    # the band itself: the widest run of bins hot in many marked blocks
    band_bins = np.zeros(nbins, bool)
    if bad_all.mean() >= 0.01 and counts.max() > 0:
        often = counts >= 0.3 * counts.max()
        gap = np.flatnonzero(~use & (np.abs(f) <= edge_mhz))          # the 0 Hz bins, never judged
        if len(gap) and gap[0] > 0 and gap[-1] + 1 < nbins and often[gap[0] - 1] and often[gap[-1] + 1]:
            often[gap] = True                                     # a band across the centre stays one band
        e = np.diff(np.concatenate(([0], often.astype(np.int8), [0])))
        runs = [(a, b) for a, b in zip(np.flatnonzero(e == 1), np.flatnonzero(e == -1)) if b - a >= min_bins]
        if runs:
            a, b = max(runs, key=lambda r: r[1] - r[0])
            band_bins[a:b] = True
            band_bins &= use
    if band_bins.any():
        # judged over the whole band, a block's excess is far steadier than bin by bin, so a
        # band near the threshold is still found where it is on: half the threshold there
        excess = np.mean(10 * np.log10(allr[:, band_bins] / floor[band_bins]), axis=1)
        cut_at = _two_group_split(excess, min_gap=above_db / 2)
        if cut_at is not None:
            bad_all = bad_all | (excess > cut_at)
    starts = np.cumsum([0] + [len(r) for r in rel])
    out = {k: [seg] for k, seg in enumerate(segs)}                # too short to judge: kept as is
    removed, events = 0, 0
    for i_seg, k in enumerate(owners):
        seg = segs[k]
        bad = bad_all[starts[i_seg]:starts[i_seg + 1]]
        if not bad.any():
            out[k] = [seg]
            continue
        edges = np.diff(np.concatenate(([0], bad.astype(np.int8), [0])))
        events += int((edges == 1).sum())
        grown = bad.copy()
        for j in range(1, pad_blocks + 1):
            grown[j:] |= bad[:-j]
            grown[:-j] |= bad[j:]
        good = np.repeat(~grown, wpb)                             # per window
        tail = len(seg) - len(good) * win                         # the end that did not fill a block
        good = np.concatenate((good, np.full(int(np.ceil(tail / win)), bool(good[-1]))))
        edges = np.diff(np.concatenate(([0], good.astype(np.int8), [0])))
        kept, parts = 0, []
        for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
            piece = seg[a * win:b * win]
            if b - a >= min_windows and len(piece):
                parts.append(piece)
                kept += len(piece)
        out[k] = parts
        removed += len(seg) - kept
    clean, origin = [], []
    for k in range(len(segs)):                                    # original order, so later splits do not shift
        clean += out[k]
        origin += [k] * len(out[k])
    band = ""
    if band_bins.any() and removed >= 0.01 * total:                  # name a band only when it really was on
        idx = np.flatnonzero(band_bins)
        half = abs(f[1] - f[0]) / 2
        band = f"{f[idx[0]] - half:+.1f} to {f[idx[-1]] + half:+.1f}"
    return clean, {"removed_fraction": removed / total if total else 0.0, "n_band_events": events,
                   "n_clean_pieces": len(clean), "band_mhz": band,
                   "n_unchecked": len(segs) - len(set(owners)), "origin": origin}


def recording_model_names(catalog):
    """One model-file name per catalog row: the .dat file name without its folder or
    extension (the drone model if there is none), with #2, #3 added when a name repeats.
    The fit script saves '<name>.json' (with '#' turned into '_'); the pipeline looks
    the files up with the same names."""
    import os
    names, seen = [], {}
    for _, row in catalog.iterrows():
        name = os.path.splitext(os.path.basename(str(row.get("source_file", ""))))[0] \
            or str(row["drone_model"])
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}#{seen[name]}")
    return names


def model_file_name(name):
    import re
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".json"


def split_half(segments, origin=None):
    """Alternate quiet pieces into a fit half and a held-out half (0, 2, 4... / 1, 3, 5...).

    With `origin` (for each piece, the quiet stretch it was cut from), whole stretches are
    shared out instead, so neighbouring slices of one stretch never land in both halves:
    longest stretch first, each goes to the half with less noise so far (the cuts leave
    stretches of very different lengths, and plain alternation can give one half twice
    as much as the other). The pieces keep their original order within each half."""
    if origin is None:
        return segments[0::2], segments[1::2]
    size = {}
    for p, o in zip(segments, origin):
        size[o] = size.get(o, 0) + len(p)
    side, have = {}, [0, 0]
    for o in sorted(size, key=lambda k: -size[k]):   # longest first, then fill the smaller half
        h = 0 if have[0] <= have[1] else 1
        side[o] = h
        have[h] += size[o]
    fit = [p for p, o in zip(segments, origin) if side[o] == 0]
    held = [p for p, o in zip(segments, origin) if side[o] == 1]
    return fit, held


def clean_like_fit(segments, fs, model=None):
    """Clean real quiet pieces the way `model` was fitted: band signals cut out first, then
    other radios' packets, with the settings stored in the model file (band_cut, band_db,
    event_cut, event_db). A model without them (fitted before 11 December 2026) counts as
    fitted with both cuts at the defaults (3 dB, 1 dB).
    Returns (clean_pieces, origin, band_stats, event_stats); origin = for each clean piece,
    the index of the segment it came from, so pieces of one stretch can be kept together."""
    info = getattr(model, "info", None) or {}
    pieces, origin = list(segments), list(range(len(segments)))
    bs = {"removed_fraction": 0.0, "n_band_events": 0, "band_mhz": ""}
    ev = {"removed_fraction": 0.0, "n_events": 0}
    if info.get("band_cut", True):
        pieces, bs = remove_band_signals(pieces, fs, above_db=float(info.get("band_db", 3.0)))
        origin = bs["origin"]
    if info.get("event_cut", True):
        pieces, ev = remove_events(pieces, fs, threshold_db=float(info.get("event_db", 1.0)))
        origin = chain_origin(origin, ev["origin"])
    return pieces, origin, bs, ev


def chain_origin(*origins):
    """Combine origin lists of cuts applied one after another: the last list indexes the
    pieces of the one before it, and so on back to the first segments."""
    out = list(origins[-1])
    for prev in reversed(origins[:-1]):
        out = [prev[i] for i in out]
    return out

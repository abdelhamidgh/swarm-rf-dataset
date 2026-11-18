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
and anything that only shows up during a drone burst (we cannot measure noise
under a burst). See the module tests and docs for the held-out check.
"""
import json

import numpy as np
from scipy import signal

MODEL_VERSION = 1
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
    """

    def __init__(self, psd, q_gain=1.0, iq_phase=0.0, wobble_sigma=0.0, wobble_ms=0.06,
                 fs_hz=None, info=None, wobble_sigmas=None):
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

    def generate(self, n, power, rng, fs=None):
        """`n` complex64 samples with mean power `power` (in expectation)."""
        fs = fs or self.fs_hz
        if fs is None:
            raise ValueError("the model has no sample rate; pass fs")
        w = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)
        x = np.fft.ifft(np.fft.fft(w) * self._shape(n))        # coloured, power ~1
        env = self._envelope(n, fs, rng)
        if env is not None:
            x = x * env
        i, q = x.real, x.imag                                   # each power ~1/2
        q2 = self.q_gain * (q * np.cos(self.iq_phase) + i * np.sin(self.iq_phase))
        scale = np.sqrt(power / ((1 + self.q_gain ** 2) / 2))
        return (scale * (i + 1j * q2)).astype(np.complex64)

    # -- saving --------------------------------------------------------------
    def to_dict(self):
        return {"model_version": MODEL_VERSION, "kind": "fitted_background",
                "psd": [round(float(v), 6) for v in self.psd],
                "q_gain": self.q_gain, "iq_phase": self.iq_phase,
                "wobble_sigma": self.wobble_sigma, "wobble_ms": self.wobble_ms,
                "wobble_sigmas": (None if self.wobble_sigmas is None
                                  else [round(v, 5) for v in self.wobble_sigmas]),
                "fs_hz": self.fs_hz, "info": self.info}

    @classmethod
    def from_dict(cls, d):
        if d.get("model_version") != MODEL_VERSION:
            raise ValueError(f"unsupported noise model version {d.get('model_version')!r}")
        return cls(d["psd"], d["q_gain"], d["iq_phase"], d["wobble_sigma"], d["wobble_ms"],
                   d.get("fs_hz"), d.get("info"), d.get("wobble_sigmas"))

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


def fit_noise(segments, fs, nfft=256, win_ms=0.06, remove_lines=False, seed=0,
              varying_wobble=True):
    """Fit a FittedNoise to quiet pieces (list of complex arrays) sampled at `fs`.

    remove_lines: also smooth away narrow lines (other signals in the air). The DC
    bin is always smoothed (receiver artefact). Default False keeps the in-air lines,
    because they are part of the real background; it is a team choice.
    varying_wobble: keep one wobble strength per quiet stretch (default) instead of one
    number for all; stretches shorter than MIN_WINDOWS wobble windows are not used for it.
    """
    m = measure_noise(segments, fs, nfft=nfft, win_ms=win_ms)
    psd, line_bins = _remove_lines(m["psd"], keep_dc=False) if remove_lines else \
        _remove_lines(m["psd"], threshold_db=np.inf, keep_dc=False)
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
    return FittedNoise(psd, q_gain, iq_phase, typical, win_ms, fs, info, sigmas)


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
    so each piece gets its own wobble strength, like one example in the pipeline)."""
    return [model.generate(len(s), 1.0, rng) for s in segments]


def remove_events(segments, fs, win_ms=0.06, threshold_db=1.0, pad_windows=1, min_windows=8):
    """Cut short transmissions out of quiet pieces.

    In each piece, a 0.06 ms window whose power is more than `threshold_db` above
    the piece's median is marked as an event, together with `pad_windows` windows on
    each side. What is left is split into clean runs; runs shorter than `min_windows`
    windows are dropped. Only upward bumps are removed (packets add power).

    Returns (clean_pieces, stats) with stats: removed_fraction (share of the quiet
    time cut out), n_events (separate marked runs) and n_clean_pieces.
    """
    win = max(1, int(round(win_ms * 1e-3 * fs)))
    limit = 10 ** (threshold_db / 10)
    clean, total, removed, events = [], 0, 0, 0
    for seg in segments:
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
            else:
                removed += (b - a) * win
    stats = {"removed_fraction": removed / total if total else 0.0,
             "n_events": events, "n_clean_pieces": len(clean)}
    return clean, stats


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


def split_half(segments):
    """Alternate quiet pieces into a fit half and a held-out half (0, 2, 4... / 1, 3, 5...)."""
    return segments[0::2], segments[1::2]

"""The receiver's 12-bit converter, measured per recording  (owner: Member 2, Mohammad Ghabboun).

Facts this module is built on (DroneDetect recordings, Nuand bladeRF):
  - every value in a .dat file is exactly code / 2048, with `code` a whole 12-bit number;
  - the converter does not use all codes equally: in I about every 16th code is never used, in Q
    many codes are about half as wide. The pattern differs between recordings, so it is measured
    per recording (probably a digital gain/phase/DC correction after the converter, rounded again;
    the cause is a hypothesis, the pattern is measured);
  - one recording clips (AIR_0010_00) at limits that are not exactly -2048 / +2047.

The pipeline works on normalized recordings (conditioning.normalize: average removed, divided by
the spread), so the converter file also stores the average and spread that normalize used, to go
back to codes exactly.

Converter file: one JSON per recording, `<recording>.json` (names as for the noise models), made
once from the raw .dat by scripts/measure_converter.py. Used by realism.receiver.quantize.
"""
import json
import os

import numpy as np

FORMAT = "swarmrf-converter-1"


# ---------------------------------------------------------------------------
# units: normalized values <-> codes
# ---------------------------------------------------------------------------
def normalization(iq):
    """The average and spread conditioning.normalize uses, computed exactly the same way
    (complex64 average, float32 spread)."""
    iq = np.asarray(iq, dtype=np.complex64)
    return iq.mean(), np.sqrt(iq.var())


def raw_codes(raw, scale=2048):
    """Whole codes of a raw recording (complex64 values code/scale). Raises if any value is off
    the grid, i.e. the file is not a plain 12-bit recording."""
    r = np.asarray(raw).view(np.float32) if np.iscomplexobj(raw) else np.asarray(raw, np.float32)
    k = r.astype(np.float64) * scale
    kr = np.round(k)
    off = np.abs(k - kr)
    if off.size and float(off.max()) > 1e-6:
        raise ValueError(f"{int(np.sum(off > 1e-6))} values are not whole codes / {scale}: "
                         "not a plain 12-bit recording")
    return kr[0::2].astype(np.int32), kr[1::2].astype(np.int32)


# ---------------------------------------------------------------------------
# measuring the converter
# ---------------------------------------------------------------------------
def _windows(ci, cq, win):
    """Mean power of each window of `win` samples (codes, noise average removed roughly)."""
    n = len(ci) // win * win
    i = ci[:n].astype(np.float32) - np.float32(np.median(ci[:min(n, 2_000_000)]))
    q = cq[:n].astype(np.float32) - np.float32(np.median(cq[:min(n, 2_000_000)]))
    p = (i * i + q * q).reshape(-1, win).mean(axis=1)
    return p, n


def strong_and_quiet(ci, cq, win=64, strong_db=15.0, quiet_ratio=2.0):
    """Masks of strong samples (windows at least `strong_db` above the quiet level, and both
    neighbouring windows too: inside bursts) and quiet samples (windows below quiet_ratio x the
    quiet level: receiver noise only). Quiet level = the 10th percentile of the window powers
    (the drones transmit far less than 90% of the time)."""
    p, n = _windows(ci, cq, win)
    med = float(np.percentile(p, 10))
    s = p > med * 10 ** (strong_db / 10)
    s[1:-1] &= s[:-2] & s[2:]
    s[[0, -1]] = False
    qm = p < med * quiet_ratio
    strong = np.zeros(len(ci), bool)
    quiet = np.zeros(len(ci), bool)
    strong[:n] = np.repeat(s, win)
    quiet[:n] = np.repeat(qm, win)
    return strong, quiet


def _smooth_counts(cnt, period=16, window=41):
    """The smooth count level under a code pattern: the average over one whole period of `period`
    codes, then of 2 neighbours (this removes any pattern repeating every 2, 4, 8 or 16 codes
    exactly), with its curvature bias taken out (the average of a curved count shape is off by
    half the kernel's variance times the second derivative)."""
    from scipy.signal import savgol_filter
    k = np.convolve(np.ones(period) / period, np.ones(2) / 2)       # length period + 1, centred
    a = np.convolve(cnt, k, mode="same")
    var = float(np.sum(k * (np.arange(len(k)) - (len(k) - 1) / 2) ** 2))
    if len(a) > window + 2:
        a = a - 0.5 * var * savgol_filter(a, window, 4, deriv=2, mode="interp")
    return a


def code_widths(codes, window=41, min_count=400, exclude=()):
    """Box width of every code by the code density (histogram) test: in strong signals the values
    spread smoothly over many codes, so each code's count divided by the smooth count level
    around it is its width (1 = even, 0 = never used).

    Returns (kmin, widths): widths for codes kmin.. where the smooth level has at least
    `min_count` samples (one contiguous range around the centre); codes outside are unmeasured
    (even). `exclude`: codes left out of the fit (e.g. the clipping limits)."""
    codes = np.asarray(codes)
    if codes.size == 0:
        return None, np.zeros(0)
    lo, hi = int(codes.min()), int(codes.max())
    cnt = np.bincount(codes - lo, minlength=hi - lo + 1).astype(np.float64)
    ks = np.arange(lo, hi + 1)
    use = np.ones(len(cnt), bool)
    for e in exclude:
        if lo <= e <= hi:
            use[e - lo] = False
    fit_in = np.where(use, cnt, np.interp(ks, ks[use], cnt[use]) if use.any() else 0.0)
    if len(cnt) < window + 2:
        return None, np.zeros(0)
    base = _smooth_counts(fit_in, window=window)
    # the ends of the range, where the average reaches past the last code, are not measured
    edge = np.zeros(len(cnt), bool)
    edge[:9] = edge[-9:] = True
    ok = (base >= min_count) & use & ~edge
    if not ok.any():
        return None, np.zeros(0)
    # one contiguous range: from the first to the last code with enough counts, gaps filled even
    first, last = int(np.flatnonzero(ok)[0]), int(np.flatnonzero(ok)[-1])
    w = np.ones(last - first + 1)
    sel = ok[first:last + 1]
    w[sel] = cnt[first:last + 1][sel] / base[first:last + 1][sel]
    w = np.maximum(w, 0.0)
    w[sel & (cnt[first:last + 1] == 0)] = 0.0
    if w[sel].mean() > 0:
        w[sel] = w[sel] / w[sel].mean()               # keep the scale: average width 1
    return lo + first, w


def measure_converter(raw, name="", source_file="", fs=60e6, start_s=0.0, stop_s=None, bits=12,
                      win=64, strong_db=15.0, min_count=400, rail_min_count=100):
    """The converter file (dict) of one raw recording (complex64, values code / 2^(bits-1)).

    The average and spread are always taken over the WHOLE recording (as normalize does); the code
    table, limits and quiet-noise values over [start_s, stop_s) only (for held-out checks)."""
    scale = 2 ** (bits - 1)
    raw = np.asarray(raw, dtype=np.complex64)
    mean, std = normalization(raw)
    a = int(round(start_s * fs))
    b = len(raw) if stop_s is None else min(len(raw), int(round(stop_s * fs)))
    ci, cq = raw_codes(raw[a:b], scale)
    strong, quiet = strong_and_quiet(ci, cq, win=win, strong_db=strong_db)
    out = {"format": FORMAT, "recording": name, "source_file": os.path.basename(str(source_file)),
           "n_samples": int(len(raw)), "fs_hz": float(fs), "bits": int(bits), "code_scale": scale,
           "norm_mean": [float(np.real(mean)), float(np.imag(mean))], "norm_std": float(std),
           "measured_on_s": [a / fs, b / fs], "strong_share": float(strong.mean()),
           "quiet_share": float(quiet.mean())}
    for c, k in (("i", ci), ("q", cq)):
        lo, hi = int(k.min()), int(k.max())
        n_lo, n_hi = int(np.sum(k == lo)), int(np.sum(k == hi))
        rails_measured = [n_lo >= rail_min_count, n_hi >= rail_min_count]
        rails = [lo if rails_measured[0] else -scale, hi if rails_measured[1] else scale - 1]
        clipped = (n_lo if rails_measured[0] else 0) + (n_hi if rails_measured[1] else 0)
        exclude = [r for r, m in zip(rails, rails_measured) if m]
        kmin, w = code_widths(k[strong], min_count=min_count, exclude=exclude)
        kq = k[quiet].astype(np.float64)
        var = float(kq.var()) if kq.size else 1.0
        out[c] = {
            "kmin": kmin, "widths": [round(float(x), 4) for x in w],
            "empty_codes": [int(kmin + j) for j in np.flatnonzero(w == 0)] if kmin is not None else [],
            "rails": rails, "rails_measured": rails_measured,
            "clipped_share": clipped / len(k),
            "noise_mean": float(kq.mean()) if kq.size else 0.0,
            "noise_sd_codes": float(np.sqrt(var)),
            # spread of the smooth noise before rounding (Sheppard: rounding adds 1/12 code^2)
            "noise_sd_analog": float(np.sqrt(max(var - 1 / 12, 0.25 * var))),
        }
    return out


def save_converter(d, folder):
    from ..noise_model import model_file_name
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, model_file_name(d["recording"]))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    return path


def load_converter(folder, recording_name):
    """The Converter of one recording (its own file; there is no default: rounding with another
    recording's table would be wrong)."""
    from ..noise_model import model_file_name
    path = os.path.join(folder, model_file_name(recording_name))
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no converter file for {recording_name!r} in {folder} "
                                "(make it with scripts/measure_converter.py)")
    with open(path, encoding="utf-8") as f:
        return Converter(json.load(f), where=path)


# ---------------------------------------------------------------------------
# the converter as a function: smooth value -> code
# ---------------------------------------------------------------------------
class _Channel:
    """One channel's boxes: measured widths for kmin..kmax, even boxes outside."""

    def __init__(self, d, where):
        self.rails = (int(d["rails"][0]), int(d["rails"][1]))
        self.noise_mean = float(d["noise_mean"])
        self.noise_sd = float(d["noise_sd_analog"])
        if not self.noise_sd > 0:
            raise ValueError(f"{where}: noise_sd_analog must be > 0")
        w = np.asarray(d.get("widths") or [], dtype=np.float64)
        if d.get("kmin") is None or w.size == 0:
            self.kmin, self.w = 0, np.ones(1)           # no table: even boxes everywhere
        else:
            if np.any(w < 0) or not np.all(np.isfinite(w)) or w.sum() <= 0:
                raise ValueError(f"{where}: code widths must be finite and >= 0")
            self.kmin, self.w = int(d["kmin"]), w
        e = np.concatenate(([0.0], np.cumsum(self.w)))
        ks = self.kmin + np.arange(len(self.w))
        centre = e[:-1] + self.w / 2
        has = self.w > 0
        off = float(np.mean(ks[has] - centre[has]))     # box centres on average at their code
        self.lower = e[:-1] + off                       # box of code kmin+j: [lower[j], upper[j])
        self.upper = e[1:] + off
        self.kmax = self.kmin + len(self.w) - 1
        self.empty = set(int(k) for k in ks[~has])

    def code_of(self, v):
        """The code the converter gives for smooth values `v` (in code units)."""
        v = np.asarray(v, dtype=np.float64)
        k = self.kmin + np.searchsorted(self.upper, v, side="right")
        below = v < self.lower[0]
        above = v >= self.upper[-1]
        k = np.where(below, self.kmin - np.ceil(self.lower[0] - v), k)
        k = np.where(above, self.kmax + 1 + np.floor(v - self.upper[-1]), k)
        return k.astype(np.int64)

    def box(self, k):
        """[low, high) of the boxes of codes `k`. A code measured as never used gets an even box
        (width 1) around its position, so a sample on it can still be handled."""
        k = np.asarray(k, dtype=np.int64)
        j = np.clip(k - self.kmin, 0, len(self.w) - 1)
        lo, hi = self.lower[j].copy(), self.upper[j].copy()
        empty = (hi <= lo) & (k >= self.kmin) & (k <= self.kmax)
        lo = np.where(empty, lo - 0.5, lo)
        hi = np.where(empty, lo + 1.0, hi)
        below, above = k < self.kmin, k > self.kmax
        lo = np.where(below, self.lower[0] - (self.kmin - k), lo)
        hi = np.where(below, self.lower[0] - (self.kmin - k) + 1, hi)
        lo = np.where(above, self.upper[-1] + (k - self.kmax - 1), lo)
        hi = np.where(above, self.upper[-1] + (k - self.kmax), hi)
        return lo, hi, empty

    def fill_in(self, k, rng):
        """A smooth value inside the box of each code `k`, drawn from the receiver noise's bell
        shape (normal with this channel's quiet-noise average and spread, cut to the box): the
        likely value of the noise before the converter rounded it."""
        lo, hi, empty = self.box(k)
        return _cut_normal(lo, hi, self.noise_mean, self.noise_sd, rng), empty


def _cut_normal(lo, hi, mu, sd, rng):
    """Draws from a normal(mu, sd) cut to [lo, hi), elementwise (inverse-CDF, using the lower tail
    on both sides for precision; even draw when the box is too far out to compute)."""
    from scipy.special import ndtr, ndtri
    a, b = (lo - mu) / sd, (hi - mu) / sd
    flip = a > 0
    a2, b2 = np.where(flip, -b, a), np.where(flip, -a, b)
    pa, pb = ndtr(a2), ndtr(b2)
    u = rng.random(len(lo))
    with np.errstate(all="ignore"):
        z = ndtri(pa + u * (pb - pa))
    z = np.where(flip, -z, z)
    x = mu + sd * z
    bad = ~np.isfinite(x) | ~(pb > pa)
    x = np.where(bad, lo + u * (hi - lo), x)
    x = np.maximum(x, lo)
    return np.minimum(x, np.nextafter(hi, -np.inf))


class Converter:
    """A recording's converter: units (normalize's average and spread), and per channel the code
    boxes, limits and quiet-noise values."""

    def __init__(self, d, where="converter file"):
        if d.get("format") != FORMAT:
            raise ValueError(f"{where}: not a converter file (format {d.get('format')!r})")
        self.recording = d.get("recording", "")
        self.bits = int(d["bits"])
        self.scale = int(d["code_scale"])
        if self.scale != 2 ** (self.bits - 1):
            raise ValueError(f"{where}: code_scale {self.scale} does not match bits {self.bits}")
        m = d.get("norm_mean")
        s = d.get("norm_std")
        if m is None or s is None or not float(s) > 0:
            raise ValueError(f"{where}: norm_mean and norm_std (> 0) are needed")
        self.mean = np.complex64(complex(float(m[0]), float(m[1])))
        self.std = np.float32(s)
        self.ch = {c: _Channel(d[c], f"{where} [{c}]") for c in ("i", "q")}

    def to_codes(self, x):
        """Normalized values -> code units (float64; real recordings come out whole)."""
        x = np.asarray(x)
        m, s = complex(self.mean), float(self.std)
        ci = (x.real.astype(np.float64) * s + m.real) * self.scale
        cq = (x.imag.astype(np.float64) * s + m.imag) * self.scale
        return ci, cq

    def from_codes(self, ki, kq):
        """Codes -> normalized values, with exactly the arithmetic of conditioning.normalize, so
        a code gives back the very same float as the real recording's sample."""
        raw = (np.asarray(ki, np.float32) / np.float32(self.scale)
               + 1j * (np.asarray(kq, np.float32) / np.float32(self.scale))).astype(np.complex64)
        return ((raw - self.mean) / self.std).astype(np.complex64)


# ---------------------------------------------------------------------------
# rounding our messages
# ---------------------------------------------------------------------------
GRID_TOL = 0.01          # a real sample is "on A's codes" when within 1/100 code of a whole code
GRID_SHARE = 0.9999      # share of checked untouched samples that must be on A's codes


def round_touched(after, before, conv, rng, stats=None, check_n=200_000):
    """Round the samples where `after` differs from `before` (our messages) the way recording A's
    receiver would have: fill in the background's lost fine value inside its box, add our part,
    look the result up in A's code table, clip at A's limits. Every other sample is returned bit
    for bit. Raises when the background is not on A's codes (wrong mode or wrong file)."""
    after = np.asarray(after)
    before = np.asarray(before)
    if after.shape != before.shape:
        raise ValueError("quantize: the stream before and after the messages differ in length")
    out = np.array(after, dtype=np.complex64, copy=True)
    touched = np.flatnonzero(after != before)
    if touched.size:        # samples already on A's codes (within float error) were rounded before:
        ti, tq = conv.to_codes(after[touched])            # they get that code's exact value
        done = (np.abs(ti - np.round(ti)) <= 1e-4) & (np.abs(tq - np.round(tq)) <= 1e-4)
        if done.any():
            out[touched[done]] = conv.from_codes(np.round(ti[done]), np.round(tq[done]))
        touched = touched[~done]
    # self-check: the real background must sit on recording A's codes
    rest = np.flatnonzero(after == before)
    if rest.size:
        pick = rest if rest.size <= check_n else rng.choice(rest, check_n, replace=False)
        ci, cq = conv.to_codes(after[pick])
        on = (np.abs(ci - np.round(ci)) <= GRID_TOL) & (np.abs(cq - np.round(cq)) <= GRID_TOL)
        if on.mean() < GRID_SHARE:
            raise ValueError(
                f"quantize: only {100 * on.mean():.2f}% of the real samples sit on recording "
                f"{conv.recording!r}'s 12-bit codes (need {100 * GRID_SHARE:.2f}%). Rounding needs a "
                "real background of recording A (background_mode one_real) and A's own converter "
                "file; Level 0 silent gaps and both_real are not on one receiver's codes.")
    st = {"touched": int(touched.size), "clipped_i": 0, "clipped_q": 0, "background_on_empty_code": 0}
    if touched.size:
        bi, bq = conv.to_codes(before[touched])
        ti, tq = conv.to_codes(after[touched])
        new = []
        for c, b, t in (("i", bi, ti), ("q", bq, tq)):
            kb = np.round(b)
            off = int(np.sum(np.abs(b - kb) > GRID_TOL))
            if off:
                raise ValueError(f"quantize: {off} samples under our messages are not on recording "
                                 f"{conv.recording!r}'s codes ({c}); messages must sit on A's background")
            ch = conv.ch[c]
            smooth, empty = ch.fill_in(kb.astype(np.int64), rng)
            k = ch.code_of(smooth + (t - b))
            lo, hi = ch.rails
            st[f"clipped_{c}"] = int(np.sum((k < lo) | (k > hi)))
            st["background_on_empty_code"] += int(empty.sum())
            new.append(np.clip(k, lo, hi))
        out[touched] = conv.from_codes(new[0], new[1])
    if stats is not None:
        stats.update(st)
    return out

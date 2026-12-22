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
                      win=64, strong_db=15.0, min_count=400, rail_min_count=100, clean=None):
    """The converter file (dict) of one raw recording (complex64, values code / 2^(bits-1)).

    The average and spread are always taken over the WHOLE recording (as normalize does); the code
    table, limits and quiet-noise values over [start_s, stop_s) only (for held-out checks).
    `clean` = clean_windows_of(raw): the noise values are then measured on those windows with the
    rounding taken out through the boxes (clean_noise); without it, on the quietest windows with
    Sheppard's 1/12 (the first version: up to 1.7 dB off on some recordings)."""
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
    if clean is not None:
        # the noise values from Member 1's clean windows, rounding taken out through the boxes
        # (docs/validation/A6_rounding.md, section 7); the quiet-window values are kept for reference
        st, rn, w = clean
        st = np.asarray(st, np.int64) - a
        sel = (st >= 0) & (st + w <= len(ci))
        cn = clean_noise(ci, cq, st[sel], np.asarray(rn)[sel], w, Converter(out, name).ch)
        out["noise_method"] = "clean_windows_through_boxes"
        out["noise_clean_windows"] = {"n_windows": cn["n_windows"], "n_kept": cn["n_kept"],
                                      "window_samples": int(w)}
        for c in ("i", "q"):
            out[c]["noise_quiet_windows"] = {k: out[c][k] for k in
                                             ("noise_mean", "noise_sd_codes", "noise_sd_analog")}
            out[c].update({k: cn[c][k] for k in ("noise_mean", "noise_sd_codes", "noise_sd_analog")})
            out[c]["rounding_var"] = cn[c]["rounding_var"]
    else:
        out["noise_method"] = "quiet_windows_sheppard"
    return out


def clean_windows_of(raw, fs=60e6):
    """Member 1's clean receiver-noise windows of a recording (the ones measure_floor uses): the
    recording is conditioned as the pipeline does (normalize, activity mask), its band signals
    found (find_band), and the quiet time at least 16 us from any band cut into 8 us windows.
    Returns (starts, run, w): window start samples, the clean stretch each is in, window length."""
    from ..conditioning import activity_mask, normalize
    from ..config import Config
    from .measure import FLOOR_WIN_US, NFFT, _clean_windows, find_band
    cfg = Config()
    iq = normalize(np.asarray(raw, dtype=np.complex64))
    mask = activity_mask(iq, fs, cfg.activity_win_ms, cfg.activity_k)
    bands = find_band(iq, mask, fs)
    w = max(NFFT, int(round(FLOOR_WIN_US * 1e-6 * fs)))
    starts, run = _clean_windows(len(iq), mask, fs, bands["band_on_mask"], bands["band_checked_mask"], w)
    return starts, run, w


def clean_noise(ci, cq, starts, run, w, channels):
    """The receiver noise before rounding, per channel, measured on clean windows (Member 1's:
    clean_windows_of) and taken out of the codes THROUGH THE BOXES (the uneven code table), not
    with Sheppard's 1/12:
      - windows far louder than the typical one are left out (M1's whole-window check: more than
        6 spreads above the median log power; another radio's packet nothing flagged);
      - per clean stretch (its own average: the DC offset drifts), the normal whose values,
        rounded with this channel's boxes, give the stretch's codes (_segment_prior);
      - pooled over the stretches, weighted by their length.
    `channels`: {"i": _Channel, "q": _Channel}. Returns {c: {noise_mean, noise_sd_codes,
    noise_sd_analog, rounding_var}} plus "n_windows", "n_kept"."""
    from .measure import FLOOR_DROP_SPREADS
    starts = np.asarray(starts, np.int64)
    run = np.asarray(run, np.int64)
    idx = (starts[:, None] + np.arange(w)[None, :])
    xi = ci[idx].astype(np.float64)
    xq = cq[idx].astype(np.float64)
    p = ((xi - xi.mean(axis=1, keepdims=True)) ** 2 + (xq - xq.mean(axis=1, keepdims=True)) ** 2).mean(axis=1)
    lp = np.log(p + 1e-300)
    med = float(np.median(lp))
    spread = max(1.4826 * float(np.median(med - lp[lp <= med])), 1e-3)
    keep = lp <= med + FLOOR_DROP_SPREADS * spread
    rid_w = np.unique(run[keep], return_inverse=True)[1]
    nrun = int(rid_w.max()) + 1
    rid = np.repeat(rid_w, w)
    out = {"n_windows": int(len(starts)), "n_kept": int(keep.sum())}
    for c, x in (("i", xi[keep].ravel()), ("q", xq[keep].ravel())):
        mu, sd = _segment_prior(channels[c], x, rid, nrun, 0.0)
        n_r = np.bincount(rid, minlength=nrun).astype(np.float64)
        m_r = np.bincount(rid, x, nrun) / n_r
        v_r = np.bincount(rid, x * x, nrun) / n_r - m_r ** 2
        var_codes = float(np.sum(n_r * v_r) / n_r.sum())
        var_an = float(np.sum(n_r * sd ** 2) / n_r.sum())
        out[c] = {"noise_mean": float(np.sum(n_r * mu) / n_r.sum()),
                  "noise_sd_codes": float(np.sqrt(var_codes)),
                  "noise_sd_analog": float(np.sqrt(var_an)),
                  "rounding_var": var_codes - var_an}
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


LOCAL_WIN = 1024         # round_whole: the signal's own spread is taken over this many samples (17 us)


def round_whole(after, before, conv, rng, stats=None, fill="local"):
    """Round EVERY sample on recording A's codes, for a stream in which every sample changed (B5:
    extra noise over the whole signal; docs/validation/B5_extra_noise.md). `before` = the background
    before messages and noise, all of it on A's codes. Per sample and per I / Q:
      1. the background's lost fine value is filled in inside its code's box, from a cut normal with
         the average and spread of the background AROUND it (windows of LOCAL_WIN samples:
         _segment_prior), so it is right in quiet time and inside bursts;
      2. everything added since (`after` - `before`) is added, and the sum is looked up in A's code
         table and clipped at A's limits. A background sample at A's limits stays there (its real
         value is lost).
    Raises when the background is not on A's codes. fill="quiet" (the quiet noise's spread
    everywhere) exists only as the broken version of the validation (B5-i)."""
    if fill not in ("local", "quiet"):
        raise ValueError(f"unknown fill {fill!r}")
    after, before = np.asarray(after), np.asarray(before)
    if after.shape != before.shape:
        raise ValueError("quantize: the stream before and after the messages differ in length")
    n = len(after)
    out = np.empty(n, dtype=np.complex64)
    st = {"touched": n, "clipped_i": 0, "clipped_q": 0, "background_on_empty_code": 0,
          "background_at_limits": 0}
    step = SNAP_CHUNK // LOCAL_WIN * LOCAL_WIN
    for s in range(0, n, step):
        sl = slice(s, min(n, s + step))
        rid = np.arange(sl.stop - sl.start) // LOCAL_WIN
        new = []
        for c, b, t in zip("iq", conv.to_codes(before[sl]), conv.to_codes(after[sl])):
            kb = np.round(b)
            off = int(np.sum(np.abs(b - kb) > GRID_TOL))
            if off:
                raise ValueError(f"quantize: {off} background samples are not on recording "
                                 f"{conv.recording!r}'s codes ({c}); rounding needs a real background "
                                 "of recording A (background_mode one_real) and A's own converter file")
            ch = conv.ch[c]
            lo, hi, empty = ch.box(kb.astype(np.int64))
            if fill == "local":
                mu, sd = _segment_prior(ch, kb, rid, int(rid[-1]) + 1, ch.noise_sd)
                smooth = _cut_normal(lo, hi, mu[rid], sd[rid], rng)
            else:
                smooth = _cut_normal(lo, hi, ch.noise_mean, ch.noise_sd, rng)
            k = ch.code_of(smooth + (t - b))
            r_lo, r_hi = ch.rails
            at = (kb <= r_lo) | (kb >= r_hi)
            k = np.where(at, kb, k)
            st[f"clipped_{c}"] += int(np.sum((k < r_lo) | (k > r_hi)))
            st["background_at_limits"] += int(at.sum())
            st["background_on_empty_code"] += int(empty.sum())
            new.append(np.clip(k, r_lo, r_hi))
        out[sl] = conv.from_codes(new[0], new[1])
    if stats is not None:
        stats.update(st)
    return out


# ---------------------------------------------------------------------------
# one_real: recording B's samples onto A's codes (docs/validation/A6_rounding.md, section 6)
# ---------------------------------------------------------------------------
SNAP_CHUNK = 4_000_000   # region samples handled at once (memory)
MIN_RUN = 64             # runs shorter than this get at least the quiet noise's spread as prior
FINE_SD = 4.0            # runs narrower than this (codes) get their prior solved through the boxes


def analog_factor(conv_a, conv_b):
    """The factor that brings B's noise to A's level BEFORE rounding (normalized units): the
    square root of A's over B's quiet-noise power, from the converter files' `noise_sd_analog`
    (rounding's 1/12 code^2 taken out), I and Q added, each in its file's normalized units."""
    def power(conv):
        u = float(conv.scale) * float(conv.std)
        return sum((conv.ch[c].noise_sd / u) ** 2 for c in ("i", "q"))
    return float(np.sqrt(power(conv_a) / power(conv_b)))


def _rounded_moments(ch, mu, sd):
    """Average and variance (code^2) of a normal(mu, sd) value after channel ch's code boxes
    (exact sums over the boxes; codes of width 0 get nothing)."""
    from scipy.special import ndtr
    ks = np.arange(int(np.floor(mu - 9 * sd)) - 2, int(np.ceil(mu + 9 * sd)) + 3)
    lo, hi, empty = ch.box(ks)
    p = ndtr((hi - mu) / sd) - ndtr((lo - mu) / sd)
    p[empty] = 0.0
    p = p / p.sum()
    m = float(np.sum(p * ks))
    return m, float(np.sum(p * (ks - m) ** 2))


def predicted_noise_ratio(conv_a, conv_b, factor, align_dc=True):
    """Validation (R3a): the predicted ratio of B's noise power (DC left out) after the re-snap
    to before it ("before" = B's codes times `factor`). Model: per channel B's noise before
    rounding is normal(noise_mean, noise_sd_analog) in B's codes; before = its variance after B's
    boxes times factor^2; after = its variance after mapping to A's codes (centred where the
    re-snap puts it) and A's boxes; I and Q powers added, both in normalized units."""
    return predicted_noise_terms(conv_a, conv_b, factor, align_dc)["ratio"]


def predicted_noise_terms(conv_a, conv_b, factor, align_dc=True):
    """Validation (R3a): the model's terms for B's quiet noise before and after the re-snap, in
    normalized units: ratio (noise power after / before, DC left out); dc_before (the power of
    B's average offset in `y x factor`) and dc_after (the power of the average offset after: A's
    noise centre, plus the shift A's uneven boxes give the average), each summed over I and Q."""
    ua, ub = float(conv_a.scale) * float(conv_a.std), float(conv_b.scale) * float(conv_b.std)
    a = float(factor) * ua / ub                                  # B codes -> A codes
    ma, mb = complex(conv_a.mean), complex(conv_b.mean)
    before = after = dc_before = dc_after = 0.0
    for c, m_a, m_b in (("i", ma.real, mb.real), ("q", ma.imag, mb.imag)):
        chb = conv_b.ch[c]
        mu, sd = chb.noise_mean, chb.noise_sd
        mean_b, var_b = _rounded_moments(chb, mu, sd)
        before += float(factor) ** 2 * var_b / ub ** 2
        dc_before += (float(factor) * (mean_b - m_b * conv_b.scale) / ub) ** 2
        dc_b = mu if align_dc else m_b * conv_b.scale
        dc_a = conv_a.ch[c].noise_mean if align_dc else m_a * conv_a.scale
        mu_a = (mu - dc_b) * a + dc_a
        mean_a, var_a = _rounded_moments(conv_a.ch[c], mu_a, a * sd)
        after += var_a / ua ** 2
        dc_after += ((mean_a - m_a * conv_a.scale) / ua) ** 2
    return {"ratio": after / before, "dc_before": dc_before, "dc_after": dc_after}


def _runs(region):
    """Indices of the True samples of `region`, the run (contiguous stretch) each belongs to,
    and the number of runs."""
    idx = np.flatnonzero(region)
    if idx.size == 0:
        return idx, np.zeros(0, np.int64), 0
    new = np.ones(idx.size, bool)
    new[1:] = np.diff(idx) > 1
    rid = np.cumsum(new) - 1
    return idx, rid, int(rid[-1]) + 1


def _chunks(n):
    for s in range(0, n, SNAP_CHUNK):
        yield slice(s, min(n, s + SNAP_CHUNK))


def _read_codes(conv, iq, idx, what):
    """Whole codes (I, Q) of the samples iq[idx] read with `conv`; raises when they are not on
    its codes (another recording's file)."""
    ki = np.empty(idx.size, np.float64)
    kq = np.empty(idx.size, np.float64)
    off = 0
    for sl in _chunks(idx.size):
        ci, cq = conv.to_codes(iq[idx[sl]])
        ki[sl], kq[sl] = np.round(ci), np.round(cq)
        off += int(np.sum((np.abs(ci - ki[sl]) > GRID_TOL) | (np.abs(cq - kq[sl]) > GRID_TOL)))
    if idx.size and 1 - off / idx.size < GRID_SHARE:
        raise ValueError(
            f"snap_other_recording: only {100 * (1 - off / idx.size):.2f}% of {what}'s samples sit on "
            f"the codes of converter file {conv.recording!r} (need {100 * GRID_SHARE:.2f}%): "
            "wrong converter file for this recording")
    return ki, kq


def _segment_prior(ch, k, rid, nrun, floor_sd):
    """Per run: the average and spread of the values before rounding, from the codes' boxes: the
    smooth value = box centre + an even error inside the box (variance width^2 / 12), so
    mean = mean of the centres and variance = variance of the centres - mean(width^2) / 12 (for
    even boxes this is Sheppard's 1/12 code^2; uneven boxes round more coarsely). A run shorter
    than MIN_RUN samples is too short to tell: its spread is at least `floor_sd` (the recording's
    own quiet noise: a signal plus noise cannot spread less)."""
    s0 = np.zeros(nrun)
    s1 = np.zeros(nrun)
    s2 = np.zeros(nrun)
    sw = np.zeros(nrun)
    for sl in _chunks(k.size):
        lo, hi, _ = ch.box(k[sl].astype(np.int64))
        c, w, r = (lo + hi) / 2, hi - lo, rid[sl]
        s0 += np.bincount(r, minlength=nrun)
        s1 += np.bincount(r, c, nrun)
        s2 += np.bincount(r, c * c, nrun)
        sw += np.bincount(r, w * w, nrun)
    cnt = np.maximum(s0, 1)
    mu = s1 / cnt
    var = np.maximum(s2 / cnt - mu ** 2, 0.0)
    sd = np.sqrt(np.maximum(var - sw / cnt / 12, 0.25 * var))
    # narrow runs (a few codes wide, e.g. quiet noise): the "even error inside the box" picture
    # is rough there, so the normal's mean and spread are solved exactly from the codes' own
    # mean and variance through the boxes (_rounded_moments)
    fine = np.flatnonzero((s0 >= MIN_RUN) & (sd < FINE_SD))
    if fine.size:
        k1 = np.zeros(nrun)
        k2 = np.zeros(nrun)
        for sl in _chunks(k.size):
            k1 += np.bincount(rid[sl], k[sl], nrun)
            k2 += np.bincount(rid[sl], k[sl] * k[sl], nrun)
        m_obs = k1[fine] / cnt[fine]
        v_obs = np.maximum(k2[fine] / cnt[fine] - m_obs ** 2, 1e-6)
        m_fit, s_fit = mu[fine].copy(), np.maximum(sd[fine], 0.05)
        for _ in range(12):
            m_mod, v_mod = _rounded_moments_many(ch, m_fit, s_fit)
            m_fit = m_fit + (m_obs - m_mod)
            s_fit = np.clip(s_fit * np.sqrt(v_obs / np.maximum(v_mod, 1e-9)), 0.05, 1.5 * FINE_SD)
        mu[fine], sd[fine] = m_fit, s_fit
    sd = np.where(s0 < MIN_RUN, np.maximum(sd, floor_sd), sd)
    return mu, np.maximum(sd, 1e-3)


def _rounded_moments_many(ch, mu, sd):
    """_rounded_moments for many (mu, sd) pairs at once (sd < FINE_SD)."""
    from scipy.special import ndtr
    half = int(np.ceil(9 * FINE_SD)) + 3
    ks = np.round(mu)[:, None].astype(np.int64) + np.arange(-half, half + 1)[None, :]
    lo, hi, empty = ch.box(ks)
    p = ndtr((hi - mu[:, None]) / sd[:, None]) - ndtr((lo - mu[:, None]) / sd[:, None])
    p[empty] = 0.0
    p = p / p.sum(axis=1, keepdims=True)
    m = np.sum(p * ks, axis=1)
    return m, np.sum(p * (ks - m[:, None]) ** 2, axis=1)


def _fill(ch, k, mu, sd, fill, rng):
    """The smooth value inside the box of each code k. fill: "segment" (cut normal with the
    run's own mu, sd: the method), "quiet" (A6's quiet-noise prior) or "none" (the code itself);
    the last two exist only for the broken versions of the validation (R8)."""
    if fill == "none":
        return k.astype(np.float64)
    if fill == "quiet":
        return ch.fill_in(k.astype(np.int64), rng)[0]
    lo, hi, _ = ch.box(k.astype(np.int64))
    return _cut_normal(lo, hi, mu, sd, rng)


def snap_other_recording(background, x, y, mask_x, mask_y, conv_a, conv_b, rng, floor_x=None,
                         floor_y=None, factor=None, fill="segment", align_dc=True):
    """Put recording B's samples of a one_real background onto recording A's 12-bit codes, as if
    A's receiver had recorded them (option 4; docs/validation/A6_rounding.md, section 6).

    B region = where B's mask is on (only B, and both). There, for each sample:
      1. B's codes are read with B's own converter file `conv_b` (raises when the samples are not
         on its codes: wrong file);
      2. B's lost fine value is filled in inside its code's box: a cut normal with the SEGMENT's
         own average and spread (per contiguous run of the B region, per I and Q);
      3. it is scaled by the analog factor (`analog_factor`: A's over B's noise before rounding),
         not PR 40's sqrt(floor_x / floor_y), with B's receiver offset (DC: its quiet noise's
         average) taken out and A's put in (section 8);
      4. where both transmit, A's value is added, with A's own fill-in (segment prior of A's
         codes per run of the both region);
      5. the sum is looked up in A's code table, clipped at A's limits and converted back.
    Every sample outside the B region is returned bit for bit (it is A's real sample).

    background: build_background's one_real output (length n); x, y: recordings A and B
    (normalized, as conditioned); mask_x, mask_y: their activity masks; conv_a, conv_b: their
    Converter objects; rng: numpy Generator (own stream); floor_x, floor_y: optional, only to
    report PR 40's factor. `factor`, `fill` and `align_dc` change the method and exist only for
    the broken versions of the validation. Returns (stream complex64, stats dict)."""
    if fill not in ("segment", "quiet", "none"):
        raise ValueError(f"unknown fill {fill!r}")
    background = np.asarray(background)
    n = len(background)
    x, y = np.asarray(x), np.asarray(y)
    if len(x) < n or len(y) < n or len(mask_x) < n or len(mask_y) < n:
        raise ValueError("snap_other_recording: recordings and masks must be at least as long as the "
                         "background")
    mx = np.asarray(mask_x, bool)[:n]
    my = np.asarray(mask_y, bool)[:n]
    if conv_a.bits != conv_b.bits:
        raise ValueError("snap_other_recording: A's and B's converter files have different bits")
    f_analog = analog_factor(conv_a, conv_b)
    f = f_analog if factor is None else float(factor)
    out = np.array(background, dtype=np.complex64, copy=True)
    st = {"n_region": int(my.sum()), "n_only_b": int((my & ~mx).sum()), "n_both": int((my & mx).sum()),
          "factor_analog": f_analog, "factor_used": f,
          "factor_pr40": (float(np.sqrt(float(floor_x) / float(floor_y)))
                          if floor_x is not None and floor_y is not None else None),
          "factor_codes": f * float(conv_a.std) * conv_a.scale / (float(conv_b.std) * conv_b.scale),
          "clipped_i": 0, "clipped_q": 0, "clipped": 0, "b_at_own_limits": 0,
          "on_grid_share": 1.0, "on_empty_code": 0, "n_runs_b": 0, "n_runs_both": 0}
    idx, rid, nrun = _runs(my)
    st["n_runs_b"] = nrun
    if idx.size == 0:
        return out, st

    # 1. codes (and the per-run priors) of B, and of A where both transmit
    kb = _read_codes(conv_b, y, idx, f"recording B ({conv_b.recording})")
    both = mx[idx]
    jdx, rid_a, nrun_a = _runs(mx & my)                 # same order as idx[both]
    st["n_runs_both"] = nrun_a
    ka = _read_codes(conv_a, x, jdx, f"recording A ({conv_a.recording})") if jdx.size else None
    prior_b = [_segment_prior(conv_b.ch[c], k, rid, nrun, conv_b.ch[c].noise_sd)
               for c, k in zip("iq", kb)]
    prior_a = ([_segment_prior(conv_a.ch[c], k, rid_a, nrun_a, conv_a.ch[c].noise_sd)
                for c, k in zip("iq", ka)]
               if ka is not None else None)
    for c, k in zip("iq", kb):
        lo, hi = conv_b.ch[c].rails
        st["b_at_own_limits"] += int(np.sum((k <= lo) | (k >= hi)))

    # 2.-5. fill in, scale, add A, A's table, A's limits
    pos_both = np.cumsum(both) - 1                      # index into jdx for samples in both
    ua, ub = float(conv_a.scale) * float(conv_a.std), float(conv_b.scale) * float(conv_b.std)
    ma, mb = complex(conv_a.mean), complex(conv_b.mean)
    a_codes = f * ua / ub                               # B's codes -> A's codes
    clip_any = 0
    for sl in _chunks(idx.size):
        r = rid[sl]
        bsl = both[sl]
        new = []
        for c, k, (mu, sd), m_a, m_b in (("i", kb[0][sl], prior_b[0], ma.real, mb.real),
                                         ("q", kb[1][sl], prior_b[1], ma.imag, mb.imag)):
            # the receiver's own constant offset (DC): B's is taken out and A's put in (its quiet
            # noise's average); without align_dc, B keeps its offset relative to its overall average
            dc_b = conv_b.ch[c].noise_mean if align_dc else m_b * conv_b.scale
            dc_a = conv_a.ch[c].noise_mean if align_dc else m_a * conv_a.scale
            vb = _fill(conv_b.ch[c], k, mu[r], sd[r], fill, rng)
            v = (vb - dc_b) * a_codes + dc_a                                   # only B: on A's offset
            if bsl.any():
                p = pos_both[sl][bsl]
                ra = rid_a[p]
                mu_a, sd_a = prior_a[0 if c == "i" else 1]
                va = _fill(conv_a.ch[c], ka[0 if c == "i" else 1][p], mu_a[ra], sd_a[ra], fill, rng)
                v[bsl] = v[bsl] - dc_a + va                                    # A's own value instead
            ch = conv_a.ch[c]
            kk = ch.code_of(v)
            lo, hi = ch.rails
            clipped = (kk < lo) | (kk > hi)
            st[f"clipped_{c}"] += int(clipped.sum())
            new.append((np.clip(kk, lo, hi), clipped))
        clip_any += int(np.sum(new[0][1] | new[1][1]))
        ki, kq = new[0][0], new[1][0]
        st["on_empty_code"] += int(sum(np.isin(k, list(conv_a.ch[c].empty)).sum()
                                       for c, k in (("i", ki), ("q", kq)) if conv_a.ch[c].empty))
        out[idx[sl]] = conv_a.from_codes(ki, kq)
    st["clipped"] = clip_any

    # self-check: the B region now sits on A's codes
    off = 0
    for sl in _chunks(idx.size):
        ci, cq = conv_a.to_codes(out[idx[sl]])
        off += int(np.sum((np.abs(ci - np.round(ci)) > GRID_TOL) | (np.abs(cq - np.round(cq)) > GRID_TOL)))
    st["on_grid_share"] = 1 - off / idx.size
    return out, st

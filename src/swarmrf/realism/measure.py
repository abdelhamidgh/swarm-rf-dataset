"""Measuring the recordings  (owner: Member 1, Mohammad Maali).

Output: one measurement JSON per recording (format: realism.params). Read by the
loudness step (floor_power) and the receiver-flaws step.

Validation (docs/validation/README.md):
  V1  inject a synthetic band / known flaws into real noise and recover them
      (floor error <= 0.2 dB); the two I/Q methods (burst mirror vs noise) must agree.
  V2/V3  floors and flaws of two runs of the same drone compared (real-vs-real margin).

find_band starts from its OWN copy of the band finder of noise_model.remove_band_signals
(the Level 1 noise fit), so the noise model stays exactly as merged. The copy is extended
for what it is for: the band cut removes anything suspicious before fitting noise, find_band
says WHERE each band is, WHEN it is on (to 1-8 us) and how sure that is. tests/test_measure.py
checks that the two agree on a plain case, so the copies cannot drift apart unnoticed.
"""
import numpy as np

from ..noise_model import quiet_segments
from ._todo import not_built

# finding bands in blocks (the same values as noise_model.remove_band_signals)
WIN_MS = 0.06        # one block = whole 0.06 ms windows ...
MIN_FRAMES = 8       # ... enough of them for >= 8 spectra of NFFT samples
NFFT = 256           # fine spectrum: 256 bins (0.23 MHz at 60 MS/s), used for the edges
NBINS = 64           # coarse spectrum: 64 bins (0.94 MHz), used to find bands
ABOVE_DB = 3.0       # a bin is "hot" when this far above the floor
MIN_BINS = 2         # a band is at least this many neighbouring coarse bins
FLOOR_SHARE = 0.05   # first floor: the 5% blocks with the least extra power
EDGE_MHZ = 27.0      # bins beyond +-27 MHz (the receiver filter's edge) are not judged
OFTEN = 0.3          # a band's bins are hot in >= 30% as many marked blocks as its hottest bin
MIN_CONCENTRATION = 5.0   # ... and >= 5x as often as a typical other bin (other radios'
                     # hopping packets spread out: their busiest bins only 2-4x)
MIN_FILL = 0.5       # ... and when on, at least half of its bins lit (a packet of another radio
                     # lights only 1 MHz of a wider area)
TOGETHER_MIN = 0.2   # bins that move together: neighbours' block-to-block correlation at least
TOGETHER_MADS = 8.0  # 0.2 and 8 typical spreads above the recording's typical neighbour pair
                     # (plain noise ~0.07; a 2-3 dB band switching in short bursts 0.5-0.7;
                     # other radios' packets lift ALL pairs, so the typical pair rises with them)
# accepting a band (from its fine timing)
MIN_ON = 0.01        # on at least 1% of the checked time ...
MAX_ON = 0.95        # ... and off at least 5% of it (a band on nearly all the time cannot be told
                     # from the noise inside one recording; a model whose "off" is a rare dip
                     # below the noise would call the noise "on")
MIN_RUNS = 10        # switching on at least 10 separate times (on runs less than a block apart
                     # count as one; counted per quiet stretch); a few packets of another radio
                     # landing close together by chance give 2-8
MIN_LEVEL_DB = 1.0   # "on" at least 1 dB above "off" (per window)
MIN_WIDTH_MHZ = 0.5  # and at least 0.5 MHz wide after the sharp edges (the narrowest real signal
                     # here, Bluetooth advertising, is 0.7 MHz; a leftover of other radios'
                     # packets can shrink to a single 0.23 MHz bin)
MIN_BLOCK_ON = 0.005  # a band found only as BRIGHT must also be on in >= 0.5% of the blocks
                     # (fake bands in DIS_0010_00: 0.1-0.2%; a real 3 dB band in 0.05 ms bursts
                     # on 10% of the time: about 1%)
# fine timing
FINE_US = 8.0        # first timing: windows of 8 us ...
MIN_DOF = 16         # ... or longer, so a window holds >= 16 independent values of the band
TARGET_SPREADS = 3.0  # final timing: each band's window shortened (down to SHORT_US) as long as
SHORT_US = 1.0       # its on and off levels stay this many spreads apart, and a window holds
SHORT_DOF = 8        # >= SHORT_DOF values (a strong band in 0.05 ms bursts needs short windows;
                     # a weak band keeps 8 us)
HMM_ITER = 50        # at most this many learning rounds of the model
STATE_GAP_DB = 1.5   # a third level counts only when >= 1.5 dB from the others, ...
MIN_STATE_SHARE = 0.002   # ... holding >= 0.2% of the windows ...
MIN_DWELL = 3        # ... and lasting >= 3 windows on average
SPLIT_OVERLAP = 0.5  # two on-levels whose lit frequencies overlap less than this ...
SPLIT_GAP_MHZ = 0.5  # ... and lie at least this far apart are two bands (signals side by side;
                     # two levels lit in touching parts of one band are one band)
MIN_SPREADS_RELIABLE = 2.0   # timing_reliable also needs on and off >= 2 spreads apart
PACKET_MAX_MHZ = 2.5  # kind "short packets" (likely another radio, e.g. Bluetooth advertising):
PACKET_MAX_MS = 0.5   # at most 2.5 MHz wide, on for at most 0.5 ms at a time (median) ...
PACKET_MAX_ON = 0.1   # ... and on at most 10% of the time
SPLIT_LEVEL_TOL_DB = 3.0   # a band split off another keeps as "on" only levels within 3 dB of
                     # (or above) the level that defined it (not a neighbour's sloping edge)
NEIGHBOURS_SURE = 0.95   # ... in windows whose neighbours say this surely on (or off)
CORE_MHZ = 0.25      # the strength is measured this far inside each edge (the edge bins are
                     # only partly filled)
EDGE_DIP_BINS = 2    # an edge is where the rise stays below half for more than 2 fine bins
MAX_EDGE_WINDOWS = 40000   # the edges and strength use at most this many windows (evenly spread)
MAX_TIMING_ERROR = 0.05    # timing_reliable when the model expects < 5% of windows wrong
CHUNK = 2048         # blocks per FFT batch (memory)
PIECE_WINDOWS = 4096   # the model runs the quiet stretches side by side, in pieces of <= this


def _two_groups(v, min_gap=1.5, min_share=0.02, spreads=4.0):
    """Copy of noise_model._two_group_split: the value that best splits v into a low and a
    high group (Otsu), or None when the groups are not clearly apart (means less than
    `min_gap` dB or `spreads` typical spreads apart, or a group under `min_share`)."""
    v = np.sort(np.asarray(v, dtype=np.float64))
    n = len(v)
    if n < 20:
        return None
    c = np.cumsum(v)
    k = np.arange(1, n)
    m_lo, m_hi = c[:-1] / k, (c[-1] - c[:-1]) / (n - k)
    score = k * (n - k) * (m_hi - m_lo) ** 2
    ok = (k >= max(2, min_share * n)) & (n - k >= max(2, min_share * n))
    if not ok.any():
        return None
    j = int(np.argmax(np.where(ok, score, -1)))
    split = (v[j] + v[j + 1]) / 2
    low, high = v[:j + 1], v[j + 1:]
    gap = float(high.mean() - low.mean())
    sd = float(np.sqrt((np.var(low) + np.var(high)) / 2))
    if gap < min_gap or gap < spreads * sd:
        return None
    return float(split)


def _runs(flags):
    """(start, end) of the True runs of a 1-D bool array."""
    e = np.diff(np.concatenate(([0], np.asarray(flags, np.int8), [0])))
    return list(zip(np.flatnonzero(e == 1), np.flatnonzero(e == -1)))


def _settings(fs):
    win = max(1, int(round(WIN_MS * 1e-3 * fs)))
    wpb = max(1, int(np.ceil(MIN_FRAMES * NFFT / win)))      # windows per block
    blk = wpb * win
    fpb = blk // NFFT                                        # spectra per block
    per = NFFT // NBINS
    f_fine = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)) / 1e6
    f = f_fine.reshape(NBINS, per).mean(axis=1)
    use = (np.abs(f) > max(0.6, 1.5 * abs(f[1] - f[0]))) & (np.abs(f) <= EDGE_MHZ)
    use_fine = np.repeat(use, per)
    return blk, fpb, per, f, f_fine, use, use_fine


def _block_spectra(iq, starts, blk, fpb):
    """Fine spectra (fftshift order) of the blocks of `blk` samples starting at `starts`
    (each the mean of `fpb` Hann-windowed spectra of NFFT samples), CHUNK at a time."""
    hann = np.hanning(NFFT)
    for i in range(0, len(starts), CHUNK):
        st = starts[i:i + CHUNK]
        idx = st[:, None] + np.arange(fpb * NFFT)[None, :]
        x = iq[idx].reshape(len(st), fpb, NFFT)
        p = np.abs(np.fft.fft(x * hann, axis=2)) ** 2
        yield i, np.fft.fftshift(p.mean(axis=1), axes=1) + 1e-30


def _no_band(n, checked):
    return {"band_low_mhz": None, "band_high_mhz": None, "band_on_frac": 0.0,
            "band_on_mask": np.zeros(n, bool), "band_checked_mask": checked, "bands": []}


def _bridge_gap(flags, use, f):
    """A band on both sides of the 0 Hz bins (never judged) stays one band."""
    gap = np.flatnonzero(~use & (np.abs(f) <= EDGE_MHZ))
    if len(gap) and gap[0] > 0 and gap[-1] + 1 < len(flags) and flags[gap[0] - 1] and flags[gap[-1] + 1]:
        flags = flags.copy()
        flags[gap] = True
    return flags


def _together(rel, use, f):
    """Bins whose power moves together from block to block. When a band switches, all its
    bins rise and fall at once; plain noise in neighbouring bins moves independently. This
    finds bands too weak, or on in bursts too short, to lift a whole block above the floor.
    Returns a bool per coarse bin."""
    d = 10 * np.log10(rel)
    d -= d.mean(axis=0)
    sd = d.std(axis=0) + 1e-12
    ok = use[:-1] & use[1:]
    out = np.zeros(len(use), bool)
    if ok.sum() < 5:
        return out
    c = (d[:, :-1] * d[:, 1:]).mean(axis=0) / (sd[:-1] * sd[1:])
    med = float(np.median(c[ok]))
    mad = 1.4826 * float(np.median(np.abs(c[ok] - med)))
    hot = ok & (c > med + max(TOGETHER_MIN, TOGETHER_MADS * mad))
    out[:-1] |= hot
    out[1:] |= hot
    return out


def find_band(iq, mask, fs):
    """Find switching band signals (e.g. a video link) in the quiet gaps: where each band is,
    when it is on (to 8 us), how strong it is, and how sure that is.

    Only quiet time is judged (mask off, 0.3 ms trimmed next to every burst, stretches
    >= 2 ms: noise_model.quiet_segments, as for the noise fit).

    1. Finding bands, in blocks of 0.06 ms. Each block gets a coarse spectrum (0.94 MHz bins),
       divided by the typical spectrum shape and by its own level, so a change of the whole
       band (wobble, gain) is never a band and a sloped noise spectrum does not hide one. A
       band is a run of bins that is either BRIGHT (more than 3 dB above the floor together,
       in many blocks, and >= 5x as often as a typical bin; the floor found in two passes, as
       the noise fit's band cut; when on, at least half its bins lit) or MOVES TOGETHER (neighbouring bins' power correlated from
       block to block far above the recording's typical pair; finds weak bands in short bursts
       that never lift a whole block). Other radios' hopping packets fail both.
    2. Timing each band, in windows of 8 us (in the final timing shorter, down to 1 us, for a
       band strong enough to stay clearly apart from the noise in them): the band's frequencies
       are filtered out and their power taken relative to the stretch's (median) power outside
       all bands. A hidden Markov model of the window powers gives the chance that the band is
       on in each window: 2 levels (off, on) or 3 (off and two on-levels: a link at two powers,
       or a band and a rarer signal next to it), each level a gamma distribution (the exact
       shape of a noise-like signal's power over a window), chosen by the Bayesian information
       criterion; on = any level >= 1 dB above off. The levels and the switching are learned
       from the recording; the model knows a band stays on or off for a while, so it times
       short, weak packets a threshold would miss.
    3. Keeping a band only when it is on >= 1% and <= 95% of the time, switches on >= 10 times, its on
       level is >= 1 dB above its off level and (after the sharp edges) it is >= 0.5 MHz wide
       (a band found only as bright must also be on in >= 0.5% of the blocks).
    4. Sharp edges (0.23 MHz) from the timing (every window weighted by its chance of each
       level): where the on/off power rise drops to half. Two on-levels at different
       frequencies, with a gap between them, are two signals: the band is split, and each part keeps as "on" only levels
       near its own. Each band is then timed again within its sharp edges, and its strength
       measured there, just inside the edges, in windows whose neighbours say they are surely
       on or off (the median of each group: the few off windows of a band on most of the time
       can hold another weak signal).

    Returns
      band_low_mhz, band_high_mhz, band_on_frac  the biggest band (width x on-time), offsets
                          from the centre frequency; None, None, 0.0 when there is no band
      band_on_mask        bool per sample: True where any band is on
      band_checked_mask   bool per sample: True where bands were judged (False in bursts,
                          the trimmed edges and leftovers shorter than a block)
      bands               every band: low_mhz, high_mhz, on_frac (of the checked time),
                          band_db (power in the band when on vs off), checked_ms, on_ms,
                          off_ms, n_switches (separate on runs), on_run_ms (median on run),
                          separation_db and separation_spreads (on vs off level per window),
                          timing_window_us, timing_error_est (expected share of wrong moments:
                          the model's doubt plus the part of the windows a switch falls in),
                          timing_reliable (timing_error_est < 5% and on / off >= 2 spreads
                          apart), found_by
                          ("bright", "together" or "both"), on_frac_blocks (the old
                          block-by-block on-time, for comparison), n_levels (2 or 3), kind
                          ("band", or "short packets": <= 2.5 MHz wide, on <= 0.5 ms at a time
                          and <= 10% of the time, likely another radio such as Bluetooth
                          advertising; the biggest "band" fills the three main keys)
    A band on (nearly) all the time cannot be found inside one recording (no clean time for
    the floor, nothing switches); that check compares recordings (noise_model.spectrum_blocks)
    and is done where all recordings are measured.
    """
    iq = np.asarray(iq)
    n = len(iq)
    checked = np.zeros(n, bool)
    blk, fpb, per, f, f_fine, use, use_fine = _settings(fs)
    if use.sum() < MIN_BINS + 2 or fpb < 1:
        return _no_band(n, checked)
    stretches = quiet_segments(np.asarray(mask, bool)[:n], fs)
    starts = [s + blk * np.arange((e - s) // blk) for s, e in stretches]
    starts = np.concatenate(starts).astype(np.int64) if starts else np.zeros(0, np.int64)
    nblk = len(starts)
    for s in starts:
        checked[s:s + blk] = True
    if nblk < 20:
        return _no_band(n, checked)

    # 1. finding bands. Coarse spectra, divided by the typical shape (on a sloped spectrum a
    # band in a LOW part would otherwise lift the block's median and make the block look
    # quieter; the noise fit's band cut has that weakness) and by the block's own level.
    rel = np.empty((nblk, NBINS), np.float64)
    for i, p in _block_spectra(iq, starts, blk, fpb):
        rel[i:i + len(p)] = p.reshape(len(p), NBINS, per).mean(axis=2)
    rel /= np.median(rel, axis=0)
    rel /= np.median(rel[:, use], axis=1)[:, None]
    extra = rel[:, use].mean(axis=1)

    def marked(fl):
        hot = (10 * np.log10(rel / fl) > ABOVE_DB) & use
        run = hot.copy()
        for j in range(1, MIN_BINS):
            run[:, :-j] &= hot[:, j:]
        return hot, run

    low = extra <= np.quantile(extra, FLOOR_SHARE)                 # floor: two passes
    floor = rel[low].mean(axis=0)
    n_first = int(low.sum())
    first = marked(floor)[1].any(axis=1)
    if (~first).sum() >= n_first:
        free = np.flatnonzero(~first)
        take = max(n_first, int(0.2 * len(free)))
        floor = rel[free[np.argsort(extra[free])[:take]]].mean(axis=0)
    hot, run = marked(floor)
    any_mark = run.any(axis=1)

    bright = np.zeros(NBINS, bool)                                 # bright: hot together, often
    if any_mark.mean() >= MIN_ON:
        counts = hot[any_mark].sum(axis=0)
        often = _bridge_gap(counts >= OFTEN * counts.max(), use, f)
        runs = [(a, b) for a, b in _runs(often) if (use[a:b]).sum() >= MIN_BINS]
        others = use.copy()
        for a, b in runs:
            others[a:b] = False
        typical = max(float(np.median(counts[others])), 1.0) if others.any() else 1.0
        for a, b in runs:
            sel = np.zeros(NBINS, bool)
            sel[a:b] = True
            if counts[sel & use].mean() >= MIN_CONCENTRATION * typical:
                bright[a:b] = True
    together = _bridge_gap(_together(rel, use, f), use, f)         # moves together
    candidates = [(a, b) for a, b in _runs(bright | together) if (use[a:b]).sum() >= MIN_BINS]
    if not candidates:
        return _no_band(n, checked)

    # the block view of each candidate: a first guess for the timing, and for comparison
    def decide(bins, fl):
        db = 10 * np.log10(rel[:, bins] / fl[bins])
        excess = db.mean(axis=1)
        lit = (db > ABOVE_DB / 2).mean(axis=1)
        cut = _two_groups(excess, min_gap=ABOVE_DB / 2)
        if cut is not None:
            return excess > cut, lit
        return run[:, bins].any(axis=1) & (lit >= MIN_FILL), lit

    half = abs(f[1] - f[0]) / 2
    bands = []
    for a, b in candidates:
        bins = np.zeros(NBINS, bool)
        bins[a:b] = True
        bins &= use
        on, lit = decide(bins, floor)
        if (~on).sum() >= n_first and on.any():                     # this band's own floor
            fl = floor.copy()
            fl[bins] = rel[~on][:, bins].mean(axis=0)
            on, lit = decide(bins, fl)
        how = ("both" if bright[a:b].any() and together[a:b].any()
               else "bright" if bright[a:b].any() else "together")
        if how == "bright" and (on.mean() < MIN_BLOCK_ON or np.median(lit[on]) < MIN_FILL):
            continue                                                 # scattered packets, not a band
        init = np.zeros(n, bool)
        for s0 in starts[on]:
            init[s0:s0 + blk] = True
        bands.append({"_lo": float(f[a] - half), "_hi": float(f[b - 1] + half), "_init": init,
                      "found_by": how, "on_frac_blocks": round(float(on.mean()), 4)})

    def switching(d):
        return (d["on_frac"] >= MIN_ON and d["_n_events"] >= MIN_RUNS
                and d["separation_db"] >= MIN_LEVEL_DB and d["on_frac"] <= MAX_ON
                and d["_hi"] - d["_lo"] >= MIN_WIDTH_MHZ)

    if not bands:
        return _no_band(n, checked)

    # 2-3. time each band; keep those that really switch
    for d in bands:
        d["_K"] = None
    _fine_timing(iq, stretches, fs, bands, checked, blk)
    bands = [d for d in bands if switching(d)]
    if not bands:
        return _no_band(n, checked)

    # 4. sharp edges (a band whose two on-levels sit at different frequencies is split into
    # two bands), then the timing again within the sharp edges
    bands = _sharpen(iq, fs, bands, f_fine, use_fine, per, n)
    for d in bands:
        # the spread of a window's level shrinks with the square root of its length
        width = max((d["_hi"] - d["_lo"]) * 1e6, 1.0)
        shortest = max(int(round(SHORT_US * 1e-6 * fs)), int(np.ceil(SHORT_DOF * fs / width)))
        k = (TARGET_SPREADS / max(d["separation_spreads"], 1e-6)) ** 2
        d["_w_want"] = int(min(d["_w_used"], max(shortest, np.ceil(d["_w_used"] * k))))
    _fine_timing(iq, stretches, fs, bands, checked, blk)
    bands = [d for d in bands if switching(d)]                     # checked again, sharp edges
    if not bands:
        return _no_band(n, checked)
    on_mask = np.zeros(n, bool)
    for d in bands:
        on_mask |= d.pop("_on_mask")
        d["band_db"] = d.pop("band_db_windows")                     # from the final windows
        short = (d["high_mhz"] - d["low_mhz"] <= PACKET_MAX_MHZ and d["on_run_ms"] is not None
                 and d["on_run_ms"] <= PACKET_MAX_MS and d["on_frac"] <= PACKET_MAX_ON)
        d["kind"] = "short packets" if short else "band"
    order = ["low_mhz", "high_mhz", "on_frac", "band_db", "kind", "timing_reliable",
             "timing_error_est", "on_run_ms", "n_switches", "separation_db", "separation_spreads",
             "n_levels", "checked_ms", "on_ms", "off_ms", "timing_window_us", "found_by",
             "on_frac_blocks"]
    bands = [{k: d[k] for k in order} for d in bands]
    # the biggest (width x on-time) first; "band" before "short packets"
    bands.sort(key=lambda d: (d["kind"] != "band", -(d["high_mhz"] - d["low_mhz"]) * d["on_frac"]))
    big = bands[0]
    return {"band_low_mhz": big["low_mhz"], "band_high_mhz": big["high_mhz"],
            "band_on_frac": big["on_frac"], "band_on_mask": on_mask,
            "band_checked_mask": checked, "bands": bands}


def _edges(rise, lo, hi, f_fine, use_fine, per):
    """Sharp edges from a power rise per fine bin: the run of bins (0 Hz bins bridged, and dips
    of up to EDGE_DIP_BINS bins) around the strongest bin within lo..hi (searched up to one
    coarse bin beyond) whose rise is at least half of the band's rise (its 90th percentile
    within lo..hi). Returns (low_mhz, high_mhz)."""
    half_fine = abs(f_fine[1] - f_fine[0]) / 2
    inside = (f_fine >= lo) & (f_fine <= hi) & use_fine
    if inside.sum() == 0:
        inside = (f_fine >= lo) & (f_fine <= hi)
    fa, fb = int(np.flatnonzero(inside)[0]), int(np.flatnonzero(inside)[-1]) + 1
    level = float(np.percentile(rise[inside], 90))
    thresh = 1 + 0.5 * (level - 1)
    lo_w, hi_w = max(0, fa - per), min(len(rise), fb + per)
    lit = np.zeros(len(rise), bool)
    lit[lo_w:hi_w] = (rise[lo_w:hi_w] >= thresh) | ~use_fine[lo_w:hi_w]
    # a real edge drops and stays down: a dip of up to EDGE_DIP_BINS bins inside the band (the
    # few "off" windows of a band on most of the time can hold something else) is bridged
    for a, b in _runs(~lit[lo_w:hi_w]):
        if b - a <= EDGE_DIP_BINS and a > 0 and lo_w + b < hi_w:
            lit[lo_w + a:lo_w + b] = True
    peak = int(np.flatnonzero(inside)[np.argmax(rise[inside])])
    best = [r for r in _runs(lit) if r[0] <= peak < r[1]]
    a, b = best[0] if best else (fa, fb)
    idx = np.flatnonzero(lit[a:b] & use_fine[a:b]) + a
    if len(idx) == 0:
        idx = np.flatnonzero(inside)
    return float(f_fine[idx[0]] - half_fine), float(f_fine[idx[-1]] + half_fine)


def _sharpen(iq, fs, bands, f_fine, use_fine, per, n):
    """Sharp edges of each band from its timing: the fine spectra (0.23 MHz bins) of its
    windows, each weighted by its chance of being in each level, give the band's mean spectrum
    per level; over the off level's, that is the power rise per frequency. Weighting every
    window by its chance (not keeping only the windows the model is surest of) avoids picking
    windows where the noise happened to add power. When the model found two on-levels whose
    lit frequencies hardly overlap (< SPLIT_OVERLAP) and lie apart (>= SPLIT_GAP_MHZ), they
    are two signals side by side (in
    AIR_0010_00 a band and a rare, much stronger narrow signal next to it): the band is split
    into two, each with its own edges and a first guess of its timing. Otherwise one band, its
    edges from all on-levels together. Returns the new list of bands."""
    out = []
    for d in bands:
        w, pos, g, ons, lv = d["_w_used"], d["_pos_all"], d["_g"], d["_on_states"], d["_levels_db"]
        if len(pos) > MAX_EDGE_WINDOWS:
            k = np.linspace(0, len(pos) - 1, MAX_EDGE_WINDOWS).astype(int)
            pos_s, g_s = pos[k], g[k]
        else:
            pos_s, g_s = pos, g
        K = g.shape[1]
        sums = np.zeros((K, NFFT))
        for i, p in _block_spectra(iq, pos_s, w, max(1, w // NFFT)):
            sums += g_s[i:i + len(p)].T @ p
        weight = g_s.sum(axis=0) + 1e-12
        offs = [j for j in range(K) if j not in ons]
        off_spec = sums[offs].sum(axis=0) / weight[offs].sum()
        split = False
        if len(ons) == 2:
            rises = [(sums[j] / weight[j]) / off_spec for j in ons]
            lit = []
            for r in rises:
                lo_j, hi_j = _edges(r, d["_lo"], d["_hi"], f_fine, use_fine, per)
                lit.append((f_fine >= lo_j) & (f_fine <= hi_j) & use_fine)
            if lit[0].any() and lit[1].any():
                overlap = (lit[0] & lit[1]).sum() / min(lit[0].sum(), lit[1].sum())
                f0, f1 = f_fine[lit[0]], f_fine[lit[1]]
                gap = max(f1.min() - f0.max(), f0.min() - f1.max())
                split = overlap < SPLIT_OVERLAP and gap >= SPLIT_GAP_MHZ
        if split:
            for j, r in zip(ons, rises):
                lo_j, hi_j = _edges(r, d["_lo"], d["_hi"], f_fine, use_fine, per)
                init = np.zeros(n, bool)
                for a in pos[g[:, j] > 0.5]:
                    init[a:a + w] = True
                out.append({"_lo": lo_j, "_hi": hi_j, "_init": init, "_K": None,
                            "_min_on_db": max(MIN_LEVEL_DB, float(lv[j]) - SPLIT_LEVEL_TOL_DB),
                            "low_mhz": round(lo_j, 2), "high_mhz": round(hi_j, 2),
                            "found_by": d["found_by"], "on_frac_blocks": d["on_frac_blocks"],
                            "separation_spreads": d["separation_spreads"], "_w_used": w})
            continue
        on_spec = sums[ons].sum(axis=0) / weight[ons].sum()
        lo_mhz, hi_mhz = _edges(on_spec / off_spec, d["_lo"], d["_hi"], f_fine, use_fine, per)
        d.update({"low_mhz": round(lo_mhz, 2), "high_mhz": round(hi_mhz, 2),
                  "_lo": lo_mhz, "_hi": hi_mhz, "_init": d.pop("_on_mask"), "_K": d["n_levels"]})
        out.append(d)
    for d in out:
        for k in ("_g", "_pos_all", "_on_states", "_on_mask", "_levels_db"):
            d.pop(k, None)
    return out


# ---------------------------------------------------------------------------
# fine timing: a hidden Markov model of a band's power in short windows
# ---------------------------------------------------------------------------
def _forward_backward(loge, T, pi, start, piece=PIECE_WINDOWS):
    """Posteriors of a K-state chain: the textbook forward-backward recursion (checked against
    a plain loop). The quiet stretches are independent (the chain starts afresh in each), so
    they are laid side by side and run together, one window position at a time; a stretch
    longer than `piece` windows is cut into pieces (a piece starts afresh too, which changes
    only its first few windows). loge: (n, K) log likelihood of each window in each state;
    T: KxK switching probabilities; pi: probabilities at the start; start: True where a
    stretch begins. Returns gamma (n, K): the chance of each state per window, xi (K, K): the
    expected switches, and the log likelihood of all windows."""
    n, K = loge.shape
    c = loge.max(axis=1)
    e = np.exp(loge - c[:, None])
    bounds = np.flatnonzero(start).tolist() + [n]
    pieces = [(p, min(p + piece, b)) for a, b in zip(bounds[:-1], bounds[1:])
              for p in range(a, b, piece)]
    P, Lmax = len(pieces), max(b - a for a, b in pieces)
    idx = np.full((P, Lmax), -1, np.int64)
    for i, (a, b) in enumerate(pieces):
        idx[i, :b - a] = np.arange(a, b)
    valid = idx >= 0
    E = np.where(valid[:, :, None], e[np.maximum(idx, 0)], 0.0)         # (pieces, position, K)
    alpha = np.zeros((P, Lmax, K))
    a_ = pi[None, :] * E[:, 0]
    s = a_.sum(axis=1)
    lognorm = float(np.log(s).sum())
    alpha[:, 0] = a_ / s[:, None]
    for t in range(1, Lmax):
        v = valid[:, t]
        a_ = (alpha[:, t - 1] @ T) * E[:, t]
        s = np.where(v, a_.sum(axis=1), 1.0)
        lognorm += float(np.log(s[v]).sum())
        alpha[:, t] = np.where(v[:, None], a_ / s[:, None], 0.0)
    beta = np.zeros((P, Lmax, K))
    beta[valid] = 1.0
    for t in range(Lmax - 2, -1, -1):
        b_ = (E[:, t + 1] * beta[:, t + 1]) @ T.T
        b_ /= np.maximum(b_.sum(axis=1, keepdims=True), 1e-300)
        beta[:, t] = np.where((valid[:, t] & valid[:, t + 1])[:, None], b_, beta[:, t])
    g = alpha * beta
    g /= np.maximum(g.sum(axis=2, keepdims=True), 1e-300)
    xi = np.zeros((K, K))
    if Lmax > 1:
        x = (alpha[:, :-1, :, None] * T[None, None] * (E[:, 1:] * beta[:, 1:])[:, :, None, :])[valid[:, 1:]]
        if len(x):
            x /= x.sum(axis=(1, 2), keepdims=True)
            xi = x.sum(axis=0)
    gamma = np.zeros((n, K))
    gamma[idx[valid]] = g[valid]
    return gamma, xi, lognorm + float(c.sum())


def _gamma_logpdf(x, lx, m, k):
    """log density of window powers x (log lx) for gamma levels with means m and shapes k."""
    from scipy.special import gammaln
    return (k - 1) * lx[:, None] - x[:, None] * (k / m) - k * np.log(m / k) - gammaln(k)


def _gamma_shape(s):
    """Gamma shape from s = log(mean) - mean(log) (Minka's start, then Newton steps)."""
    from scipy.special import digamma, polygamma
    s = max(float(s), 1e-6)
    k = (3 - s + np.sqrt((s - 3) ** 2 + 24 * s)) / (12 * s)
    for _ in range(4):
        k -= (np.log(k) - digamma(k) - s) / (1 / k - polygamma(1, k))
        k = min(max(k, 0.2), 1e5)
    return k


def _fit_levels(x, start, labels, K, n_iter=HMM_ITER, tol=1e-4):
    """A K-state hidden Markov model of window powers x: each state a level (a gamma
    distribution, the exact shape of a noise-like signal's power over a window), and how likely
    the band is to switch from one window to the next, all learned from the data (Baum-Welch,
    starting from `labels`). States are sorted by level. Returns a dict with g (the chance of
    each state per window), loo (the same judged from the OTHER windows only: the window's own
    value divided out), m (levels), k (shapes), T, ll (log likelihood)."""
    lx = np.log(x)
    m = np.array([x[labels == j].mean() for j in range(K)])
    k = np.array([_gamma_shape(np.log(x[labels == j].mean()) - lx[labels == j].mean())
                  for j in range(K)])
    c = np.ones((K, K))
    stay = ~start[1:]
    np.add.at(c, (labels[:-1][stay], labels[1:][stay]), 1)
    T = c / c.sum(axis=1, keepdims=True)
    pi = np.bincount(labels, minlength=K) / len(labels) + 1e-6
    pi /= pi.sum()
    for _ in range(n_iter):
        g, xi, _ = _forward_backward(_gamma_logpdf(x, lx, m, k), T, pi, start)
        w = g.sum(axis=0) + 1e-12
        m_n = (g * x[:, None]).sum(axis=0) / w
        ml = (g * lx[:, None]).sum(axis=0) / w
        k_n = np.array([_gamma_shape(np.log(m_n[j]) - ml[j]) for j in range(K)])
        T_n = (xi + 1e-6) / (xi + 1e-6).sum(axis=1, keepdims=True)
        pi_n = (g[start].mean(axis=0) if start.any() else g[0]) + 1e-6
        o = np.argsort(m_n)                                          # states sorted by level
        m_n, k_n, T_n, pi_n = m_n[o], k_n[o], T_n[np.ix_(o, o)], pi_n[o]
        done = np.abs(m_n / m - 1).max() < tol and np.abs(T_n - T).max() < tol
        m, k, T, pi = m_n, k_n, T_n, pi_n / pi_n.sum()
        if done:
            break
    loge = _gamma_logpdf(x, lx, m, k)
    g, _, ll = _forward_backward(loge, T, pi, start)
    with np.errstate(divide="ignore", invalid="ignore"):
        loo = g / np.maximum(np.exp(loge - loge.max(axis=1, keepdims=True)), 1e-300)
        loo /= loo.sum(axis=1, keepdims=True)
    loo = np.nan_to_num(loo, nan=0.0)
    return {"g": g, "loo": loo, "m": m, "k": k, "T": T, "ll": ll, "K": K}


def _levels(x, start, init_on, K=None):
    """The model for one band's window powers: 2 levels (off, on) or 3 (off and two on-levels,
    such as a link at two powers, or a band and a rarer signal next to it), chosen by the
    Bayesian information criterion. A third level counts only when it sits >= STATE_GAP_DB from
    the others, holds >= MIN_STATE_SHARE of the windows and lasts >= MIN_DWELL windows on average
    (windows a switch cuts through sit between off and on for about one window: not a level).
    K given: that many levels."""
    lab = np.asarray(init_on, bool).astype(int)
    if lab.sum() < 5 or (1 - lab).sum() < 5:
        lab = (x > np.median(x)).astype(int)
    if K is None or K == 2:
        f2 = _fit_levels(x, start, lab, 2)
        if K == 2:
            return f2
    lx = np.log(x)
    cen = np.percentile(lx, [10, 70, 99.7])                         # three groups in log power
    for _ in range(20):
        lab3 = np.argmin(np.abs(lx[:, None] - cen[None, :]), axis=1)
        new = np.array([lx[lab3 == j].mean() if (lab3 == j).any() else cen[j] for j in range(3)])
        if np.allclose(new, cen):
            break
        cen = new
    if np.bincount(lab3, minlength=3).min() < 5:
        return f2 if K is None else _fit_levels(x, start, lab, 2)
    f3 = _fit_levels(x, start, lab3, 3)
    if K == 3:
        return f3
    nw = len(x)
    bic2 = -2 * f2["ll"] + (2 * 2 + 2 + 1) * np.log(nw)
    bic3 = -2 * f3["ll"] + (2 * 3 + 6 + 2) * np.log(nw)
    gaps = 10 * np.log10(f3["m"][1:] / f3["m"][:-1])
    share = f3["g"].mean(axis=0)
    dwell = 1 / np.maximum(1 - np.diag(f3["T"]), 1e-9)
    if bic3 < bic2 and gaps.min() >= STATE_GAP_DB and share.min() >= MIN_STATE_SHARE \
            and dwell.min() >= MIN_DWELL:
        return f3
    return f2


def _fine_timing(iq, stretches, fs, bands, checked, join):
    """Time each band (its range _lo.._hi MHz) in short windows. In every quiet stretch the
    band's frequencies are cut out with a filter and their power is measured in windows of
    FINE_US (at least MIN_DOF independent values, so narrow bands get longer windows; or the
    band's _w_want), relative to the stretch's power outside all bands (so the receiver's slow
    level changes cancel; the median over the stretch, so other radios' packets there do not
    move it). A hidden Markov model of the window powers (2 or 3 levels, _levels)
    gives the chance that the band is on (any level at least MIN_LEVEL_DB above the lowest) in
    each window. `_init` (bool per sample) is the first guess; `_K` the number of levels, if
    already chosen. Adds to each band: on_frac, checked_ms, on_ms, off_ms, n_switches,
    on_run_ms, separation_db, separation_spreads, n_levels, timing_window_us,
    timing_error_est, timing_reliable, band_db_windows, and _on_mask (per sample), _pos_all,
    _g, _on_states, _w_used, _n_events (on runs, those less than `join` samples apart counted
    as one)."""
    from scipy.fft import next_fast_len
    from scipy.special import polygamma
    n = len(iq)
    ref_lo = max(0.6, 0.02 * fs / 1e6)
    edge = min(EDGE_MHZ, 0.45 * fs / 1e6)
    base_w = max(1, int(round(FINE_US * 1e-6 * fs)))
    for d in bands:
        width = max((d["_hi"] - d["_lo"]) * 1e6, 1.0)
        d["_w"] = d.pop("_w_want", None) or max(base_w, int(np.ceil(MIN_DOF * fs / width)))
        d["_x"], d["_pos"], d["_start"], d["_first"], d["_core"] = [], [], [], [], []
    for s, e in stretches:
        L = e - s
        if L < min(d["_w"] for d in bands):
            continue
        nf = next_fast_len(L)
        X = np.fft.fft(np.asarray(iq[s:e], dtype=np.complex128), nf)
        f = np.fft.fftfreq(nf, 1 / fs) / 1e6
        judged = (np.abs(f) > ref_lo) & (np.abs(f) <= edge)
        ref = judged.copy()
        for d in bands:
            ref &= ~((f >= d["_lo"] - 0.5) & (f <= d["_hi"] + 0.5))
        # the stretch's level outside all bands: the median over short pieces, so another
        # radio's packet there cannot move it (a mean would shift the whole stretch)
        if ref.any():
            pr = np.abs(np.fft.ifft(X * ref)[:L]) ** 2
            q = max(1, base_w)
            nq = L // q
            ref_level = float(np.median(pr[:nq * q].reshape(nq, q).mean(axis=1))) if nq else float(pr.mean())
        else:
            ref_level = 1.0
        for d in bands:
            w = d["_w"]
            nw = L // w
            if nw == 0:
                continue
            keep = judged & (f >= d["_lo"]) & (f <= d["_hi"])
            y = np.fft.ifft(X * keep)[:nw * w]
            d["_x"].append(np.mean((np.abs(y) ** 2).reshape(nw, w), axis=1) / ref_level + 1e-30)
            m = min(CORE_MHZ, (d["_hi"] - d["_lo"]) / 4)
            core = judged & (f >= d["_lo"] + m) & (f <= d["_hi"] - m)
            yc = np.fft.ifft(X * core)[:nw * w]
            d["_core"].append(np.mean((np.abs(yc) ** 2).reshape(nw, w), axis=1) / ref_level)
            pos = s + w * np.arange(nw)
            d["_pos"].append(pos)
            st = np.zeros(nw, bool)
            st[0] = True
            d["_start"].append(st)
            d["_first"].append(d["_init"][pos + w // 2])
    n_chk = int(checked.sum())
    for d in bands:
        w = d.pop("_w")
        x, pos = np.concatenate(d.pop("_x")), np.concatenate(d.pop("_pos"))
        start, first = np.concatenate(d.pop("_start")), np.concatenate(d.pop("_first"))
        core = np.concatenate(d.pop("_core"))
        fit = _levels(x, start, first, d.get("_K"))
        lv = 10 * np.log10(fit["m"] / fit["m"][0])
        ons = [j for j in range(fit["K"]) if lv[j] >= d.get("_min_on_db", MIN_LEVEL_DB)]
        p_on = fit["g"][:, ons].sum(axis=1) if ons else np.zeros(len(x))
        loo = fit["loo"][:, ons].sum(axis=1) if ons else np.zeros(len(x))
        on = p_on > 0.5
        sure = np.maximum(p_on, 1 - p_on)
        on_mask = np.zeros(n, bool)
        for a in pos[on]:
            on_mask[a:a + w] = True
        on_mask &= checked
        runs, events = [], 0
        gap_w = max(1, int(np.ceil(join / w)))
        bounds = np.flatnonzero(start).tolist() + [len(on)]
        for a, b in zip(bounds[:-1], bounds[1:]):
            rr = _runs(on[a:b])
            runs += [r1 - r0 for r0, r1 in rr]
            events += sum(1 for q in range(len(rr)) if q == 0 or rr[q][0] - rr[q - 1][1] >= gap_w)
        # expected share of wrong samples: the model's own doubt per window, plus the window
        # size: where the band switches inside a window, part of it is wrong whatever the
        # model says (on average a quarter of a window per switch)
        err = float(np.mean(1 - sure)) + 2 * len(runs) * (w / 4) / max(len(on) * w, 1)

        def mean_w(v, wt):
            return float((wt * v).sum() / max(wt.sum(), 1e-12))
        sep = 10 * np.log10(max(mean_w(x, p_on), 1e-30) / max(mean_w(x, 1 - p_on), 1e-30))
        main = max(ons, key=lambda j: fit["g"][:, j].sum()) if ons else 0
        sd_db = 4.343 * np.sqrt((polygamma(1, fit["k"][0]) + polygamma(1, fit["k"][main])) / 2)
        spreads = float(sep / sd_db) if sd_db > 0 else 0.0
        # strength: power just inside the edges, in windows that their NEIGHBOURS say are surely
        # on (or off). Judged without the window's own value, the choice cannot favour windows
        # where the noise happened to add power, and windows a switch falls in drop out. Too
        # few such windows: every window weighted by its chance of being on (and off).
        # The middle (median) of each group, not the mean: the few "off" windows of a band on
        # most of the time can hold something else (another weak signal), which lifts their mean.
        sel_on, sel_off = loo > NEIGHBOURS_SURE, loo < 1 - NEIGHBOURS_SURE
        if sel_on.sum() >= 20 and sel_off.sum() >= 20:
            rise = np.median(core[sel_on]) / np.median(core[sel_off])
        else:
            rise = mean_w(core, p_on) / max(mean_w(core, 1 - p_on), 1e-30)
        d.update({
            "on_frac": round(float(on_mask.sum()) / n_chk, 4) if n_chk else 0.0,
            "checked_ms": round(n_chk / fs * 1e3, 1),
            "on_ms": round(float(on_mask.sum()) / fs * 1e3, 1),
            "off_ms": round(float(n_chk - on_mask.sum()) / fs * 1e3, 1),
            "n_switches": len(runs),
            "on_run_ms": round(float(np.median(runs)) * w / fs * 1e3, 3) if runs else None,
            "separation_db": round(float(sep), 2),
            "separation_spreads": round(spreads, 1),
            "n_levels": int(fit["K"]),
            "timing_window_us": round(w / fs * 1e6, 1),
            "timing_error_est": round(err, 4),
            "timing_reliable": bool(err < MAX_TIMING_ERROR and spreads >= MIN_SPREADS_RELIABLE),
            "band_db_windows": round(float(10 * np.log10(max(rise, 1e-12))), 2),
            "_on_mask": on_mask, "_pos_all": pos, "_g": fit["g"], "_on_states": ons,
            "_levels_db": lv,
            "_w_used": w, "_n_events": events})


def measure_floor(iq, mask, band_mask=None):
    """Mean power of the receiver noise: quiet samples (mask False) where the band is
    OFF (band_mask False). Returns a float (same units as iq power)."""
    not_built("measure_floor", "Member 1")


def measure_receiver_flaws(iq, mask, fs):
    """The receiver's flaws, measured from the real bursts (mirror / image) and the noise.

    Returns {"q_gain", "iq_phase_deg", "image_rejection_db", "filter_edge_db"}."""
    not_built("measure_receiver_flaws", "Member 1")

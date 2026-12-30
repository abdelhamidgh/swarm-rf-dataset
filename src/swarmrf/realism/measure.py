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
            "band_on_mask": np.zeros(n, bool), "band_checked_mask": checked, "bands": [],
            "band_on_runs": []}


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
      band_on_runs        per band (same order as `bands`): its on-times, an (k, 2) array of
                          [start, end) sample indices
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
        d["_runs"] = np.array(_runs(d["_on_mask"]), dtype=np.int64).reshape(-1, 2)
        on_mask |= d.pop("_on_mask")
        d["band_db"] = d.pop("band_db_windows")                     # from the final windows
        short = (d["high_mhz"] - d["low_mhz"] <= PACKET_MAX_MHZ and d["on_run_ms"] is not None
                 and d["on_run_ms"] <= PACKET_MAX_MS and d["on_frac"] <= PACKET_MAX_ON)
        d["kind"] = "short packets" if short else "band"
    order = ["low_mhz", "high_mhz", "on_frac", "band_db", "kind", "timing_reliable",
             "timing_error_est", "on_run_ms", "n_switches", "separation_db", "separation_spreads",
             "n_levels", "checked_ms", "on_ms", "off_ms", "timing_window_us", "found_by",
             "on_frac_blocks"]
    pairs = [({k: d[k] for k in order}, d["_runs"]) for d in bands]
    # the biggest (width x on-time) first; "band" before "short packets"
    pairs.sort(key=lambda p: (p[0]["kind"] != "band", -(p[0]["high_mhz"] - p[0]["low_mhz"]) * p[0]["on_frac"]))
    bands = [p[0] for p in pairs]
    big = bands[0]
    return {"band_low_mhz": big["low_mhz"], "band_high_mhz": big["high_mhz"],
            "band_on_frac": big["on_frac"], "band_on_mask": on_mask,
            "band_checked_mask": checked, "bands": bands,
            "band_on_runs": [p[1] for p in pairs]}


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


# measuring the noise floor
FLOOR_WIN_US = 8.0        # power in windows of 8 us of clean noise (about 480 values each) ...
FLOOR_MARGIN_US = 16.0    # ... at least this far from any moment a band is on
FLOOR_DROP_SPREADS = 6.0  # the whole-window check leaves out windows this many spreads above
                          # the typical window
DENSITY_MHZ = (1.0, 14.0)  # floor_density: power per MHz over this part (both sides), where the
                          # receiver is flat in all recordings (its filter edge differs)
FLOOR_CHUNK = 4096        # windows per batch (memory)
DC_MIN_DB = -60.0         # a DC offset below this (relative to the floor) reads as this
FLOOR_MAX_SPECTRA = 60000  # the per-frequency medians use at most this many windows (evenly)


def clean_windows(n, mask, fs, band_mask, checked_mask, w):
    """Start samples of the clean receiver-noise windows (the ones measure_floor and the
    flaws' noise correction use). Public: other steps (e.g. the converter's noise values) use
    the same windows so their noise agrees with the floor.

    Clean = quiet time (`checked_mask` from find_band, or, when it is None, the quiet
    stretches of noise_model.quiet_segments of `mask`) at least FLOOR_MARGIN_US from any
    moment `band_mask` (find_band's band_on_mask) is on, cut into whole windows of `w` samples
    (FLOOR_WIN_US in measure_floor). `n` = number of samples, `fs` in Hz.
    Returns (starts, run): int64 window start samples, and which clean stretch (0, 1, ...)
    each window is in; both empty when nothing is clean."""
    clean = np.zeros(n, bool)
    if checked_mask is not None:
        clean[:] = np.asarray(checked_mask, bool)[:n]
    else:
        for s, e in quiet_segments(np.asarray(mask, bool)[:n], fs):
            clean[s:e] = True
    if band_mask is not None:
        m = int(round(FLOOR_MARGIN_US * 1e-6 * fs))
        for s, e in _runs(np.asarray(band_mask, bool)[:n]):
            clean[max(0, s - m):min(n, e + m)] = False
    starts, runs = [], []
    for r, (a, b) in enumerate(_runs(clean)):
        k = (b - a) // w
        if k:
            starts.append(a + w * np.arange(k))
            runs.append(np.full(k, r))
    if not starts:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(starts).astype(np.int64), np.concatenate(runs)


_clean_windows = clean_windows  # old private name, kept so existing imports keep working


def _window_batches(iq, starts, w):
    for i in range(0, len(starts), FLOOR_CHUNK):
        st = starts[i:i + FLOOR_CHUNK]
        yield i, iq[st[:, None] + np.arange(w)[None, :]]


def floor_details(iq, mask, band_mask=None, fs=60e6, checked_mask=None):
    """The receiver noise floor of a recording, with the values that go with it (see
    _floor_core)."""
    return _floor_core(iq, mask, band_mask, fs, checked_mask)[0]


def _floor_core(iq, mask, band_mask=None, fs=60e6, checked_mask=None):
    """The receiver noise floor of a recording, with the values that go with it. Returns
    (values, psd, f): psd = the noise's power per Hz in 256 bins (fftshift order) at f (MHz),
    without the DC offset (None when there is too little clean time).

    Clean samples: quiet time (`checked_mask` from find_band, or the quiet stretches) at least
    16 us from any moment `band_mask` is on (find_band's band_on_mask: every band, the short
    packets of other radios included), cut into windows of 8 us.

    The floor is taken frequency by frequency: in each of the 256 frequency bins, the median of
    the windows' power, divided by ln 2 (for receiver noise, Gaussian, a bin's power over one
    piece is exponential: its mean is its median / ln 2). Something that nothing flagged, such
    as another radio's packets, is narrow and short, so it reaches any one bin in only a few of
    the windows and does not move the median, even when such packets are dense (they would be
    in almost every window, and a floor from whole windows would follow them). The spectra are
    taken without the DC offset (a constant, not noise); summed over all bins they give
    floor_power_no_dc, and with the DC offset's power added floor_power; over the receiver's
    flat part, floor_density.

    Returns
      floor_power         noise power (same scale as iq)
      floor_density       noise power per MHz, the mean over 1-14 MHz on both sides (the
                          receiver is flat there in all our recordings, while its filter edge
                          differs): floor_power depends on the filter edge, this does not
      floor_power_no_dc   floor_power without the receiver's DC offset
      dc_offset_db        the DC offset's power relative to floor_power (dB); the offset drifts,
                          so it is taken per clean stretch (and its size changes along a
                          recording: dc_first_half_db, dc_second_half_db); -60 dB means too
                          small to measure
      floor_clean_ms      clean time the floor is measured on
      floor_first_half, floor_second_half   the floor in each half of the recording
      floor_window_based  a check: the mean power of whole windows, after leaving out windows
                          more than 6 spreads above the typical one (the spread taken below
                          it, where other signals cannot reach); agrees with floor_power when
                          other signals are rare
      floor_dropped_share the share of windows the check left out
      floor_plain_mean    the mean power of all clean windows (nothing left out)
      n_windows, window_us
    Too little clean time: the values are NaN."""
    iq = np.asarray(iq)
    n = len(iq)
    w = max(NFFT, int(round(FLOOR_WIN_US * 1e-6 * fs)))
    starts, run = clean_windows(n, mask, fs, band_mask, checked_mask, w)
    nan = float("nan")
    out = {k: nan for k in ("floor_power", "floor_density", "floor_power_no_dc", "dc_offset_db",
                            "dc_first_half_db", "dc_second_half_db",
                            "floor_clean_ms", "floor_first_half", "floor_second_half",
                            "floor_window_based", "floor_dropped_share", "floor_plain_mean")}
    out.update(n_windows=int(len(starts)), window_us=round(w / fs * 1e6, 2))
    if len(starts) < 20:
        return out, None, None
    hann = np.hanning(NFFT)
    norm = fs * (hann ** 2).sum()                                   # |FFT|^2 -> power per Hz
    k = max(1, len(starts) // FLOOR_MAX_SPECTRA)                    # windows used for the medians
    p = np.empty(len(starts))
    wsum = np.empty(len(starts), complex)
    for i, x in _window_batches(iq, starts, w):
        p[i:i + len(x)] = np.mean(np.abs(x) ** 2, axis=1)
        wsum[i:i + len(x)] = x.sum(axis=1)
    # the DC offset drifts (over a whole recording it partly cancels), so it is taken per
    # clean stretch, where it is nearly constant
    nrun = int(run.max()) + 1
    run_len = np.bincount(run, minlength=nrun) * w
    dc_run = (np.bincount(run, wsum.real, nrun) + 1j * np.bincount(run, wsum.imag, nrun)) / np.maximum(run_len, 1)
    # the DC offset is not noise (at 0 Hz the median / ln 2 rule does not hold): the spectra
    # are taken without it, and its power is added back to floor_power
    spec = []
    for i, x in _window_batches(iq, starts[::k], w):
        r = run[::k][i:i + len(x)]
        spec.append((np.abs(np.fft.fft((x[:, :NFFT] - dc_run[r][:, None]) * hann, axis=1)) ** 2)
                    .astype(np.float32))
    spec = np.concatenate(spec)

    def floor_of(rows):
        psd = np.fft.fftshift(np.median(spec[rows], axis=0)) / np.log(2) / norm
        return psd, float(psd.sum() * fs / NFFT)

    psd, floor_no_dc = floor_of(np.ones(len(spec), bool))
    # the DC offset's power: each stretch's |mean|^2, less the noise's own share of it (the
    # mean of L noise samples has power floor / L), weighted by the stretch's length
    def dc_of(sel):
        if not sel.any():
            return nan
        L = run_len[sel]
        return float(max(0.0, (L * (np.abs(dc_run[sel]) ** 2 - floor_no_dc / np.maximum(L, 1))).sum()
                         / L.sum()))

    run_first = np.zeros(nrun, bool)
    run_first[run[starts < n // 2]] = True
    dc_power = dc_of(np.ones(nrun, bool))
    floor = floor_no_dc + dc_power

    def dc_db(v):                                                   # -60 dB: too small to measure
        return max(float(10 * np.log10(max(v, 1e-300) / floor)), DC_MIN_DB) if v == v else nan
    f = np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs)) / 1e6
    flat = (np.abs(f) >= DENSITY_MHZ[0]) & (np.abs(f) <= DENSITY_MHZ[1])
    first = (starts[::k][:len(spec)] < n // 2)
    # the check from whole windows
    lp = np.log(p + 1e-300)
    med = float(np.median(lp))
    spread = max(1.4826 * float(np.median(med - lp[lp <= med])), 1e-3)
    keep = lp <= med + FLOOR_DROP_SPREADS * spread
    out.update({
        "floor_power": floor,
        "floor_density": float(psd[flat].mean() * 1e6),
        "floor_power_no_dc": floor_no_dc,
        "dc_offset_db": dc_db(dc_power),
        "dc_first_half_db": dc_db(dc_of(run_first)),
        "dc_second_half_db": dc_db(dc_of(~run_first)),
        "floor_clean_ms": round(len(starts) * w / fs * 1e3, 1),
        "floor_first_half": floor_of(first)[1] + dc_power if first.sum() >= 20 else nan,
        "floor_second_half": floor_of(~first)[1] + dc_power if (~first).sum() >= 20 else nan,
        "floor_window_based": float(p[keep].mean()),
        "floor_dropped_share": round(float(1 - keep.mean()), 5),
        "floor_plain_mean": float(p.mean()),
    })
    return out, psd, f


def measure_floor(iq, mask, band_mask=None, fs=60e6, checked_mask=None):
    """Mean power of the receiver noise: quiet samples (mask False) where the bands are OFF
    (band_mask False, with a 16 us margin), in 8 us windows, taken frequency by frequency
    (median / ln 2 per bin, so other radios' packets nothing flagged do not lift it). Returns a
    float (same units as iq power). `fs` (sample rate) and
    `checked_mask` (find_band's band_checked_mask: exactly the time it judged) are optional.
    The other values for the measurement file come from floor_details."""
    return floor_details(iq, mask, band_mask, fs, checked_mask)["floor_power"]


# measuring the receiver's flaws
# Where the mirror is measured. Every limit comes from what the values are for (our messages,
# within about +-2 MHz of the centre) or from the sample rate, not from particular recordings.
FLAW_LOW_BINS = 2.5       # lowest frequency: past the DC offset (0 Hz) and the Hann window's
#                           spread around it (2 bins each side): 0.59 MHz at 60 MS/s
FLAW_NEAR_MHZ = 5.0       # the main keys: up to here (the messages reach about +-2 MHz; up to 5
#                           MHz gives margin and more data, and the held-out check (check_flaws)
#                           finds 0.6-3 and 0.6-5 MHz equally good near the centre)
FLAW_WIDE_MHZ = 27.0      # the _wide keys: up to here (the receiver filter's edge)
FLAW_NYQ_SHARE = 0.45     # never past 0.45 x the sample rate (any sample rate)
FLAW_BANDS_MHZ = (0.6, 3, 6, 9, 12, 15, 18, 21, 24, 27)   # image_rejection_by_freq: these bands
# When the near-centre values count as measured (else null + the reason):
NEAR_MAX_ERROR = 0.5      # expected error at most half the mirror's size (100% = no better than
#                           assuming no mirror at all) ...
NEGLIGIBLE_DB = 45.0      # ... or the error itself at least 45 dB below the signal (the "no flaw"
#                           level of the checks: its effect on a message is far under the noise)
MAX_NOISE_SHARE = 0.5     # and at most half of the burst pieces' power in the range is noise
#                           (beyond, the noise correction would be most of the result)
MIN_GROUPS = 10           # bursts needed to judge the error (bootstrap over bursts)
MIN_PIECES = 100          # pieces of 256 samples needed at all
CLIP_NEAR = 0.98          # a piece with a sample this close to the clip level is left out ...
CLIP_MIN_COUNT = 20       # ... when the recording clips: >= this many samples (and >= 1e-5 of
CLIP_MIN_SHARE = 1e-5     # them) within 0.5% of its largest |I| or |Q|
FLAW_BOOT = 400           # bootstrap rounds for the 95% intervals
FLAW_MAX_PIECES = 400000  # pieces used per method at most (evenly spread)
SHAPE_BINS = 64           # filter_shape_db: the receiver's shape in this many steps
SHAPE_DC_GUARD_MHZ = DENSITY_MHZ[0]   # ... filled in from its neighbours within +-1 MHz (the
#                           drifting DC offset; the flat part used as the 0 dB reference starts here)
EDGE_MHZ_RANGE = (20.0, 25.0)   # filter_edge_db: the drop here vs the flat part (DENSITY_MHZ)


def imbalance_from_rho(rho):
    """q_gain, iq_phase_deg and image_rejection_db from the mirror ratio rho.

    Convention (the Level 1 noise model's, and the receiver step's): I stays, Q becomes
    q_gain * (Q cos(phi) + I sin(phi)). Then y = K1 x + K2 conj(x) with K1 = (1 + g e^{j phi})/2,
    K2 = (1 - g e^{-j phi})/2, and the mirror ratio rho = K2 / conj(K1) = (1 - b) / (1 + b) with
    b = g e^{-j phi}; so b = (1 - rho) / (1 + rho) exactly, and the image rejection
    |K1|^2 / |K2|^2 = 1 / |rho|^2."""
    rho = complex(rho)
    b = (1 - rho) / (1 + rho)
    return (float(abs(b)), float(-np.degrees(np.angle(b))),
            float(-20 * np.log10(max(abs(rho), 1e-12))))


def flaw_ranges(fs):
    """The two frequency ranges of the mirror (MHz, each side of the centre) at sample rate fs:
    (low, near) for the main keys, (low, wide) for the _wide keys."""
    low = FLAW_LOW_BINS * fs / NFFT / 1e6
    top = FLAW_NYQ_SHARE * fs / 1e6
    return (low, min(FLAW_NEAR_MHZ, top)), (low, min(FLAW_WIDE_MHZ, top))


def _mirror_sums(pieces, fs):
    """Per piece of 256 samples: Y(f) Y(-f) and |Y(f)|^2 + |Y(-f)|^2 for each mirror pair
    (+f, -f), per positive frequency bin from the low edge to the wide edge (flaw_ranges).
    Returns (num (n, k) complex, den (n, k), f (k,) MHz)."""
    hann = np.hanning(NFFT)
    Y = np.fft.fft(pieces * hann, axis=1)
    f = np.fft.fftfreq(NFFT, 1 / fs) / 1e6
    (low, _), (_, wide) = flaw_ranges(fs)
    pos = np.flatnonzero((f >= low) & (f <= wide))
    neg = (NFFT - pos) % NFFT
    num = Y[:, pos] * Y[:, neg]
    den = np.abs(Y[:, pos]) ** 2 + np.abs(Y[:, neg]) ** 2
    return num, den, f[pos]


def _group_sums(iq, starts, groups, fs):
    """The mirror sums of pieces of 256 samples starting at `starts`, added up per group (burst
    or quiet stretch) and per frequency bin. Returns (num (G, k) complex, den (G, k),
    count (G,) pieces, f (k,) MHz), or None without pieces."""
    if len(starts) == 0:
        return None
    if len(starts) > FLAW_MAX_PIECES:
        k = np.linspace(0, len(starts) - 1, FLAW_MAX_PIECES).astype(int)
        starts, groups = starts[k], groups[k]
    gid = np.unique(groups, return_inverse=True)[1]
    G = int(gid.max()) + 1
    num_g = den_g = fpos = None
    for i in range(0, len(starts), CHUNK):
        st = starts[i:i + CHUNK]
        x = iq[st[:, None] + np.arange(NFFT)[None, :]]
        num, den, fpos = _mirror_sums(x, fs)
        if num_g is None:
            num_g = np.zeros((G, len(fpos)), complex)
            den_g = np.zeros((G, len(fpos)))
        np.add.at(num_g, gid[i:i + CHUNK], num)
        np.add.at(den_g, gid[i:i + CHUNK], den)
    return num_g, den_g, np.bincount(gid, minlength=G).astype(float), fpos


def _rho_of(nb, db, cb, noise, sels):
    """The mirror ratio over each frequency selection in `sels`, from burst sums nb, db (..., k)
    of cb (...) pieces. With `noise` = (nn, dn, cn) sums of clean-noise pieces, the noise's share
    is taken out first: in a burst piece the receiver noise adds its own mirror sums (on average
    cn-normalised nn and dn per piece; signal and noise are unrelated, so the cross terms
    average out), which pull the result towards the NOISE's mirror (in our recordings much
    larger: noise added after the I/Q split). Returns (rho per selection, noise share of the
    burst power per selection (None without noise), uncorrected rho per selection)."""
    raw = [nb[..., s].sum(-1) / db[..., s].sum(-1) for s in sels]
    if noise is None:
        return raw, None, raw
    nn, dn, cn = noise
    cb = np.asarray(cb, float)[..., None]
    cn = np.asarray(cn, float)[..., None]
    nbc = nb - cb * nn / cn
    dnoise = cb * dn / cn
    rho, share = [], []
    for s in sels:
        d = db[..., s].sum(-1) - dnoise[..., s].sum(-1)
        rho.append(np.where(d > 0, nbc[..., s].sum(-1) / np.where(d > 0, d, 1), np.nan))
        share.append(dnoise[..., s].sum(-1) / db[..., s].sum(-1))
    return rho, share, raw


def _clip_level(iq):
    """The recording's clip level (largest |I| and |Q|) when it clips, else None: clipping
    leaves many samples at the very top value (in our recordings: about 290 000 in AIR_0010_00,
    1-2 in the others)."""
    out = []
    for v in (np.abs(iq.real), np.abs(iq.imag)):
        top = float(v.max())
        if top <= 0:
            return None
        cnt = int((v >= 0.995 * top).sum())
        out.append(top if cnt >= max(CLIP_MIN_COUNT, CLIP_MIN_SHARE * len(v)) else None)
    return None if out[0] is None and out[1] is None else out


def burst_pieces(iq, mask, min_len=NFFT):
    """Whole pieces of 256 samples inside each burst (mask on) of at least min_len samples,
    none with a sample near the clip level when the recording clips. Returns (starts, burst
    index of each piece, pieces before the clip rule)."""
    n = len(iq)
    mask = np.asarray(mask, bool)[:n]
    clip = _clip_level(iq) if n else None
    starts, groups, n_all = [], [], 0
    for g, (a, b) in enumerate(_runs(mask)):
        k = (b - a) // NFFT
        if k == 0 or b - a < min_len:
            continue
        st = a + NFFT * np.arange(k)
        n_all += k
        if clip is not None:
            x = iq[st[:, None] + np.arange(NFFT)[None, :]]
            bad = np.zeros(k, bool)
            for v, c in ((np.abs(x.real), clip[0]), (np.abs(x.imag), clip[1])):
                if c is not None:
                    bad |= (v >= CLIP_NEAR * c).any(axis=1)
            st = st[~bad]
        starts.append(st)
        groups.append(np.full(len(st), g))
    if not starts:
        return np.zeros(0, int), np.zeros(0, int), n_all
    return np.concatenate(starts), np.concatenate(groups), n_all


def _boot_sums(sums, picks):
    """Bootstrap sums: for each round, the groups' sums added with the counts in `picks`."""
    num_g, den_g, cnt_g, _ = sums
    G = len(cnt_g)
    W = np.stack([np.bincount(p, minlength=G) for p in picks]).astype(float)
    return W @ num_g, W @ den_g, W @ cnt_g


def _ci(vals):
    lo, hi = np.nanpercentile(np.asarray(vals, float), [2.5, 97.5], axis=0)
    return lo, hi


def json_ready(obj):
    """A copy safe for a JSON file: NaN and infinity become None (JSON has no NaN; Python's json
    would write the invalid word NaN), numpy numbers become plain numbers. Write the result with
    json.dump(..., allow_nan=False), so nothing can slip through."""
    if isinstance(obj, dict):
        return {str(k): json_ready(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_ready(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [json_ready(v) for v in obj.tolist()]
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if np.isfinite(v) else None
    return obj


def near_centre_verdict(n_groups, noise_share, rho, boot_rhos):
    """Whether the near-centre mirror is measured well enough to use. n_groups: bursts used;
    noise_share: share of the burst power near the centre that is noise (NaN if unknown); rho:
    the near-centre mirror ratio; boot_rhos: its bootstrap values (None without a bootstrap).
    Returns (reasons it is NOT measured (empty = measured), expected error / mirror size)."""
    reasons, rel = [], float("nan")
    if n_groups < MIN_GROUPS:
        reasons.append(f"too few bursts to judge the error ({n_groups} < {MIN_GROUPS})")
    if noise_share == noise_share and noise_share > MAX_NOISE_SHARE:
        reasons.append(f"mostly noise near the centre ({noise_share:.0%} of the burst power)")
    if rho != rho:
        reasons.append("no signal left near the centre after the noise")
    elif boot_rhos is not None:
        d = np.asarray(boot_rhos)
        d = d[np.isfinite(d)]
        err = float(np.sqrt(np.mean(np.abs(d - rho) ** 2))) if len(d) else float("nan")
        rel = err / abs(rho) if abs(rho) > 0 else float("inf")
        if not (err == err and (rel <= NEAR_MAX_ERROR or err <= 10 ** (-NEGLIGIBLE_DB / 20))):
            reasons.append(f"expected error {rel:.0%} of the mirror (limit {NEAR_MAX_ERROR:.0%}, "
                           f"or under -{NEGLIGIBLE_DB:.0f} dB)")
    return reasons, float(rel)


def measure_receiver_flaws(iq, mask, fs, band_mask=None, checked_mask=None, seed=0):
    """The receiver's flaws: I/Q imbalance (the mirror) and the band-edge shape.

    I/Q imbalance, convention (the Level 1 noise model's and the receiver step's): I stays, Q
    becomes q_gain * (Q cos(phi) + I sin(phi)), phi = iq_phase_deg. It leaves a faint mirror of
    every signal at the opposite frequency, image_rejection_db weaker. Measured with ONE formula,
    rho = sum Y(f) Y(-f) / sum (|Y(f)|^2 + |Y(-f)|^2) over pieces of 256 samples, on the real
    BURSTS (mask on: the signal path our messages imitate; the team's keys come from here) and,
    separately, on the clean NOISE (measure_floor's clean time). Pieces with a sample near the
    clip level are left out when the recording clips (clipping makes its own mirror).

    The mirror changes with frequency, and our messages sit within about +-2 MHz, so the MAIN
    keys (q_gain, iq_phase_deg, image_rejection_db) are measured near the centre
    (flaws_range_mhz: from past the DC offset to 5 MHz); the same over the whole band up to the
    filter's edge are the _wide keys (flaws_range_wide_mhz).

    Noise in the bursts: each burst piece also holds receiver noise, whose own mirror (much
    larger in our recordings: noise added after the I/Q split) would pull the result. Its share
    is measured on the clean noise and taken out (see _rho_of); noise_correction_share says how
    much that changed the near-centre value.

    Near-centre values count as measured (flaws_near_centre_measurable) only when: there are
    enough bursts to judge the error (>= MIN_GROUPS); at most half of the burst power in the
    range is noise; and the expected error (bootstrap over the bursts and the quiet stretches,
    near_centre_error_est = RMS distance / the mirror's size) is at most half the mirror, or the
    error itself is >= 45 dB below the signal. Otherwise the main keys are NaN (null in the file:
    use json_ready) and flaws_not_measurable_reason says why; nothing is filled in from
    elsewhere (the _wide and _noise values stay, under their own names).

    methods_agree: the bursts' and the noise's near-centre 95% intervals of q_gain and of
    iq_phase overlap; if they do not, part of the noise enters after the I/Q split and the noise
    does not show the receiver's mirror.

    Band edge: from the noise spectrum (measure_floor's, per frequency): filter_shape_db, the
    receiver's shape in 64 steps relative to its flat part (1-14 MHz), with filter_shape_mhz,
    and filter_edge_db, the drop at 20-25 MHz (positive = lower at the edge). Within +-1 MHz
    (filter_shape_dc_guard_mhz) the shape is filled in from its neighbours: the moving DC
    offset puts extra noise there, which is not the receiver's filter.

    Returns those keys, their 95% intervals (_ci, [low, high]), image_rejection_by_freq (per band
    of frequency: bursts and noise, each with its interval), burst_ms_used, noise_ms_used,
    clipped_share (share of burst pieces left out for clipping), near_centre_noise_share,
    flaws_source ("bursts" or None)."""
    iq = np.asarray(iq)
    n = len(iq)
    mask = np.asarray(mask, bool)[:n]
    rng = np.random.default_rng(seed)
    nan = float("nan")
    near_r, wide_r = flaw_ranges(fs)
    keys = ("q_gain", "iq_phase_deg", "image_rejection_db")
    out = {}
    for tag in ("", "_wide", "_noise", "_noise_wide"):
        for k in keys:
            out[k + tag] = nan
            out[k + tag + "_ci"] = None
    out.update({"flaws_range_mhz": [round(near_r[0], 2), round(near_r[1], 2)],
                "flaws_range_wide_mhz": [round(wide_r[0], 2), round(wide_r[1], 2)],
                "flaws_near_centre_measurable": False, "flaws_not_measurable_reason": None,
                "near_centre_error_est": nan, "near_centre_noise_share": nan,
                "noise_correction_share": nan, "methods_agree": None,
                "image_rejection_by_freq": [], "filter_edge_db": nan, "filter_shape_db": [],
                "filter_shape_mhz": [], "filter_shape_dc_guard_mhz": None, "burst_ms_used": 0.0, "noise_ms_used": 0.0,
                "clipped_share": 0.0, "flaws_source": None})

    # the two sets of pieces
    st, gr, n_all = burst_pieces(iq, mask) if n else (np.zeros(0, int), np.zeros(0, int), 0)
    bsum = _group_sums(iq, st, gr, fs) if len(st) >= MIN_PIECES else None
    if bsum is not None:
        out["burst_ms_used"] = round(len(st) * NFFT / fs * 1e3, 1)
        out["clipped_share"] = round(1 - len(st) / max(n_all, 1), 4)
    w = max(NFFT, int(round(FLOOR_WIN_US * 1e-6 * fs)))
    nst, nrun = clean_windows(n, mask, fs, band_mask, checked_mask, w) if n else ([], [])
    nst, nrun = np.asarray(nst, int), np.asarray(nrun, int)
    nsum = _group_sums(iq, nst, nrun, fs) if len(nst) >= MIN_PIECES else None
    out["noise_ms_used"] = round(len(nst) * NFFT / fs * 1e3, 1)
    some = bsum if bsum is not None else nsum
    reasons = []
    if some is not None:
        f = some[3]
        near = (f >= near_r[0]) & (f <= near_r[1])
        wide = (f >= wide_r[0]) & (f <= wide_r[1])
        bands = [(lo, hi) for lo, hi in zip(FLAW_BANDS_MHZ[:-1], FLAW_BANDS_MHZ[1:]) if lo < wide_r[1]]
        sels = [near, wide] + [(f >= lo) & (f < hi) for lo, hi in bands]
        total = lambda s: (s[0].sum(0), s[1].sum(0), s[2].sum())       # noqa: E731
        noise_tot = total(nsum) if nsum is not None else None
        res = {}                                         # tag -> (rho per sel, intervals source)
        if bsum is not None:
            rho, share, raw = _rho_of(*total(bsum), noise_tot, sels)
            res["b"] = rho
            res["b_share"] = share
            if share is not None:
                out["near_centre_noise_share"] = round(float(share[0]), 4)
                if rho[0] == rho[0] and abs(rho[0]) > 0:
                    out["noise_correction_share"] = round(float(abs(rho[0] - raw[0]) / abs(rho[0])), 4)
        if nsum is not None:
            res["n"] = [noise_tot[0][s].sum() / noise_tot[1][s].sum() for s in sels]
        # bootstrap: the bursts and the quiet stretches resampled independently
        boot = {}
        Gb = len(bsum[2]) if bsum is not None else 0
        Gn = len(nsum[2]) if nsum is not None else 0
        if Gn >= MIN_GROUPS:
            nb_ = _boot_sums(nsum, rng.integers(0, Gn, (FLAW_BOOT, Gn)))
            boot["n"] = [nb_[0][:, s].sum(-1) / nb_[1][:, s].sum(-1) for s in sels]
        else:
            nb_ = None
        if Gb >= MIN_GROUPS:
            bb = _boot_sums(bsum, rng.integers(0, Gb, (FLAW_BOOT, Gb)))
            boot["b"] = _rho_of(*bb, nb_ if nb_ is not None else noise_tot, sels)[0]
        # the values
        for src, tags in (("b", ("", "_wide")), ("n", ("_noise", "_noise_wide"))):
            if src not in res:
                continue
            for j, tag in enumerate(tags):
                r = res[src][j]
                if r != r:
                    continue
                for k, v in zip(keys, imbalance_from_rho(r)):
                    out[k + tag] = round(v, 5 if k == "q_gain" else 3)
                if src in boot:
                    vals = np.array([imbalance_from_rho(x) if x == x else (nan,) * 3 for x in boot[src][j]])
                    lo, hi = _ci(vals)
                    for i, k in enumerate(keys):
                        out[k + tag + "_ci"] = [round(float(lo[i]), 5), round(float(hi[i]), 5)]
        # are the near-centre values measured well enough?
        if bsum is None:
            reasons.append("no usable bursts")
        else:
            out["flaws_source"] = "bursts"
            reasons, rel = near_centre_verdict(Gb, out["near_centre_noise_share"], res["b"][0],
                                               boot["b"][0] if "b" in boot else None)
            out["near_centre_error_est"] = round(rel, 4) if np.isfinite(rel) else nan
        if reasons:
            for k in keys:
                out[k] = nan
                out[k + "_ci"] = None
            out["flaws_not_measurable_reason"] = "; ".join(reasons)
        else:
            out["flaws_near_centre_measurable"] = True
        bc, nc = out["q_gain_ci"], out["q_gain_noise_ci"]
        if bc is not None and nc is not None:
            out["methods_agree"] = bool(all(
                max(out[k + "_ci"][0], out[k + "_noise_ci"][0]) <= min(out[k + "_ci"][1], out[k + "_noise_ci"][1])
                for k in ("q_gain", "iq_phase_deg")))
        # per band of frequency
        rows = []
        for j, (lo, hi) in enumerate(bands):
            row = {"low_mhz": lo, "high_mhz": hi}
            for src, tag in (("b", "bursts"), ("n", "noise")):
                r = res[src][2 + j] if src in res else nan
                if src == "b" and res.get("b_share") is not None and res["b_share"][2 + j] > MAX_NOISE_SHARE:
                    r = nan                                  # mostly noise in this band: not measured
                row[f"image_rejection_db_{tag}"] = (round(float(-20 * np.log10(max(abs(r), 1e-12))), 2)
                                                    if r == r else None)
                c = None
                if src in boot and r == r:
                    v = np.asarray(boot[src][2 + j])
                    v = v[np.isfinite(v)]
                    if len(v):
                        lo_, hi_ = _ci(-20 * np.log10(np.maximum(np.abs(v), 1e-12)))
                        c = [round(float(lo_), 2), round(float(hi_), 2)]
                row[f"image_rejection_db_{tag}_ci"] = c
            rows.append(row)
        out["image_rejection_by_freq"] = rows
    else:
        out["flaws_not_measurable_reason"] = "no usable bursts"
    # band edge, from the noise spectrum
    if n:
        _, psd, f = _floor_core(iq, mask, band_mask, fs, checked_mask)
        if psd is not None:
            flat = (np.abs(f) >= DENSITY_MHZ[0]) & (np.abs(f) <= DENSITY_MHZ[1])
            ref = psd[flat].mean()
            per = NFFT // SHAPE_BINS
            # the centre (|f| < SHAPE_DC_GUARD_MHZ) holds what is left of the DC offset where it
            # moves within a quiet stretch (only its average per stretch is taken out): extra
            # noise at 0 Hz, not a gain of the receiver. The shape there is filled in from the
            # neighbours (straight line in dB), so a message near the centre is not given a
            # fake bump (seen: up to +2 dB in our recordings).
            shape = psd.copy()
            guard = np.abs(f) < SHAPE_DC_GUARD_MHZ
            if guard.any() and (~guard).sum() >= 2:
                shape[guard] = 10 ** (np.interp(f[guard], f[~guard], 10 * np.log10(psd[~guard])) / 10)
            out["filter_shape_db"] = [round(float(v), 2) for v in
                                      10 * np.log10(shape.reshape(SHAPE_BINS, per).mean(axis=1) / ref)]
            out["filter_shape_dc_guard_mhz"] = SHAPE_DC_GUARD_MHZ
            out["filter_shape_mhz"] = [round(float(v), 3) for v in f.reshape(SHAPE_BINS, per).mean(axis=1)]
            edge = (np.abs(f) >= EDGE_MHZ_RANGE[0]) & (np.abs(f) <= EDGE_MHZ_RANGE[1])
            if edge.any():
                out["filter_edge_db"] = round(float(-10 * np.log10(psd[edge].mean() / ref)), 2)
    return out


# ---------------------------------------------------------------------------
# Phase B, layer B6 (owner: Member 1): burst statistics of other radios
# ---------------------------------------------------------------------------
# Other radios (Wi-Fi, Bluetooth) send short bursts at changing frequencies (Bluetooth hops in
# 1 MHz steps; Wi-Fi fills about 17-20 MHz), so they are found as connected spots in a
# time x frequency picture of the quiet time, not as fixed bands (find_band).
BURST_NFFT = 256           # fine picture: 4.3 us x 0.23 MHz at 60 MS/s
BURST_T_AVG = 4            # coarse cells average 4 frames x 4 fine bins (17 us x 0.94 MHz) for a
BURST_F_AVG = 4            # steady value, every 2 fine bins (cells overlap by half: a 1 MHz
BURST_F_STEP = 2           # Bluetooth hop always fills one cell); edges are then sharpened finely
BURST_EDGE_MHZ = 27.0      # judged up to the receiver filter's edge ...
BURST_DC_MHZ = 0.5         # ... but not within this of 0 Hz: the receiver's DC offset wanders (as
#                            find_band and the filter shape, 0 Hz is never judged); a burst across
#                            0 Hz is still found whole (its sides are joined, the gap bridged)
BURST_SEED_FA = 1e-7       # a burst needs a cell this unlikely in pure noise (false-alarm chance)
BURST_GROW_FA = 1e-3       # ... and grows over its neighbours this unlikely in pure noise
BURST_MIN_CELLS = 2        # ... with at least this many cells
BURST_MIN_US = 20.0        # once its edges are placed: at least this long (the shortest
#                            real ones, Wi-Fi acknowledgements, last about 30 us) ...
BURST_MIN_LEVEL_DB = 2.0   # ... and at least this far over the noise (a noise blip that passed the
#                            cell thresholds measures near 0 dB once its edges are placed)
BURST_JOIN_CELLS = 2       # pieces of one burst at the same frequencies up to this many coarse
#                            cells apart (34 us) are one burst (a weak narrow burst flickers)
BURST_NOISE_PCT = 20.0     # the noise level per fine frequency: this percentile of the quiet
#                            cells (4 frames averaged), corrected for its known bias (calibrated
#                            on noise); measured twice, the second time without the bursts found
BURST_NOISE_SMOOTH = 9     # ... then a running median over this many fine frequencies (2 MHz)
BURST_HALF = 0.5           # edges: where the burst's power falls to half its typical value
BURST_REACH_MHZ = 6.0      # the frequency edges are looked for up to this far past the coarse cells
BURST_T_SMOOTH = 5         # time edges: the run is followed on a running mean of this many frames
BURST_REACH_FRAMES = 32    # ... and the time edges this many fine frames (137 us), or the burst's
#                            own length, past them
BURST_F_BRIDGE = 3         # ... bridging up to this many fine bins below half inside a burst (a short
#                            burst's spectrum wobbles; Wi-Fi has an empty centre carrier)
BURST_TOGETHER_US = 30.0   # pieces of one weak wide burst start and end within this of each other ...
BURST_GAP_MHZ = 2.0        # ... with at most this much between them in frequency
BURST_CHUNK = 16384        # fine frames per FFT batch (memory)
NARROW_MHZ, WIDE_MHZ = 3.0, 10.0   # summary: narrow (Bluetooth-like) / wide (Wi-Fi-like) bursts
_BURST_CAL = {}


def _burst_frames(iq, f0, f1, nfft):
    """Power |X|^2 of Hann-windowed fine frames f0..f1 (frequencies in fftshift order)."""
    x = np.asarray(iq[f0 * nfft:f1 * nfft]).reshape(-1, nfft)
    X = np.fft.fft(x * np.hanning(nfft).astype(np.float32), axis=1)
    return np.fft.fftshift((X.real ** 2 + X.imag ** 2).astype(np.float32), axes=1)


def _time_avg(p):
    """Fine frames -> mean of BURST_T_AVG frames (fine frequencies kept)."""
    t = p.shape[0] // BURST_T_AVG
    return p[:t * BURST_T_AVG].reshape(t, BURST_T_AVG, -1).mean(axis=1)


def _coarse_bins(nfft):
    """(first fine bin of each coarse cell): cells of BURST_F_AVG fine bins every BURST_F_STEP."""
    return np.arange(0, nfft - BURST_F_AVG + 1, BURST_F_STEP)


def _to_coarse(g):
    """Time-averaged fine cells -> overlapping coarse cells (mean over BURST_F_AVG fine bins)."""
    c = np.cumsum(np.concatenate([np.zeros((g.shape[0], 1), g.dtype), g], axis=1), axis=1)
    b = _coarse_bins(g.shape[1])
    return ((c[:, b + BURST_F_AVG] - c[:, b]) / BURST_F_AVG).astype(np.float32)


def _burst_calibration(nfft):
    """From seeded white noise (about 2 million coarse cells): the seed / grow thresholds of a
    coarse cell of pure noise relative to the noise's mean, and the noise percentile's bias on
    fine cells. The cells' tail is heavier than a gamma law of their measured spread (the Hann
    window ties neighbouring bins), so the seed threshold comes from a gamma law whose shape is
    fitted to the measured 1-in-100,000 point, then taken out to BURST_SEED_FA."""
    if nfft in _BURST_CAL:
        return _BURST_CAL[nfft]
    from scipy.optimize import brentq
    from scipy.stats import gamma
    rng = np.random.default_rng(12345)
    n = nfft * BURST_T_AVG * 16384
    x = ((rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(2)).astype(np.complex64)
    g = _time_avg(_burst_frames(x, 0, n // nfft, nfft))[:, 4:-4]           # away from the very edges
    r = (_to_coarse(g) / g.mean()).ravel()
    q5 = float(np.quantile(r, 1 - 1e-5))
    k_tail = float(brentq(lambda k: gamma.isf(1e-5, k, scale=1.0 / k) - q5, 0.5, 200.0))
    gf = g / g.mean()
    cal = {"k_spread": float(1.0 / r.var()), "k_tail": k_tail,
           "pct_bias": float(np.mean(gf) / np.percentile(gf, BURST_NOISE_PCT)),
           "seed": float(gamma.isf(BURST_SEED_FA, k_tail, scale=1.0 / k_tail)),
           "grow": float(np.quantile(r, 1 - BURST_GROW_FA))}
    _BURST_CAL[nfft] = cal
    return cal


def _picture(iq, mask, fs):
    """The time-averaged fine picture of a recording and which of its cells are quiet."""
    nfft = BURST_NFFT
    iq = np.asarray(iq)
    nfr = len(iq) // nfft
    act = np.asarray(mask[:nfr * nfft], bool).reshape(nfr, nfft).any(axis=1)     # frame not quiet
    tc = nfr // BURST_T_AVG
    cq = ~act[:tc * BURST_T_AVG].reshape(tc, BURST_T_AVG).any(axis=1)             # cell quiet
    g = np.zeros((tc, nfft), np.float32)
    for f0 in range(0, tc * BURST_T_AVG, BURST_CHUNK):
        f1 = min(f0 + BURST_CHUNK, tc * BURST_T_AVG)
        g[f0 // BURST_T_AVG:f1 // BURST_T_AVG] = _time_avg(_burst_frames(iq, f0, f1, nfft))
    return g, cq, act, nfr


def _noise_from(g, use, cal):
    """Noise per fine frequency from the cells `use` (bool, cells x fine bins)."""
    from scipy.signal import medfilt
    v = np.where(use, g, np.nan)
    with np.errstate(all="ignore"):
        q = np.nanpercentile(v, BURST_NOISE_PCT, axis=0) * cal["pct_bias"]
    if np.any(~np.isfinite(q)):                      # a frequency never quiet: its neighbours'
        ok = np.isfinite(q)
        q = np.interp(np.arange(len(q)), np.flatnonzero(ok), q[ok]) if ok.any() else np.ones(len(q))
    return medfilt(q, BURST_NOISE_SMOOTH)


def _join_pieces(lab, nlab):
    """Join pieces of one burst: pieces up to BURST_JOIN_CELLS apart in time whose frequency
    ranges overlap by at least half of the narrower one and whose centres are at most a cell (or
    a quarter of the width) apart (a weak burst flickers). Pieces of different radios next to
    each other (a Bluetooth hop at a Wi-Fi burst's edge, Wi-Fi on another channel) stay apart.
    Returns (labels renumbered 1..n, n)."""
    from scipy import ndimage
    if nlab == 0:
        return lab, 0
    sl = ndimage.find_objects(lab)
    t0 = np.array([s[0].start for s in sl])
    t1 = np.array([s[0].stop for s in sl])
    f0 = np.array([s[1].start for s in sl])
    f1 = np.array([s[1].stop for s in sl])
    parent = np.arange(nlab)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = np.argsort(t0, kind="stable")
    active = []                                     # pieces whose end is still near
    for i in order:
        active = [j for j in active if t1[j] + BURST_JOIN_CELLS >= t0[i]]
        for j in active:
            ov = min(f1[i], f1[j]) - max(f0[i], f0[j])
            narrow = min(f1[i] - f0[i], f1[j] - f0[j])
            shift = abs((f0[i] + f1[i]) - (f0[j] + f1[j])) / 2           # centres apart, cells
            if t0[i] >= t1[j] and ov >= 0.5 * narrow and shift <= max(1.0, 0.25 * narrow):
                parent[root(i)] = root(j)
        active.append(i)
    roots = np.array([root(i) for i in range(nlab)])
    _, new = np.unique(roots, return_inverse=True)
    m = np.concatenate(([0], new + 1))
    return m[lab], int(new.max() + 1)


def _first_run(above, start, step, need=2):
    """From index `start`, walk by `step` while the run of True holds (gaps shorter than `need`
    bridged); return the last index still inside the run."""
    i, last, miss = start, start, 0
    while 0 <= i < len(above):
        if above[i]:
            last, miss = i, 0
        else:
            miss += 1
            if miss >= need:
                break
        i += step
    return last


def burst_noise_level(iq, mask, fs):
    """The noise level per fine frequency of a recording's quiet time, in burst_statistics' own
    units (give it as `noise` to measure another recording of the SAME receiver settings against
    it, e.g. a busy WIFI recording against its CLEAN twin)."""
    g, cq, _, _ = _picture(iq, mask, fs)
    return _noise_from(g, np.broadcast_to(cq[:, None], g.shape), _burst_calibration(BURST_NFFT))


def _detect(g, cq, nf, judged_c, cal):
    """Coarse cells -> labelled bursts (joined pieces), and which labels hold a seed."""
    from scipy import ndimage
    c = _to_coarse(g)
    nc = _to_coarse(nf[None, :])[0]
    r = c / nc[None, :]
    r[~cq] = 0.0
    r[:, ~judged_c] = 0.0
    grow, seed = r > cal["grow"], r > cal["seed"]
    lab, nlab = _join_pieces(*ndimage.label(grow))
    if nlab == 0:
        return lab, np.zeros(0, int)
    idx = np.arange(1, nlab + 1)
    n_seed = ndimage.sum(seed, lab, idx)
    size = ndimage.sum(grow, lab, idx)
    return lab, idx[(n_seed >= 1) & (size >= BURST_MIN_CELLS)]


def burst_statistics(iq, mask, fs, noise=None, bands=None):
    """Per recording, the other radios' bursts in the quiet time (Wi-Fi / Bluetooth): a table of
    start, duration, centre frequency, bandwidth and power over the floor, plus summary values
    (rate, duty cycle). Used to validate B6 against held-out BLUE / WIFI / BOTH recordings.

    Method (constants BURST_*): a time x frequency picture of the whole recording (Hann-windowed
    256-sample pieces, 4.3 us x 0.23 MHz), averaged into coarse cells of 4 pieces x 4 bins that
    overlap by half in frequency; only the quiet time is judged (`mask` off for the whole cell:
    the drone's own transmissions are left out), up to +-27 MHz but not within 0.5 MHz of 0 Hz
    (the receiver's DC offset wanders there; a burst across 0 Hz is still found whole). The noise
    level per frequency comes from the quiet cells themselves (a low percentile, corrected for its bias, smoothed over
    2 MHz; measured again without the bursts first found), or from `noise` (burst_noise_level of
    another recording) when given. A burst is a connected group of cells above the grow threshold
    holding a cell above the seed threshold (both set for a fixed false-alarm chance in pure
    noise); pieces at the same frequencies a few cells apart are joined. Its edges are then
    placed on the fine picture: in time where its band's power falls half way (in dB) to the
    noise, in frequency where its average spectrum falls to half its typical value.

    Returns (table, summary). table: one dict per burst, in time order: start_s, end_s,
    duration_us, low_mhz, high_mhz, centre_mhz, bandwidth_mhz, level_db (power per Hz over the
    noise's, inside the burst), power_over_floor_db (the burst's power over the receiver noise of
    the whole span: the meaning of msg_snr_db), touches_activity (next to the drone's own
    transmission: its length may be cut), at_edge (at the recording's start / end or the judged
    span's edge). summary: quiet_s, activity_share, n_bursts, rate_per_s, duty_cycle (share of the
    quiet time with any burst), occupancy (share of quiet time x judged span inside bursts),
    10/50/90th percentiles of duration, bandwidth, level and power over the floor, shares narrow
    (< 3 MHz) and wide (> 10 MHz), a histogram of centre frequencies (5 MHz bins), the
    calibration and the noise source.

    `bands`: the recording's own band times (realism.overlap.BandTimes, from find_band). Each
    burst is then labelled in_known_band: True when it shares time and frequency with one of
    the recording's bands (in CLEAN recordings, the drone's own weak signal in the quiet time),
    False when it does not, None when that cannot be known (outside find_band's checked time);
    and the summary holds the same values for the bursts outside known bands
    (`outside_known_bands`). The bursts are labelled, not removed: in a WIFI recording
    find_band may report a Wi-Fi channel itself as a band."""
    nfft = BURST_NFFT
    cal = _burst_calibration(nfft)
    g, cq, act, nfr = _picture(iq, mask, fs)
    tc = len(cq)
    f_fine = np.fft.fftshift(np.fft.fftfreq(nfft, 1 / fs)) / 1e6
    cb = _coarse_bins(nfft)
    f_c = (f_fine[cb] + f_fine[cb + BURST_F_AVG - 1]) / 2
    span_c = np.abs(f_c) <= BURST_EDGE_MHZ
    dc_f = np.abs(f_fine) < BURST_DC_MHZ
    dc_c = np.array([dc_f[b:b + BURST_F_AVG].any() for b in cb])
    judged_c = span_c & ~dc_c
    judged_f = (np.abs(f_fine) <= BURST_EDGE_MHZ) & ~dc_f
    summary = {"quiet_s": float(cq.sum() * BURST_T_AVG * nfft / fs), "activity_share": float(act.mean()),
               "calibration": dict(cal), "noise_source": "given" if noise is not None else "recording"}
    if cq.sum() == 0:
        summary.update(_burst_summary([], 0.0, cq, judged_f, None))
        return [], summary
    quiet = np.broadcast_to(cq[:, None], g.shape)
    if noise is not None:
        nf = np.asarray(noise, float)
        lab, keep = _detect(g, cq, nf, judged_c, cal)
    else:
        nf = _noise_from(g, quiet, cal)
        lab, keep = _detect(g, cq, nf, judged_c, cal)
        if keep.size:                                 # again, without the bursts just found
            busy = _fine_cells(lab, keep, nfft)
            nf = _noise_from(g, quiet & ~busy, cal)
            lab, keep = _detect(g, cq, nf, judged_c, cal)
    from scipy import ndimage
    slices = ndimage.find_objects(lab)
    floor_total = float(nf.sum())                     # the receiver noise of the whole span
    table = []
    for k in keep:
        ts, csl = slices[k - 1]
        fsl = slice(int(cb[csl.start]), int(cb[csl.stop - 1] + BURST_F_AVG))   # fine bins
        b = _sharpen_burst(iq, ts, fsl, act, nf, f_fine, nfr, fs, dc_f)
        if b is None:
            continue
        b["touches_activity"] = bool((ts.start > 0 and not cq[ts.start - 1])
                                     or (ts.stop < tc and not cq[ts.stop]))
        b["at_edge"] = bool(ts.start == 0 or ts.stop >= tc or not span_c[max(csl.start - 1, 0)]
                            or not span_c[min(csl.stop, len(span_c) - 1)])
        b["power_over_floor_db"] = float(10 * np.log10(max(b.pop("_power"), 1e-30) / floor_total))
        table.append(b)
    table = _merge_wide(table, iq, act, nf, f_fine, nfr, fs, floor_total, dc_f)
    table = _merge_duplicates(table)
    table = [b for b in table if b["duration_us"] >= BURST_MIN_US and b["level_db"] >= BURST_MIN_LEVEL_DB]
    for b in table:
        b["in_known_band"] = (None if bands is None else
                              bands.overlap(int(b["start_s"] * fs), int(b["end_s"] * fs), b["low_mhz"], b["high_mhz"]))
    in_burst = _fine_cells(lab, keep, nfft)
    summary.update(_burst_summary(table, summary["quiet_s"], cq, judged_f, in_burst))
    summary["bands_given"] = bands is not None
    if bands is not None:
        lab_ = [b["in_known_band"] for b in table]
        summary["n_in_known_band"] = sum(v is True for v in lab_)
        summary["n_band_unknown"] = sum(v is None for v in lab_)
        outside = [b for b in table if b["in_known_band"] is False]
        summary["outside_known_bands"] = _burst_summary(outside, summary["quiet_s"], cq, judged_f, None)
    return table, summary


def _merge_duplicates(table):
    """Two pieces of one burst become one: overlapping in time at the same frequencies (each grown
    to the burst's full length when its edges were placed; the longer keeps its frequency
    values), or a piece lying inside a wider burst's band for most of its time (a weak wide
    burst's fragment; the wider keeps its values). The times are joined."""
    table = sorted(table, key=lambda d: d["start_s"])
    out = []
    for b in table:
        for a in out[::-1]:
            if a["end_s"] <= b["start_s"]:
                continue
            ov = min(a["high_mhz"], b["high_mhz"]) - max(a["low_mhz"], b["low_mhz"])
            narrow = min(a["bandwidth_mhz"], b["bandwidth_mhz"])
            t_ov = min(a["end_s"], b["end_s"]) - max(a["start_s"], b["start_s"])
            short = min(a["end_s"] - a["start_s"], b["end_s"] - b["start_s"])
            same = ov >= 0.5 * narrow and abs(a["centre_mhz"] - b["centre_mhz"]) <= max(0.5, 0.25 * narrow)
            inside = ov >= 0.8 * narrow and t_ov >= 0.5 * short     # a piece of a wider, longer burst
            if same or inside:
                keep = (a if a["duration_us"] >= b["duration_us"] else b) if same else \
                    (a if a["bandwidth_mhz"] >= b["bandwidth_mhz"] else b)
                merged = dict(keep, start_s=min(a["start_s"], b["start_s"]), end_s=max(a["end_s"], b["end_s"]),
                              touches_activity=a["touches_activity"] or b["touches_activity"],
                              at_edge=a["at_edge"] or b["at_edge"])
                merged["duration_us"] = (merged["end_s"] - merged["start_s"]) * 1e6
                a.clear()
                a.update(merged)
                break
        else:
            out.append(b)
    return out


def _merge_wide(table, iq, act, nf, f_fine, nfr, fs, floor_total, dc_f):
    """Pieces of one weak wide burst (Wi-Fi a few dB over the noise breaks into side-by-side
    pieces): pieces that start and end together (within BURST_TOGETHER_US) with at most
    BURST_GAP_MHZ between them become one, its edges placed again over their joint band."""
    nfft = BURST_NFFT
    df = float(f_fine[1] - f_fine[0])
    changed = True
    while changed:
        changed = False
        table.sort(key=lambda d: d["low_mhz"])
        for i in range(len(table)):
            for j in range(i + 1, len(table)):
                a, b = table[i], table[j]
                if b["low_mhz"] - a["high_mhz"] > BURST_GAP_MHZ:
                    break
                if (abs(a["start_s"] - b["start_s"]) * 1e6 > BURST_TOGETHER_US
                        or abs(a["end_s"] - b["end_s"]) * 1e6 > BURST_TOGETHER_US):
                    continue
                t0 = int(min(a["start_s"], b["start_s"]) * fs) // nfft
                t1 = int(np.ceil(max(a["end_s"], b["end_s"]) * fs / nfft))
                lo = int(np.searchsorted(f_fine, min(a["low_mhz"], b["low_mhz"]) - df / 2))
                hi = int(np.searchsorted(f_fine, max(a["high_mhz"], b["high_mhz"]) + df / 2))
                m = _sharpen_burst(iq, slice(t0 // BURST_T_AVG, -(-t1 // BURST_T_AVG)), slice(lo, hi),
                                   act, nf, f_fine, nfr, fs, dc_f)
                if m is None:
                    continue
                m["touches_activity"] = a["touches_activity"] or b["touches_activity"]
                m["at_edge"] = a["at_edge"] or b["at_edge"]
                m["power_over_floor_db"] = float(10 * np.log10(max(m.pop("_power"), 1e-30) / floor_total))
                table[i] = m
                del table[j]
                changed = True
                break
            if changed:
                break
    return sorted(table, key=lambda d: d["start_s"])


def _fine_cells(lab, keep, nfft):
    """Which (time cell, fine bin) the kept bursts cover."""
    out = np.zeros((lab.shape[0], nfft), bool)
    kept = np.isin(lab, keep)
    for j, b in enumerate(_coarse_bins(nfft)):
        out[:, b:b + BURST_F_AVG] |= kept[:, j:j + 1]
    return out


def _time_edges(p, b0, b1, nf, core, mid, quiet, dc_f):
    """First and last frame of a burst in band b0..b1 of the fine frames p (or None).

    The band's power per frame over its noise. The burst itself is noise-like (its power per frame
    wobbles), so its run is followed on a running mean of BURST_T_SMOOTH frames against a threshold
    half way (in dB) between the noise and the burst; each end is then placed as a change point:
    the frame that best splits the frames around it into "noise" and "burst" (the sum of the
    frames' excess over that threshold is largest from there on)."""
    use = ~dc_f[b0:b1]                                       # the 0 Hz bins never count
    if not use.any():
        return None
    nb = float(nf[b0:b1][use].sum())
    band = p[:, b0:b1][:, use].sum(axis=1) - nb
    level = float(np.median(band[core]))
    if not level > 0:
        return None
    thr = float(np.sqrt(nb * (level + nb)) - nb)
    smooth = np.convolve(band, np.ones(BURST_T_SMOOTH) / BURST_T_SMOOTH, mode="same")
    above = (smooth > thr) & quiet
    if not above[mid]:
        cand = np.flatnonzero(above[core]) + core.start
        if cand.size == 0:
            return None
        mid = int(cand[np.argmin(np.abs(cand - mid))])
    s = _first_run(above, mid, -1, need=3)
    e = _first_run(above, mid, +1, need=3)
    h = BURST_T_SMOOTH + 1
    x = np.where(quiet, band - thr, -level)                  # a frame of drone activity is never "burst"
    a0, a1 = max(0, s - h), min(len(band), s + h + 1)
    cs = np.cumsum(x[a0:a1][::-1])[::-1]                      # sum from each frame to a1
    s = a0 + int(np.argmax(cs))
    c0, c1 = max(0, e - h), min(len(band), e + h + 1)
    ce = np.cumsum(x[c0:c1])                                  # sum from c0 to each frame
    e = c0 + int(np.argmax(ce))
    return (s, e) if e >= s else None


def _sharpen_burst(iq, ts, fsl, act, nf, f_fine, nfr, fs, dc_f):
    """Fine edges, level and power of one coarse component: time edges on the component's band,
    then the frequency edges, then the time edges again on the burst's own (tighter) band."""
    nfft = BURST_NFFT
    b0, b1 = fsl.start, fsl.stop                                            # fine bins
    t0, t1 = ts.start * BURST_T_AVG, ts.stop * BURST_T_AVG                  # fine frames
    reach = max(BURST_REACH_FRAMES, t1 - t0)                                # a weak burst's ends
    w0, w1 = max(0, t0 - reach), min(nfr, t1 + reach)                        # may lie past its cells
    p = _burst_frames(iq, w0, w1, nfft)
    core = slice(t0 - w0, t1 - w0)
    quiet = ~act[w0:w1]
    mid = (t0 + t1) // 2 - w0
    se = _time_edges(p, b0, b1, nf, core, mid, quiet, dc_f)
    if se is None:
        return None
    s, e = se
    fr = _freq_edges(p, s, e, b0, b1, nf, f_fine, fs, dc_f)
    if fr is None:
        return None
    lo_b, hi_b = fr["_bins"]
    se2 = _time_edges(p, lo_b, hi_b + 1, nf, slice(s, e + 1), (s + e) // 2, quiet, dc_f)
    if se2 is not None and se2[1] - se2[0] >= 2:
        s, e = se2
        fr2 = _freq_edges(p, s, e, b0, b1, nf, f_fine, fs, dc_f)
        fr = fr2 if fr2 is not None else fr
    fr.pop("_bins")
    return {"start_s": (w0 + s) * nfft / fs, "end_s": (w0 + e + 1) * nfft / fs,
            "duration_us": (e - s + 1) * nfft / fs * 1e6, **fr}


def _freq_edges(p, s, e, b0, b1, nf, f_fine, fs, dc_f):
    """Frequency edges, level and power of a burst over frames s..e of p (or None). The 0 Hz
    bins (dc_f) are filled in from their neighbours on each side (a straight line), so a burst
    across 0 Hz keeps one plateau and the DC offset's own wandering never shapes an edge."""
    nfft = BURST_NFFT
    # frequency: the burst's average spectrum over its own frames, over the noise, smoothed over
    # 3 fine bins (steady even for a short burst); the plateau = the typical value of the upper
    # half of the bins the coarse cells found; the edges = where it falls to half the plateau
    inner = slice(s + 1, e) if e - s >= 3 else slice(s, e + 1)     # frames fully inside the burst
    spec = p[inner].mean(axis=0) - nf
    if dc_f.any():
        idx = np.arange(nfft)
        spec = spec.copy()
        spec[dc_f] = np.interp(idx[dc_f], idx[~dc_f], spec[~dc_f])
    sm = np.convolve(spec, np.ones(3) / 3, mode="same")
    reach = BURST_REACH_MHZ / (fs / nfft / 1e6)                    # the edges may lie beyond the
    lo_i, hi_i = max(0, b0 - int(reach)), min(nfft, b1 + int(reach))   # coarse cells (short bursts)
    seg = sm[lo_i:hi_i]
    raw = spec[lo_i:hi_i]
    inside = np.sort(sm[b0:b1])[(b1 - b0) // 2:]
    plateau = float(np.median(inside))
    if not plateau > 0:
        return None
    half = BURST_HALF * plateau
    on = seg > half
    pk = int(b0 - lo_i + np.argmax(sm[b0:b1]))
    lo = _first_run(on, pk, -1, need=BURST_F_BRIDGE + 1)
    hi = _first_run(on, pk, +1, need=BURST_F_BRIDGE + 1)
    df = float(f_fine[1] - f_fine[0])

    def cross(i_in, i_out):                     # where the spectrum crosses `half` between two bins
        if not 0 <= i_out < len(seg):
            return float(i_in)
        a, b = raw[i_in], raw[i_out]
        return i_in + (i_out - i_in) * float(np.clip((a - half) / (a - b), 0, 1)) if a != b else float(i_in)

    lo_x = cross(lo, lo - 1)                    # crossing positions, in bins from lo_i
    hi_x = cross(hi, hi + 1)
    low = float(f_fine[lo_i] + lo_x * df)
    high = float(f_fine[lo_i] + hi_x * df)
    width_bins = max(hi_x - lo_x, 1.0)
    # power: the burst's bins plus two on each side (the Hann window spreads a little)
    a0, a1 = max(0, lo_i + lo - 2), min(nfft, lo_i + hi + 3)
    power = float(spec[a0:a1].sum())
    noise_bin = float(nf[lo_i + lo:lo_i + hi + 1].mean())
    return {"low_mhz": low, "high_mhz": high, "centre_mhz": (low + high) / 2, "bandwidth_mhz": high - low,
            "level_db": float(10 * np.log10(max(power / width_bins, 1e-30) / noise_bin)),
            "_power": power, "_bins": (lo_i + lo, lo_i + hi)}


def _union_s(table):
    """Seconds covered by at least one burst."""
    tot, end = 0.0, -np.inf
    for d in sorted(table, key=lambda d: d["start_s"]):
        s0, s1 = d["start_s"], d["end_s"]
        if s1 > end:
            tot += s1 - max(s0, end)
            end = s1
    return tot


def _burst_summary(table, quiet_s, cq, judged, in_burst):
    def pct(key):
        v = np.array([d[key] for d in table], float)
        return [float(x) for x in np.percentile(v, [10, 50, 90])] if v.size else None

    bw = np.array([d["bandwidth_mhz"] for d in table], float)
    out = {"n_bursts": len(table),
           "rate_per_s": len(table) / quiet_s if quiet_s > 0 else None,
           "duty_cycle": _union_s(table) / quiet_s if quiet_s > 0 else None,
           "occupancy": float(in_burst[cq][:, judged].mean()) if in_burst is not None else None,
           "duration_us_p10_50_90": pct("duration_us"), "bandwidth_mhz_p10_50_90": pct("bandwidth_mhz"),
           "level_db_p10_50_90": pct("level_db"), "power_over_floor_db_p10_50_90": pct("power_over_floor_db"),
           "share_narrow": float(np.mean(bw < NARROW_MHZ)) if bw.size else None,
           "share_wide": float(np.mean(bw > WIDE_MHZ)) if bw.size else None}
    edges = np.arange(-27.5, 27.6, 5.0)
    cen = np.array([d["centre_mhz"] for d in table], float)
    out["centre_hist_edges_mhz"] = [float(e) for e in edges]
    out["centre_hist"] = [int(c) for c in np.histogram(cen, edges)[0]]
    return out


# B3 support: the drone's own bursts, one by one (Member 1, for Member 2's fading check)
OWN_TRIM_MS = 0.1         # the activity mask (conditioning.activity_mask, a 0.2 ms box) reaches up to
                          # half its box past a burst's real edges: the power is taken this far inside
OWN_MIN_CORE = NFFT       # a core shorter than this many samples: the whole run is used and the burst
                          # flagged (its level then reads low by the noise taken in at the edges)


def own_burst_levels(iq, mask, fs, floor_power):
    """The drone's own bursts (runs of its activity mask), each with its power over the receiver
    noise floor, in time order: what the drone's transmissions look like burst after burst.

    level_db = (burst power - floor) / floor in dB, the meaning of msg_snr_db (the floor is A0's
    floor_power, the noise over the full band with the DC offset, on the same scale as iq). The
    power is the mean |iq|^2 over the burst's core: OWN_TRIM_MS left out at each end, because the
    activity mask is smoothed and reaches past the real edges (whole runs would read short bursts
    low). Reported, not judged: from one burst to the next the level changes with fading, but also
    with the drone's own power changes and anything else inside the mask.

    Returns a list of dicts, one per burst in time order:
      start_s, end_s, duration_us   the mask run
      core_us                       the part the power is taken over
      level_db                      power over the floor (dB); None when not above the floor
      gap_before_ms                 time since the previous burst ended (None for the first)
      trimmed                       False: the run is too short for the trim (whole run used,
                                    level biased low); leave such bursts out of jump statistics
      at_edge                       the run touches the start or end of the recording (cut)"""
    iq = np.asarray(iq)
    if iq.ndim != 1 or not len(iq):
        raise ValueError("iq must be a non-empty one-dimensional array")
    m = np.asarray(mask, bool)
    if m.shape != iq.shape:
        raise ValueError("mask must have the same length as iq")
    if not fs > 0 or not (floor_power is not None and np.isfinite(floor_power) and floor_power > 0):
        raise ValueError("fs and floor_power must be positive")
    n = len(iq)
    trim = int(round(OWN_TRIM_MS * 1e-3 * fs))
    out, prev_end = [], None
    for a, b in _runs(m):
        trimmed = (b - a) - 2 * trim >= OWN_MIN_CORE
        s, e = (a + trim, b - trim) if trimmed else (a, b)
        x = iq[s:e].astype(np.complex128)
        p = float(np.mean(x.real ** 2 + x.imag ** 2))
        out.append({"start_s": a / fs, "end_s": b / fs, "duration_us": (b - a) / fs * 1e6,
                    "core_us": (e - s) / fs * 1e6,
                    "level_db": float(10 * np.log10((p - floor_power) / floor_power)) if p > floor_power else None,
                    "gap_before_ms": None if prev_end is None else (a - prev_end) / fs * 1e3,
                    "trimmed": bool(trimmed), "at_edge": bool(a == 0 or b == n)})
        prev_end = b
    return out


def own_burst_summary(bursts):
    """Counts and burst-to-burst jumps of own_burst_levels' list. The jumps use consecutive bursts
    that are both trimmed, not at the edge and above the floor (a burst left out breaks the chain:
    no jump across it)."""
    ok = [b["trimmed"] and not b["at_edge"] and b["level_db"] is not None for b in bursts]
    lv = np.array([b["level_db"] if k else np.nan for b, k in zip(bursts, ok)], float)
    d = np.diff(lv)
    d = d[np.isfinite(d)]
    good = lv[np.isfinite(lv)]

    def q(v, p):
        return float(np.percentile(v, p)) if len(v) else None
    return {"n_bursts": len(bursts), "n_used": int(np.isfinite(lv).sum()),
            "n_not_trimmed": int(sum(not b["trimmed"] for b in bursts)),
            "n_at_edge": int(sum(b["at_edge"] for b in bursts)),
            "n_below_floor": int(sum(b["level_db"] is None for b in bursts)),
            "level_db_p10": q(good, 10), "level_db_p50": q(good, 50), "level_db_p90": q(good, 90),
            "n_jumps": int(len(d)), "jump_abs_db_p50": q(np.abs(d), 50), "jump_abs_db_p90": q(np.abs(d), 90),
            "jump_db_std": float(np.std(d)) if len(d) > 1 else None}

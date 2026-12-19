"""Measuring the recordings (Member 1): find_band, V1 known-truth checks.

Pass rules (written before running, docs/validation/README.md):
  - edges within +-0.5 MHz of the band that was added
  - band_on_frac within +-0.05 of the true share of the checked time
  - at >= 6 dB: >= 95% of the judged blocks right (a block is truly on when the band is on
    for more than half of it)
  - band_db within +-0.5 dB of the true on/off power rise, 10*log10(1 + 10**(level/10))
  - no band found in plain noise or with only other radios' hopping packets
  - short weak bursts (3 dB on/off rise, 0.05-0.1 ms, like MAV's band): found, on-time within
    0.05, >= 90% of the moments right
  - timing_reliable never true where fewer than 95% of the moments are right
"""
import numpy as np
import pytest

from swarmrf.noise_model import quiet_segments, remove_band_signals
from swarmrf.realism import testsignals as ts
from swarmrf.realism.measure import _settings, find_band

FS = 60e6
N = int(0.12 * FS)            # 120 ms: about 2000 blocks, 1400 of them in quiet time


def _signal(seed=1, bands=(), hop=None):
    """Fake recording: receiver-like noise, bursts in the mask, plus switching bands
    [(low, high, level_db, on_frac), ...] and optionally hopping packets (per_ms, level_db).
    Returns (iq, mask, [on per sample for each band])."""
    rng = np.random.default_rng(seed)
    x = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    ons = []
    for low, high, level, frac in bands:
        x, on = ts.add_band(x, FS, low, high, level, frac, rng)
        ons.append(on)
    if hop is not None:
        x = x + ts.hopping_packets(N, FS, rng, per_ms=hop[0], level_db=hop[1])
    return x, mask, ons


def _block_accuracy(result, mask, on):
    blk = _settings(FS)[0]
    starts = np.concatenate([s + blk * np.arange((e - s) // blk) for s, e in quiet_segments(mask, FS)])
    truth = ts.block_truth(on, starts, blk)
    found = np.array([result["band_on_mask"][s] for s in starts])
    return float((truth == found).mean())


def _rise_db(level_db):
    return 10 * np.log10(1 + 10 ** (level_db / 10))


@pytest.mark.parametrize("low,high,level,frac", [
    (2, 12, 10, 0.6),          # a wide band like the video link
    (2, 12, 6, 0.3),
    (2, 12, 6, 0.9),           # on most of the time, as INS and MA1_01
    (-17, -15, 8, 0.3),        # narrow, as MAV
    (-2.9, -1.1, 8, 0.3),      # narrow, next to 0 Hz, as MIN
])
def test_finds_a_known_band(low, high, level, frac):
    x, mask, (on,) = _signal(bands=[(low, high, level, frac)])
    r = find_band(x, mask, FS)
    checked = r["band_checked_mask"]
    assert len(r["bands"]) == 1
    assert r["band_low_mhz"] == pytest.approx(low, abs=0.5)
    assert r["band_high_mhz"] == pytest.approx(high, abs=0.5)
    assert r["band_on_frac"] == pytest.approx(on[checked].mean(), abs=0.05)
    assert _block_accuracy(r, mask, on) >= 0.95
    assert r["bands"][0]["band_db"] == pytest.approx(_rise_db(level), abs=0.5)


def test_weak_band_at_3db_is_still_found():
    # below the pass rules' 6 dB, reported to show the limit: found, edges right
    x, mask, (on,) = _signal(bands=[(2, 12, 3, 0.6)])
    r = find_band(x, mask, FS)
    assert r["band_low_mhz"] == pytest.approx(2, abs=0.5)
    assert r["band_high_mhz"] == pytest.approx(12, abs=0.5)
    assert r["band_on_frac"] == pytest.approx(on[r["band_checked_mask"]].mean(), abs=0.05)


def test_band_across_0hz_is_one_band():
    x, mask, (on,) = _signal(bands=[(-5, 5, 6, 0.6)])
    r = find_band(x, mask, FS)
    assert len(r["bands"]) == 1
    assert r["band_low_mhz"] == pytest.approx(-5, abs=0.5)
    assert r["band_high_mhz"] == pytest.approx(5, abs=0.5)


def test_two_bands_are_both_found_and_the_biggest_comes_first():
    x, mask, (on1, on2) = _signal(bands=[(2, 12, 8, 0.6), (-20, -17.5, 8, 0.3)])
    r = find_band(x, mask, FS)
    assert len(r["bands"]) == 2
    wide, narrow = r["bands"]
    assert (wide["low_mhz"], wide["high_mhz"]) == pytest.approx((2, 12), abs=0.5)
    assert (narrow["low_mhz"], narrow["high_mhz"]) == pytest.approx((-20, -17.5), abs=0.5)
    checked = r["band_checked_mask"]
    assert wide["on_frac"] == pytest.approx(on1[checked].mean(), abs=0.05)
    assert narrow["on_frac"] == pytest.approx(on2[checked].mean(), abs=0.05)
    assert r["band_low_mhz"] == wide["low_mhz"]
    assert r["band_on_mask"][checked].mean() == pytest.approx((on1 | on2)[checked].mean(), abs=0.05)


@pytest.mark.parametrize("seed", range(5))
def test_plain_noise_has_no_band(seed):
    x, mask, _ = _signal(seed=seed)
    r = find_band(x, mask, FS)
    assert r["band_low_mhz"] is None and r["band_high_mhz"] is None
    assert r["band_on_frac"] == 0.0 and r["bands"] == []
    assert not r["band_on_mask"].any()


@pytest.mark.parametrize("seed,per_ms,level", [(1, 0.5, 12), (2, 0.5, 20), (3, 0.2, 12),
                                               (4, 2.0, 20), (5, 4.0, 12), (106, 4.0, 12),
                                               (100, 2.0, 20), (107, 1.0, 15)])
def test_other_radios_hopping_packets_are_not_a_band(seed, per_ms, level):
    x, mask, _ = _signal(seed=seed, hop=(per_ms, level))
    r = find_band(x, mask, FS)
    assert r["band_low_mhz"] is None and r["bands"] == []


def test_hopping_packets_inside_a_band_do_not_switch_it_on():
    x, mask, (on,) = _signal(bands=[(2, 12, 6, 0.6)], hop=(1.0, 15))
    r = find_band(x, mask, FS)
    assert r["band_low_mhz"] == pytest.approx(2, abs=0.5)
    assert r["band_on_frac"] == pytest.approx(on[r["band_checked_mask"]].mean(), abs=0.05)


def test_masks_cover_the_recording_and_on_only_where_checked():
    x, mask, _ = _signal(bands=[(2, 12, 8, 0.5)])
    r = find_band(x, mask, FS)
    assert len(r["band_on_mask"]) == len(x) == len(r["band_checked_mask"])
    assert not (r["band_on_mask"] & ~r["band_checked_mask"]).any()
    assert not (r["band_checked_mask"] & mask).any()                  # never inside a burst


def test_tiny_or_empty_input_gives_no_band():
    for n in (0, 10):
        r = find_band(np.zeros(n, np.complex64), np.zeros(n, bool), FS)
        assert r["band_low_mhz"] is None and r["band_on_frac"] == 0.0
        assert len(r["band_on_mask"]) == n


def test_how_sure_numbers_are_there_and_sensible():
    x, mask, _ = _signal(bands=[(2, 12, 8, 0.5)])
    b = find_band(x, mask, FS)["bands"][0]
    assert b["on_ms"] + b["off_ms"] == pytest.approx(b["checked_ms"], abs=0.2)
    assert b["separation_db"] > 3 and b["separation_spreads"] > 4
    assert b["n_switches"] >= 10
    assert b["timing_reliable"] and b["timing_error_est"] < 0.05
    assert 1.0 <= b["timing_window_us"] < 8.0           # a strong band gets shorter windows
    assert b["on_run_ms"] > 0 and b["found_by"] in ("bright", "together", "both")


def test_agrees_with_the_noise_fits_band_cut():
    # find_band has its own copy of the band finder; on a plain case both must find the same
    # band and, block by block (without the cut's safety blocks), the same on-time
    x, mask, _ = _signal(bands=[(2, 12, 6, 0.5)])
    r = find_band(x, mask, FS)
    segs = [x[s:e] for s, e in quiet_segments(mask, FS)]
    _, st = remove_band_signals(segs, FS, pad_blocks=0, min_windows=1)
    lo, hi = (float(v) for v in st["band_mhz"].split(" to "))
    assert r["band_low_mhz"] == pytest.approx(lo, abs=1.0)            # the cut's bins are 0.94 MHz
    assert r["band_high_mhz"] == pytest.approx(hi, abs=1.0)
    assert r["bands"][0]["on_frac_blocks"] == pytest.approx(st["removed_fraction"], abs=0.03)


@pytest.mark.parametrize("level,frac,burst_ms", [(0, 0.3, 0.1), (0, 0.1, 0.05), (3, 0.3, 0.1)])
def test_short_weak_bursts_are_found_and_timed(level, frac, burst_ms):
    # a narrow band in bursts of a block or two, at 3 dB on/off rise (level 0) like MAV's band:
    # block by block it lifts almost no block above the floor; it is found because its bins
    # move together, and timed in 8 us windows by the two-state model
    rng = np.random.default_rng(11)
    noise = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    x, on = ts.add_band(noise, FS, -17, -15, level, frac, rng, mean_on_ms=burst_ms)
    r = find_band(x, mask, FS)
    checked = r["band_checked_mask"]
    assert len(r["bands"]) == 1
    assert (r["band_low_mhz"], r["band_high_mhz"]) == pytest.approx((-17, -15), abs=0.5)
    assert r["band_on_frac"] == pytest.approx(on[checked].mean(), abs=0.05)
    assert (r["band_on_mask"][checked] == on[checked]).mean() >= 0.90


def test_weak_band_keeps_long_windows():
    x, mask, _ = _signal(bands=[(-17, -15, 0, 0.3)])          # 3 dB on/off rise, narrow
    b = find_band(x, mask, FS)["bands"][0]
    assert b["timing_window_us"] >= 8.0


def test_timing_reliable_is_honest():
    # wherever the flag says reliable, at least 95% of the moments must be right
    cases = [(-17, -15, 0, 0.3, 0.05), (-17, -15, -2, 0.3, 0.1), (2, 12, 6, 0.6, 1.0)]
    for k, (low, high, level, frac, burst_ms) in enumerate(cases):
        rng = np.random.default_rng(20 + k)
        noise = ts.receiver_noise(N, FS, rng)
        mask = ts.burst_mask(N, FS, rng=rng)
        x, on = ts.add_band(noise, FS, low, high, level, frac, rng, mean_on_ms=burst_ms)
        r = find_band(x, mask, FS)
        checked = r["band_checked_mask"]
        right = (r["band_on_mask"][checked] == on[checked]).mean()
        for b in r["bands"]:
            if b["timing_reliable"]:
                assert right >= 0.95, (low, level, burst_ms, right, b["timing_error_est"])


@pytest.mark.parametrize("low,high,frac", [(-17, -15, 0.3), (-2.9, -1.1, 0.3), (2, 12, 0.9)])
def test_band_in_a_sloped_noise_spectrum(low, high, frac):
    # real noise is not flat. A band switching on in a LOW part of a sloped spectrum lifts
    # the block's median; before the shape was divided out, that made such blocks look the
    # quietest and spoiled the floor (the band was missed and fake bands were found)
    rng = np.random.default_rng(7)
    x = ts.receiver_noise(N, FS, rng)
    f = np.fft.fftfreq(N, 1 / FS) / 1e6
    tilt = 10 ** ((0.25 * f + 1.5 * np.sin(f / 3)) / 10)           # about +-8 dB with ripples
    x = np.fft.ifft(np.fft.fft(x) * np.sqrt(tilt)).astype(np.complex64)
    mask = ts.burst_mask(N, FS, rng=rng)
    profile = ts.quiet_profile(x, mask, FS)
    x, on = ts.add_band(x, FS, low, high, 8, frac, rng, profile=profile)
    r = find_band(x, mask, FS)
    assert len(r["bands"]) == 1
    assert (r["band_low_mhz"], r["band_high_mhz"]) == pytest.approx((low, high), abs=0.5)
    assert r["band_on_frac"] == pytest.approx(on[r["band_checked_mask"]].mean(), abs=0.05)
    assert r["bands"][0]["band_db"] == pytest.approx(_rise_db(8), abs=0.5)


def test_two_bands_that_take_turns_are_both_found():
    # one band on exactly when the other is off: no moment has both off, so a floor from the
    # quietest blocks holds one of them; the second is found because its bins move together
    rng = np.random.default_rng(41)
    x = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    on = ts.on_pattern(N, FS, 0.5, rng)
    dens = float(np.mean(np.abs(x) ** 2)) / FS
    x = x + ts.band_signal(N, FS, 2, 12, 5, dens, rng) * on + ts.band_signal(N, FS, -20, -17, 3, dens, rng) * ~on
    r = find_band(x, mask, FS)
    checked = r["band_checked_mask"]
    assert len(r["bands"]) == 2
    for b in r["bands"]:
        truth = on if b["low_mhz"] > 0 else ~on
        assert (b["low_mhz"], b["high_mhz"]) == pytest.approx((2, 12) if b["low_mhz"] > 0 else (-20, -17), abs=0.5)
        assert b["on_frac"] == pytest.approx(truth[checked].mean(), abs=0.05)


def test_link_at_two_powers_is_one_band_on_at_both():
    # like MA1_0010_01: the link is sometimes 6 dB stronger; a two-level model counted the
    # weaker on-level as off
    rng = np.random.default_rng(1)
    x = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    on = ts.on_pattern(N, FS, 0.7, rng, mean_on_ms=1.0)
    strong = ts.on_pattern(N, FS, 0.5, rng, mean_on_ms=2.0) & on
    dens = float(np.mean(np.abs(x) ** 2)) / FS
    x = x + ts.band_signal(N, FS, 5, 15, 6, dens, rng) * on * np.where(strong, 2.0, 1.0)
    r = find_band(x, mask, FS)
    checked = r["band_checked_mask"]
    assert len(r["bands"]) == 1 and r["bands"][0]["kind"] == "band"
    assert r["band_on_frac"] == pytest.approx(on[checked].mean(), abs=0.05)


def test_weak_band_on_most_of_the_time_at_varying_power():
    # like MAV: a weak narrow band on ~85% of the time, its power changing; found by brightness
    # in almost no block (old block method: a few %)
    rng = np.random.default_rng(3)
    x = ts.receiver_noise(N, FS, rng)
    mask = ts.burst_mask(N, FS, rng=rng)
    on = ts.on_pattern(N, FS, 0.85, rng, mean_on_ms=1.2)
    level = np.repeat(rng.uniform(1.0, 2.2, N // 3000 + 1), 3000)[:N]
    dens = float(np.mean(np.abs(x) ** 2)) / FS
    x = x + ts.band_signal(N, FS, -16.5, -14.9, 0, dens, rng) * on * level
    r = find_band(x, mask, FS)
    assert r["band_on_frac"] == pytest.approx(on[r["band_checked_mask"]].mean(), abs=0.05)


def test_band_and_a_rare_strong_signal_next_to_it_are_split():
    # like AIR_0010_00: a band and, next to it, a much stronger narrow signal on ~1.5% of the
    # time; with one model for both, "on" went to the rare strong one
    n = int(0.4 * FS)
    rng = np.random.default_rng(2)
    x = ts.receiver_noise(n, FS, rng)
    mask = ts.burst_mask(n, FS, rng=rng)
    x, on1 = ts.add_band(x, FS, -20, -18, 10, 0.45, rng)
    x, on2 = ts.add_band(x, FS, -22.4, -21.5, 33, 0.02, rng, mean_on_ms=0.3)
    r = find_band(x, mask, FS)
    checked = r["band_checked_mask"]
    main = [b for b in r["bands"] if b["kind"] == "band"]
    assert len(main) == 1
    assert (main[0]["low_mhz"], main[0]["high_mhz"]) == pytest.approx((-20, -18), abs=0.5)
    assert main[0]["on_frac"] == pytest.approx(on1[checked].mean(), abs=0.05)
    assert r["band_low_mhz"] == main[0]["low_mhz"]                 # the band fills the main keys
    packets = [b for b in r["bands"] if b["kind"] == "short packets"]
    if packets:                                                  # found when it switches >= 10 times
        assert packets[0]["low_mhz"] == pytest.approx(-22.4, abs=0.5)
        assert packets[0]["on_frac"] == pytest.approx(on2[checked].mean(), abs=0.02)


def test_forward_backward_matches_a_plain_loop():
    from swarmrf.realism.measure import _forward_backward

    def plain(loge, T, pi, start):
        n, K = loge.shape
        e = np.exp(loge)
        a, b, ll = np.zeros((n, K)), np.ones((n, K)), 0.0
        for t in range(n):
            a[t] = (pi if start[t] else a[t - 1] @ T) * e[t]
            ll += np.log(a[t].sum())
            a[t] /= a[t].sum()
        for t in range(n - 2, -1, -1):
            b[t] = 1 if start[t + 1] else T @ (e[t + 1] * b[t + 1])
            b[t] /= b[t].sum()
        g = a * b
        xi = np.zeros((K, K))
        for t in range(1, n):
            if not start[t]:
                x = a[t - 1][:, None] * T * (e[t] * b[t])[None, :]
                xi += x / x.sum()
        return g / g.sum(axis=1, keepdims=True), xi, ll

    rng = np.random.default_rng(0)
    for K in (2, 3):
        n = 700
        loge = rng.normal(0, 3, (n, K))
        T = rng.uniform(0.1, 1, (K, K))
        T /= T.sum(axis=1, keepdims=True)
        pi = rng.uniform(0.1, 1, K)
        pi /= pi.sum()
        start = rng.random(n) < 0.01
        start[0] = True
        piece = 64                                               # pieces start afresh too
        st2, last = start.copy(), 0
        for t in range(n):
            last = t if start[t] else last
            st2[t] |= (t - last) % piece == 0
        g1, x1, l1 = _forward_backward(loge, T, pi, start, piece)
        g2, x2, l2 = plain(loge, T, pi, st2)
        assert np.abs(g1 - g2).max() < 1e-10 and np.abs(x1 - x2).max() < 1e-8 and abs(l1 - l2) < 1e-6


# ---------------------------------------------------------------------------
# measure_floor (V1: known truth; pass rule: floor error <= 0.2 dB)
# ---------------------------------------------------------------------------
from swarmrf.realism.measure import floor_details, measure_floor  # noqa: E402


def _db(a, b):
    return abs(10 * np.log10(a / b))


def _noise_with_bursts(seed, n=N, sloped=False):
    """Receiver-like noise of power 1 (or sloped by about +-8 dB), strong bursts where the mask
    is on. Returns (iq, mask, noise alone, true density per MHz over 1-14 MHz)."""
    rng = np.random.default_rng(seed)
    noise = ts.receiver_noise(n, FS, rng)
    if sloped:
        f = np.fft.fftfreq(n, 1 / FS) / 1e6
        tilt = 10 ** ((0.25 * f + 1.5 * np.sin(f / 3)) / 10)
        noise = np.fft.ifft(np.fft.fft(noise) * np.sqrt(tilt)).astype(np.complex64)
    mask = ts.burst_mask(n, FS, rng=rng)
    x = noise + (10 * ts.receiver_noise(n, FS, rng)) * mask
    f = np.fft.fftfreq(n, 1 / FS) / 1e6
    sel = (np.abs(f) >= 1) & (np.abs(f) <= 14)
    density = float(np.mean(np.abs(np.fft.fft(noise)[sel]) ** 2) / (n * FS) * 1e6)
    return x, mask, noise, density


@pytest.mark.parametrize("sloped", [False, True])
def test_floor_of_noise_of_known_power(sloped):
    x, mask, noise, density = _noise_with_bursts(1, sloped=sloped)
    d = floor_details(x, mask, fs=FS)
    truth = float(np.mean(np.abs(noise) ** 2))
    assert _db(d["floor_power"], truth) <= 0.2
    assert _db(d["floor_density"], density) <= 0.2
    assert _db(d["floor_window_based"], d["floor_power"]) <= 0.1        # the two ways agree
    assert _db(d["floor_first_half"], d["floor_second_half"]) <= 0.2
    assert d["floor_dropped_share"] < 0.01
    assert measure_floor(x, mask, fs=FS) == d["floor_power"]


@pytest.mark.parametrize("low,high,level,frac", [(2, 12, 10, 0.6), (2, 12, 6, 0.9), (-17, -15, 8, 0.3),
                                                 (-17, -15, 0, 0.3)])
def test_floor_with_switching_bands_uses_only_band_off_time(low, high, level, frac):
    x, mask, noise, _ = _noise_with_bursts(2)
    x, _ = ts.add_band(x, FS, low, high, level, frac, np.random.default_rng(3), noise_density=1.0 / FS)
    r = find_band(x, mask, FS)
    d = floor_details(x, mask, r["band_on_mask"], FS, r["band_checked_mask"])
    assert _db(d["floor_power"], float(np.mean(np.abs(noise) ** 2))) <= 0.2
    # without the band mask a band on most of the time lifts the floor (the per-frequency
    # median shrugs off a band on less than half of the time by itself)
    if level >= 6 and frac >= 0.6:
        assert floor_details(x, mask, fs=FS)["floor_power"] > d["floor_power"] * 10 ** 0.02


@pytest.mark.parametrize("seed,per_ms,level", [(4, 0.5, 15), (9, 2.0, 12), (11, 0.2, 25)])
def test_floor_with_other_radios_packets(seed, per_ms, level):
    # packets nothing flagged: a plain mean of the clean windows reads up to 1.9 dB high here
    x, mask, noise, _ = _noise_with_bursts(seed)
    x = x + ts.hopping_packets(N, FS, np.random.default_rng(seed + 1), per_ms=per_ms, level_db=level)
    r = find_band(x, mask, FS)
    d = floor_details(x, mask, r["band_on_mask"], FS, r["band_checked_mask"])
    assert _db(d["floor_power"], float(np.mean(np.abs(noise) ** 2))) <= 0.2


@pytest.mark.parametrize("dc", [0.3 + 0.2j, 0.06 + 0.055j])            # -9 and -22 dB
def test_floor_without_the_dc_offset(dc):
    x, mask, noise, _ = _noise_with_bursts(6)
    d = floor_details(x + dc, mask, fs=FS)
    truth = float(np.mean(np.abs(noise) ** 2))
    assert _db(d["floor_power_no_dc"], truth) <= 0.2
    assert _db(d["floor_power"], truth + abs(dc) ** 2) <= 0.2
    assert d["dc_offset_db"] == pytest.approx(10 * np.log10(abs(dc) ** 2 / d["floor_power"]), abs=0.2)
    assert _db(d["floor_density"], floor_details(x, mask, fs=FS)["floor_density"]) <= 0.2  # DC not in it


def test_floor_scales_with_the_recording():
    # the floor is on the recording's own scale: twice the amplitude, four times the floor
    x, mask, _, _ = _noise_with_bursts(7)
    a = measure_floor(x, mask, fs=FS)
    assert measure_floor(2 * x, mask, fs=FS) == pytest.approx(4 * a, rel=1e-6)


def test_floor_with_too_little_clean_time_is_nan():
    for n in (0, 10):
        d = floor_details(np.zeros(n, np.complex64), np.zeros(n, bool), fs=FS)
        assert np.isnan(d["floor_power"]) and d["n_windows"] == 0
    x, mask, _, _ = _noise_with_bursts(8)
    assert np.isnan(measure_floor(x, mask, np.ones(N, bool), FS))           # band always on


def test_floor_with_a_drifting_dc_offset():
    # the receiver's DC offset drifts; a mean over the whole recording would partly cancel it
    x, mask, noise, _ = _noise_with_bursts(6)
    t = np.arange(N) / FS
    dc = (0.08 * np.exp(2j * np.pi * 30 * t)).astype(np.complex64)     # -22 dB, turning
    d = floor_details(x + dc, mask, fs=FS)
    truth = float(np.mean(np.abs(noise) ** 2))
    assert _db(d["floor_power_no_dc"], truth) <= 0.2
    assert d["dc_offset_db"] == pytest.approx(10 * np.log10(0.0064 / (truth + 0.0064)), abs=0.5)
    assert d["dc_first_half_db"] == pytest.approx(d["dc_second_half_db"], abs=1.0)


# ---------------------------------------------------------------------------
# measure_receiver_flaws (V1: known flaws applied, measured back)
# pass rules: q_gain within 0.005, iq_phase within 0.2 deg, image rejection within 1 dB (up to
# 40 dB); no flaw: image rejection > 45 dB; the two methods' intervals overlap when both see
# the same flaw; filter edge and shape within 0.3 dB
# ---------------------------------------------------------------------------
import json  # noqa: E402

from swarmrf.realism.measure import (MAX_NOISE_SHARE, NEAR_MAX_ERROR, NFFT,  # noqa: E402
                                     flaw_ranges, imbalance_from_rho, json_ready,
                                     measure_receiver_flaws, near_centre_verdict)
from swarmrf.realism.params import MEASUREMENT_KEYS, check_measurements  # noqa: E402


def _true_irr(g, ph):
    k1 = (1 + g * np.exp(1j * np.radians(ph))) / 2
    k2 = (1 - g * np.exp(-1j * np.radians(ph))) / 2
    return 10 * np.log10(abs(k1) ** 2 / abs(k2) ** 2)


def _bursty(seed, low=3, high=18, n=int(0.2 * FS)):
    rng = np.random.default_rng(seed)
    noise = ts.receiver_noise(n, FS, rng)
    mask = ts.burst_mask(n, FS, rng=rng)
    return noise + ts.random_bursts(n, FS, mask, low, high, 20, rng), mask, noise, rng


def test_convention_round_trip():
    for g, ph in [(1.0, 0.0), (1.02, 1.0), (0.95, -4.0)]:
        b = g * np.exp(-1j * np.radians(ph))
        q, p, irr = imbalance_from_rho((1 - b) / (1 + b))
        assert q == pytest.approx(g, abs=1e-9) and p == pytest.approx(ph, abs=1e-9)
        if g != 1.0:
            assert irr == pytest.approx(_true_irr(g, ph), abs=1e-6)


@pytest.mark.parametrize("g,ph", [(1.02, 1.0), (0.97, -2.0), (1.05, 3.0), (1.005, 0.3)])
@pytest.mark.parametrize("low,high", [(3, 18), (-10, 10)])           # one side; both sides
def test_known_imbalance_from_bursts_and_noise(g, ph, low, high):
    x, mask, _, _ = _bursty(1, low, high)
    r = measure_receiver_flaws(ts.apply_iq_imbalance(x, g, ph), mask, FS)
    assert r["flaws_source"] == "bursts"
    for tag in ("", "_noise"):
        assert r["q_gain" + tag] == pytest.approx(g, abs=0.005)
        assert r["iq_phase_deg" + tag] == pytest.approx(ph, abs=0.2)
        if _true_irr(g, ph) <= 40:                                   # the rule: within 1 dB up to 40 dB
            assert r["image_rejection_db" + tag] == pytest.approx(_true_irr(g, ph), abs=1.0)
        else:
            assert r["image_rejection_db" + tag] > 40
    assert r["flaws_near_centre_measurable"] is True
    assert r["methods_agree"] is True
    lo, hi = r["q_gain_ci"]
    assert lo <= g <= hi


def test_no_imbalance_gives_no_mirror():
    x, mask, _, _ = _bursty(2)
    r = measure_receiver_flaws(x, mask, FS)
    assert r["image_rejection_db"] > 45 and r["image_rejection_db_noise"] > 45


def test_mirror_that_depends_on_frequency():
    # the I and Q filters slightly different: the mirror grows towards the band edge. Each band
    # holds about a ninth of the data, so the rule per band is 1.5 dB (each comes with its own
    # 95% interval)
    x, mask, _, _ = _bursty(3, -20, 20, n=int(0.4 * FS))

    def rho(f_mhz):                                                  # 38 dB near 0 Hz, 28 dB at the edge
        return (0.0126 + 0.027 * f_mhz / 27) * np.exp(0.5j)

    r = measure_receiver_flaws(ts.apply_mirror_profile(x, FS, rho), mask, FS)
    for band in r["image_rejection_by_freq"]:
        mid = (band["low_mhz"] + band["high_mhz"]) / 2
        want = -20 * np.log10(abs(rho(mid)))
        if band["low_mhz"] >= 20:                                    # no bursts there: not measured
            assert band["image_rejection_db_bursts"] is None
        for tag in (("bursts", "noise") if band["high_mhz"] <= 21 else ("noise",)):
            assert band[f"image_rejection_db_{tag}"] == pytest.approx(want, abs=1.5)
            lo, hi = band[f"image_rejection_db_{tag}_ci"]
            assert lo < band[f"image_rejection_db_{tag}"] < hi


def test_noise_added_after_the_iq_split_makes_the_methods_disagree():
    # the bursts carry the mirror, but the noise is added after the I/Q split (each path's own
    # noise): the noise shows no mirror, the bursts still give the right one, methods_agree False
    rng = np.random.default_rng(4)
    n = int(0.2 * FS)
    mask = ts.burst_mask(n, FS, rng=rng)
    bursts = ts.apply_iq_imbalance(ts.random_bursts(n, FS, mask, 3, 18, 20, rng), 1.03, 2.0)
    r = measure_receiver_flaws(bursts + ts.receiver_noise(n, FS, rng), mask, FS)
    assert r["q_gain"] == pytest.approx(1.03, abs=0.005)
    assert r["iq_phase_deg"] == pytest.approx(2.0, abs=0.2)
    assert r["image_rejection_db_noise"] > 45
    assert r["methods_agree"] is False


def test_clipped_bursts_are_left_out():
    x, mask, _, _ = _bursty(5)
    x = ts.apply_iq_imbalance(x, 1.02, 1.0)
    top = 0.5 * np.abs(x.real).max()
    x = (np.clip(x.real, -top, top) + 1j * np.clip(x.imag, -top, top)).astype(np.complex64)
    r = measure_receiver_flaws(x, mask, FS)
    assert r["clipped_share"] > 0.05
    # so hard a clip leaves few pieces (about 3% here): the values must still be right within
    # their 95% intervals, and the error estimate must show the loss of data
    assert r["q_gain"] == pytest.approx(1.02, abs=0.005)
    for k, want in (("q_gain", 1.02), ("iq_phase_deg", 1.0)):
        lo, hi = r[k + "_ci"]
        assert lo <= want <= hi
    assert r["q_gain_wide"] == pytest.approx(1.02, abs=0.005)
    assert r["iq_phase_deg_wide"] == pytest.approx(1.0, abs=0.2)


def test_only_noise_leaves_the_main_keys_empty():
    rng = np.random.default_rng(6)
    n = int(0.2 * FS)
    x = ts.apply_iq_imbalance(ts.receiver_noise(n, FS, rng), 1.02, -1.0)
    r = measure_receiver_flaws(x, np.zeros(n, bool), FS)
    # no bursts: the main keys are not filled in from the noise (in real recordings the noise's
    # mirror is not the receiver's: noise added after the I/Q split); the noise's own keys stay
    assert r["flaws_source"] is None
    assert np.isnan(r["q_gain"]) and r["q_gain_ci"] is None
    assert r["flaws_near_centre_measurable"] is False
    assert r["flaws_not_measurable_reason"] == "no usable bursts"
    assert r["q_gain_noise"] == pytest.approx(1.02, abs=0.005)
    assert r["iq_phase_deg_noise"] == pytest.approx(-1.0, abs=0.2)


def test_filter_edge_and_shape():
    rng = np.random.default_rng(7)
    n = int(0.2 * FS)
    f_pts = [-30, -25, -20, -18, 18, 20, 25, 30]
    g_pts = [-14, -12, -6, 0, 0, -6, -12, -14]
    noise = ts.apply_filter(ts.receiver_noise(n, FS, rng), FS, f_pts, g_pts)
    mask = ts.burst_mask(n, FS, rng=rng)
    r = measure_receiver_flaws(noise, mask, FS)
    f = np.linspace(20, 25, 200)
    want_edge = -10 * np.log10(np.mean(10 ** (np.interp(f, f_pts, g_pts) / 10)))
    assert r["filter_edge_db"] == pytest.approx(want_edge, abs=0.3)
    shape_f = np.array(r["filter_shape_mhz"])
    inside = np.abs(shape_f) <= 26                                   # receiver_noise rolls off past 27
    want = np.interp(shape_f, f_pts, g_pts)
    assert np.abs(np.array(r["filter_shape_db"])[inside] - want[inside]).max() <= 0.3


def test_moving_dc_offset_is_not_taken_as_filter_shape():
    # a DC offset that moves within the quiet stretches (only its average per stretch is taken
    # out) leaves extra noise at 0 Hz: it must not show as a gain in the filter shape, while a
    # real slope of the filter across the centre is still followed (rule: within 0.3 dB)
    rng = np.random.default_rng(15)
    n = int(0.2 * FS)
    f_pts = [-30, -20, 20, 30]
    g_pts = [-4.0, -2.0, 2.0, 0.0]                                   # a tilt through the centre
    noise = ts.apply_filter(ts.receiver_noise(n, FS, rng), FS, f_pts, g_pts)
    mask = ts.burst_mask(n, FS, rng=rng)
    t = np.arange(n) / FS
    dc = (0.15 * np.exp(2j * np.pi * 50e3 * t)).astype(np.complex64)
    r = measure_receiver_flaws(noise + dc, mask, FS)
    shape_f = np.array(r["filter_shape_mhz"])
    got = np.array(r["filter_shape_db"])
    want = np.interp(shape_f, f_pts, g_pts)
    flat = (np.abs(shape_f) >= 1) & (np.abs(shape_f) <= 14)
    want = want - 10 * np.log10(np.mean(10 ** (want[flat] / 10)))   # 0 dB = the flat part's level
    inside = np.abs(shape_f) <= 26
    assert np.abs(got[inside] - want[inside]).max() <= 0.3
    assert r["filter_shape_dc_guard_mhz"] == 1.0


def test_flaws_with_too_little_data_are_nan():
    r = measure_receiver_flaws(np.zeros(10, np.complex64), np.zeros(10, bool), FS)
    assert np.isnan(r["q_gain"]) and r["flaws_source"] is None


# near centre vs wide band (the main keys come from near the centre, where our messages sit);
# every rule is tested as a rule, not on particular recordings
def _rho_mean(rho, fs, lo, hi):
    """The mirror a flat signal over the bins lo..hi MHz gives: rho averaged over those bins."""
    f = np.fft.fftfreq(NFFT, 1 / fs) / 1e6
    f = f[(f >= lo) & (f <= hi)]
    return np.mean(rho(f))


def test_near_and_wide_follow_a_mirror_that_changes_with_frequency():
    x, mask, _, _ = _bursty(8, -20, 20, n=int(0.4 * FS))

    def rho(f_mhz):                                                  # 40 dB near 0 Hz, 28 dB at 27 MHz
        return (0.006 + 0.034 * f_mhz / 27) * np.exp(0.5j)

    r = measure_receiver_flaws(ts.apply_mirror_profile(x, FS, rho), mask, FS)
    (lo, near), _ = flaw_ranges(FS)
    want_near = -20 * np.log10(abs(_rho_mean(rho, FS, lo, near)))
    want_wide = -20 * np.log10(abs(_rho_mean(rho, FS, lo, 20)))     # the bursts reach 20 MHz
    assert r["flaws_range_mhz"] == [0.59, 5.0] and r["flaws_range_wide_mhz"] == [0.59, 27.0]
    assert r["flaws_near_centre_measurable"] is True
    assert r["image_rejection_db"] == pytest.approx(want_near, abs=1.0)
    assert r["image_rejection_db_wide"] == pytest.approx(want_wide, abs=1.0)
    assert r["image_rejection_db"] - r["image_rejection_db_wide"] > 3   # the two really differ


def test_noise_with_its_own_mirror_is_taken_out_of_weak_bursts():
    # as in our recordings: the bursts carry the receiver's mirror, the noise (added after the
    # I/Q split) a much larger one of its own; the bursts only 6 dB above it. Without the
    # correction the noise pulls the result towards its own mirror
    rng = np.random.default_rng(9)
    n = int(0.4 * FS)
    mask = ts.burst_mask(n, FS, rng=rng)
    bursts = ts.apply_iq_imbalance(ts.random_bursts(n, FS, mask, -10, 10, 6, rng), 1.03, 2.0)
    noise = ts.apply_iq_imbalance(ts.receiver_noise(n, FS, rng), 1.15, 0.0)
    r = measure_receiver_flaws(bursts + noise, mask, FS)
    assert 0.1 < r["near_centre_noise_share"] < MAX_NOISE_SHARE
    assert r["noise_correction_share"] > 0.3                         # the correction matters here
    assert r["q_gain"] == pytest.approx(1.03, abs=0.005)
    assert r["iq_phase_deg"] == pytest.approx(2.0, abs=0.2)
    assert r["q_gain_noise"] == pytest.approx(1.15, abs=0.005)
    assert r["flaws_near_centre_measurable"] is True
    assert r["methods_agree"] is False


def test_no_signal_near_the_centre_is_not_measured_and_writes_null():
    # like a drone with almost nothing near the centre: the main keys empty, with the reason;
    # the wide-band values stay under their own names
    x, mask, _, _ = _bursty(10, 8, 20)
    r = measure_receiver_flaws(ts.apply_iq_imbalance(x, 1.02, 1.0), mask, FS)
    assert r["flaws_near_centre_measurable"] is False
    assert "mostly noise near the centre" in r["flaws_not_measurable_reason"]
    assert np.isnan(r["q_gain"]) and r["q_gain_ci"] is None
    assert r["q_gain_wide"] == pytest.approx(1.02, abs=0.005)
    # in the measurement file: null, never NaN, and the team's check accepts it
    m = {k: r.get(k) for k in MEASUREMENT_KEYS}
    m.update(floor_power=1.0, band_low_mhz=None, band_high_mhz=None, band_on_frac=None)
    text = json.dumps(json_ready({**r, **m}), allow_nan=False)
    back = json.loads(text)
    assert back["q_gain"] is None and back["flaws_near_centre_measurable"] is False
    check_measurements(back)


def test_too_few_bursts_are_not_measured():
    rng = np.random.default_rng(11)
    n = int(0.03 * FS)
    mask = ts.burst_mask(n, FS, burst_ms=1.0, gap_ms=5.0, rng=rng)
    x = ts.receiver_noise(n, FS, rng) + ts.random_bursts(n, FS, mask, -10, 10, 20, rng)
    r = measure_receiver_flaws(ts.apply_iq_imbalance(x, 1.02, 1.0), mask, FS)
    assert r["flaws_near_centre_measurable"] is False
    assert "too few bursts" in r["flaws_not_measurable_reason"]
    assert np.isnan(r["q_gain"])


def test_another_sample_rate_moves_the_ranges():
    fs = 30e6
    rng = np.random.default_rng(12)
    n = int(0.4 * fs)
    mask = ts.burst_mask(n, fs, rng=rng)
    x = ts.receiver_noise(n, fs, rng, edge_mhz=13.0) + ts.random_bursts(n, fs, mask, -6, 6, 20, rng)
    r = measure_receiver_flaws(ts.apply_iq_imbalance(x, 1.02, 1.0), mask, fs)
    lo = 2.5 * fs / NFFT / 1e6                                       # past DC and the window's spread
    assert r["flaws_range_mhz"] == [round(lo, 2), 5.0]
    assert r["flaws_range_wide_mhz"] == [round(lo, 2), 13.5]         # 0.45 x the sample rate
    assert r["q_gain"] == pytest.approx(1.02, abs=0.005)
    assert r["iq_phase_deg"] == pytest.approx(1.0, abs=0.2)
    assert all(b["low_mhz"] < 13.5 for b in r["image_rejection_by_freq"])


def test_near_centre_verdict_limits():
    rho = 0.05 * np.exp(0.3j)                                       # 26 dB: errors near half of it
    rng = np.random.default_rng(13)                                  # are far above -45 dB
    unit = rng.standard_normal(400) + 1j * rng.standard_normal(400)
    unit /= np.sqrt(np.mean(np.abs(unit) ** 2))                      # RMS 1
    # expected error just under / just over half the mirror
    ok, rel = near_centre_verdict(50, 0.1, rho, rho + 0.49 * abs(rho) * unit)
    assert ok == [] and rel == pytest.approx(0.49, abs=1e-6)
    bad, rel = near_centre_verdict(50, 0.1, rho, rho + 0.51 * abs(rho) * unit)
    assert len(bad) == 1 and "expected error" in bad[0] and rel > NEAR_MAX_ERROR
    # a tiny mirror measured to within -45 dB counts, however large relative to itself
    tiny = 1e-4
    ok, rel = near_centre_verdict(50, 0.1, tiny, tiny + 0.005 * unit)
    assert ok == [] and rel > 1
    bad, _ = near_centre_verdict(50, 0.1, tiny, tiny + 0.006 * unit)
    assert bad
    # noise share and the number of bursts
    assert near_centre_verdict(50, 0.49, rho, None)[0] == []
    assert "mostly noise" in near_centre_verdict(50, 0.51, rho, None)[0][0]
    assert "too few bursts" in near_centre_verdict(9, 0.1, rho, None)[0][0]
    assert near_centre_verdict(10, 0.1, rho, None)[0] == []
    assert "no signal left" in near_centre_verdict(50, 0.1, complex("nan"), None)[0][0]


def test_error_estimate_is_honest():
    # the expected error the rule uses must match the real error, over repeated recordings
    est, err = [], []
    for seed in range(8):
        rng = np.random.default_rng(100 + seed)
        n = int(0.1 * FS)
        mask = ts.burst_mask(n, FS, rng=rng)
        x = ts.receiver_noise(n, FS, rng) + ts.random_bursts(n, FS, mask, -10, 10, 3, rng)
        r = measure_receiver_flaws(ts.apply_iq_imbalance(x, 1.02, 1.0), mask, FS, seed=seed)
        b = 1.02 * np.exp(-1j * np.radians(1.0))
        true = (1 - b) / (1 + b)
        b2 = r["q_gain"] * np.exp(-1j * np.radians(r["iq_phase_deg"]))
        err.append(abs((1 - b2) / (1 + b2) - true) / abs(true))
        est.append(r["near_centre_error_est"])
    real = np.sqrt(np.mean(np.square(err)))
    assert 0.5 < np.mean(est) / real < 2.0


def test_json_ready():
    d = {"a": float("nan"), "b": [1.0, float("inf"), np.float32(2.5)], "c": np.int64(3),
         "d": np.bool_(True), "e": None, "f": {"g": np.array([1.0, np.nan])}}
    back = json.loads(json.dumps(json_ready(d), allow_nan=False))
    assert back == {"a": None, "b": [1.0, None, 2.5], "c": 3, "d": True, "e": None,
                    "f": {"g": [1.0, None]}}


def test_band_on_runs_rebuild_the_on_mask():
    # each band's own on-times (for the band-times file): together exactly band_on_mask, and
    # each band's share of the checked time is its on_frac
    rng = np.random.default_rng(14)
    n = int(0.3 * FS)
    noise = ts.receiver_noise(n, FS, rng)
    x, _ = ts.add_band(noise, FS, -12, -4, 8, 0.4, rng)
    x, _ = ts.add_band(x, FS, 6, 14, 8, 0.6, rng)
    mask = np.zeros(n, bool)
    r = find_band(x, mask, FS)
    assert len(r["band_on_runs"]) == len(r["bands"]) >= 2
    rebuilt = np.zeros(n, bool)
    for b, runs in zip(r["bands"], r["band_on_runs"]):
        own = np.zeros(n, bool)
        for a, e in runs:
            own[a:e] = True
        assert own.sum() / r["band_checked_mask"].sum() == pytest.approx(b["on_frac"], abs=1e-3)
        rebuilt |= own
    assert np.array_equal(rebuilt, r["band_on_mask"])
    assert find_band(noise, mask, FS)["band_on_runs"] == []


# --- clean_windows: public name of the floor's clean windows ---------------------------------
from swarmrf.realism import measure as _measure  # noqa: E402
from swarmrf.realism.measure import FLOOR_MARGIN_US, clean_windows  # noqa: E402


def test_clean_windows_old_name_is_the_same_function():
    assert _measure._clean_windows is clean_windows


def test_clean_windows_known_truth():
    fs, w, n = 60e6, 480, 60_000
    m = int(round(FLOOR_MARGIN_US * 1e-6 * fs))               # 960 samples
    checked = np.zeros(n, bool)
    checked[1_000:20_000] = True                               # stretch 0
    checked[30_000:58_000] = True                              # stretch 1, cut by a band signal
    band = np.zeros(n, bool)
    band[40_000:41_000] = True
    starts, run = clean_windows(n, np.zeros(n, bool), fs, band, checked, w)
    assert starts.dtype == np.int64 and len(starts) == len(run)
    # every window whole, inside checked time, and at least the margin from the band signal
    for s in starts:
        assert checked[s:s + w].all()
        assert s + w <= 40_000 - m or s >= 41_000 + m
    # windows tile each clean stretch from its start, without overlap
    assert np.all(np.diff(starts) >= w)
    expect = [(1_000, 20_000), (30_000, 40_000 - m), (41_000 + m, 58_000)]
    assert sorted(set(run.tolist())) == [0, 1, 2]
    for r, (a, b) in enumerate(expect):
        got = starts[run == r]
        assert got[0] == a and len(got) == (b - a) // w


def test_clean_windows_nothing_clean():
    n = 10_000
    starts, run = clean_windows(n, np.ones(n, bool), 60e6, None, np.zeros(n, bool), 480)
    assert len(starts) == 0 and len(run) == 0
    assert starts.dtype == np.int64

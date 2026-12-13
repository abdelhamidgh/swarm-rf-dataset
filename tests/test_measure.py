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

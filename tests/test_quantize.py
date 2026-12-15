"""A6 12-bit rounding: the V1 known-truth checks of docs/validation/A6_rounding.md.

A fake converter with a known code table stands in for the receiver: in I every 16th code is never
used plus 2 extra empty codes; in Q the codes near the centre alternate half and 1.5 widths.
"Real path" = smooth noise + message rounded once by the fake converter (what a receiver does).
"Our path"  = smooth noise rounded by the fake converter (the recording), then our message added
and quantize applied.
"""
import numpy as np
import pytest

from swarmrf.conditioning import normalize
from swarmrf.realism.converter import (Converter, _Channel, measure_converter, normalization,
                                       raw_codes, save_converter, load_converter)
from swarmrf.realism.receiver import quantize

FS = 60e6
SCALE = 2048
DC = (11.3, 15.7)
SD = 1.5
EXTRA_EMPTY = (-50, 77)


# --- the fake receiver ------------------------------------------------------------------
def truth_widths():
    k = np.arange(-600, 601)
    wi = np.ones(len(k))
    for e in list(k[k % 16 == 4]) + list(EXTRA_EMPTY):
        j = e - k[0]
        wi[j] = 0.0
        wi[j - 1] += 0.5
        wi[j + 1] += 0.5
    wq = np.ones(len(k))
    near = np.abs(k - 16) <= 60
    wq[near & (k % 2 != 0)] = 0.5
    wq[near & (k % 2 == 0)] = 1.5
    return int(k[0]), wi, wq


def truth_channels():
    kmin, wi, wq = truth_widths()
    mk = lambda w: _Channel({"kmin": kmin, "widths": list(w), "rails": [-2048, 2047],
                             "noise_mean": 0.0, "noise_sd_analog": 1.0}, "truth")
    return mk(wi), mk(wq)


TI, TQ = truth_channels()


def adc(v):
    """The fake receiver: smooth complex values (code units) -> whole codes (clipped)."""
    ki = np.clip(TI.code_of(v.real), -2048, 2047)
    kq = np.clip(TQ.code_of(v.imag), -2048, 2047)
    return ki, kq


def to_raw(ki, kq):
    return (ki.astype(np.float32) / SCALE + 1j * (kq.astype(np.float32) / SCALE)).astype(np.complex64)


def band_limited(n, rng, half_bw_hz, rms):
    """Complex noise-like signal inside +-half_bw_hz, `rms` per channel."""
    w = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    f = np.fft.fftfreq(n, 1 / FS)
    x = np.fft.ifft(np.fft.fft(w) * (np.abs(f) <= half_bw_hz))
    return x / np.sqrt(np.mean(np.abs(x) ** 2) / 2) * rms


def smooth_noise(n, rng):
    return (DC[0] + SD * rng.standard_normal(n)) + 1j * (DC[1] + SD * rng.standard_normal(n))


@pytest.fixture(scope="module")
def recording():
    """A synthetic 'recording': 4M quiet samples, then 8M samples with strong bursts, the smooth
    values kept so the real path can be computed."""
    rng = np.random.default_rng(1)
    n_q, n_b = 4_000_000, 8_000_000
    noise = smooth_noise(n_q + n_b, rng)
    burst = np.zeros(n_q + n_b, complex)
    burst[n_q:] = band_limited(n_b, rng, 8e6, 60.0)
    smooth = noise + burst
    ki, kq = adc(smooth)
    raw = to_raw(ki, kq)
    conv_d = measure_converter(raw, name="FAKE_0000_00", fs=FS)
    return {"smooth_noise": noise, "raw": raw, "ki": ki, "kq": kq, "conv_d": conv_d,
            "conv": Converter(conv_d), "n_q": n_q}


@pytest.fixture(scope="module")
def paths(recording):
    """Real path and our path over the quiet part, with a +20 dB band-limited message."""
    r = recording
    rng = np.random.default_rng(2)
    n = r["n_q"]
    conv = r["conv"]
    msg = band_limited(n, rng, 1e6, np.sqrt(100) * SD)      # +20 dB over the noise, codes
    before = normalize(r["raw"])[:n]
    after = (before + msg / (SCALE * float(conv.std))).astype(np.complex64)
    ours = quantize(after, 12, conv, before=before, rng=np.random.default_rng(3))
    oi, oq = conv.to_codes(ours)
    real_i, real_q = adc(r["smooth_noise"][:n] + msg)
    return {"before": before, "after": after, "ours": ours, "oi": oi, "oq": oq,
            "real_i": real_i, "real_q": real_q, "msg": msg, "conv": conv}


def hf_power_db(ci, cq, min_hz=10e6, nfft=4096):
    x = (ci - ci.mean()) + 1j * (cq - cq.mean())
    x = x[:len(x) // nfft * nfft].reshape(-1, nfft)
    p = np.mean(np.abs(np.fft.fft(x * np.hanning(nfft), axis=1)) ** 2, axis=0)
    f = np.fft.fftfreq(nfft, 1 / FS)
    return 10 * np.log10(p[np.abs(f) > min_hz].mean())


def tv_distance(a, b):
    lo, hi = int(min(a.min(), b.min())), int(max(a.max(), b.max()))
    ha = np.bincount((a - lo).astype(np.int64), minlength=hi - lo + 1) / len(a)
    hb = np.bincount((b - lo).astype(np.int64), minlength=hi - lo + 1) / len(b)
    return 0.5 * np.abs(ha - hb).sum()


# --- V1a-V1d: what is kept, grid, empty codes, twice -------------------------------------
def test_v1a_untouched_samples_are_bit_identical(recording):
    conv = recording["conv"]
    before = normalize(recording["raw"])[:200_000]
    after = before.copy()
    after[50_000:60_000] += np.complex64(0.3 + 0.2j)
    out = quantize(after, 12, conv, before=before, rng=np.random.default_rng(0))
    keep = np.ones(len(after), bool)
    keep[50_000:60_000] = False
    assert np.array_equal(out[keep].view(np.uint64), after[keep].view(np.uint64))


def test_v1b_every_output_sample_is_on_the_grid(paths):
    for c in (paths["oi"], paths["oq"]):
        assert np.all(np.abs(c - np.round(c)) <= 0.001)


def test_v1c_codes_the_receiver_never_uses_are_never_produced(paths, recording):
    empty_i = set(recording["conv_d"]["i"]["empty_codes"])
    true_empty = set(int(k) for k in np.arange(-600, 601) if k % 16 == 4) | set(EXTRA_EMPTY)
    oi = np.round(paths["oi"]).astype(int)
    assert empty_i and empty_i <= true_empty
    assert not np.isin(oi, sorted(true_empty)).any()


def test_v1d_rounding_twice_changes_nothing(paths):
    conv = paths["conv"]
    again = quantize(paths["ours"], 12, conv, before=paths["before"], rng=np.random.default_rng(9))
    assert np.array_equal(again.view(np.uint64), paths["ours"].view(np.uint64))


def test_v1d_message_too_small_to_cross_an_edge_keeps_the_code(recording):
    conv = recording["conv"]
    before = normalize(recording["raw"])[:100_000]
    after = (before + np.complex64(1e-7)).astype(np.complex64)   # far below one code
    out = quantize(after, 12, conv, before=before, rng=np.random.default_rng(0))
    assert np.array_equal(out.view(np.uint64), before.view(np.uint64))


# --- V1e: units -----------------------------------------------------------------------------
def test_v1e_codes_come_back_exactly_from_normalize(recording):
    conv = recording["conv"]
    ci, cq = conv.to_codes(normalize(recording["raw"]))
    assert np.array_equal(np.round(ci).astype(np.int64), recording["ki"])
    assert np.array_equal(np.round(cq).astype(np.int64), recording["kq"])
    assert np.max(np.abs(ci - np.round(ci))) < 0.001
    back = conv.from_codes(recording["ki"][:10_000], recording["kq"][:10_000])
    assert np.array_equal(back.view(np.uint64), normalize(recording["raw"])[:10_000].view(np.uint64))


def test_raw_codes_refuses_values_off_the_grid():
    with pytest.raises(ValueError):
        raw_codes(np.array([0.1 + 0.2j], np.complex64))


# --- V1f: measuring the table -------------------------------------------------------------
def test_v1f_measurement_recovers_the_code_table(recording):
    d = recording["conv_d"]
    kmin_t, wi_t, wq_t = truth_widths()
    strong_i = recording["ki"][recording["n_q"]:]
    strong_q = recording["kq"][recording["n_q"]:]
    for c, w_true, codes in (("i", wi_t, strong_i), ("q", wq_t, strong_q)):
        kmin, w = d[c]["kmin"], np.array(d[c]["widths"])
        ks = kmin + np.arange(len(w))
        cnt = np.bincount(codes - codes.min())
        n_k = cnt[np.clip(ks - codes.min(), 0, len(cnt) - 1)]
        sel = n_k >= 10_000
        assert sel.sum() > 100, c
        err = np.abs(w[sel] - w_true[ks[sel] - kmin_t])
        assert err.max() <= 0.05, (c, float(err.max()))
        found = set(int(k) for k in ks[w == 0])
        true_e = set(int(k) for k in ks[w_true[ks - kmin_t] == 0])
        assert found == true_e, c                    # no miss, no false find


# --- V1g, V1h: noise level and code use vs the real path ----------------------------------
def test_v1g_noise_level_matches_the_real_path(paths):
    d = hf_power_db(paths["oi"], paths["oq"]) - hf_power_db(paths["real_i"], paths["real_q"])
    assert abs(d) <= 0.03, d


def test_v1h_code_use_matches_the_real_path(paths):
    assert tv_distance(np.round(paths["oi"]), paths["real_i"]) <= 0.005
    assert tv_distance(np.round(paths["oq"]), paths["real_q"]) <= 0.005


def test_v1_negative_controls_fail_the_same_rules(paths, recording):
    """Plain rounding fails V1c and V1h; the code table without fill-in fails V1g."""
    conv = paths["conv"]
    ti, tq = conv.to_codes(paths["after"])
    # plain rounding to the nearest whole code
    pi, pq = np.round(ti), np.round(tq)
    true_empty = [int(k) for k in np.arange(-600, 601) if k % 16 == 4] + list(EXTRA_EMPTY)
    assert np.isin(pi.astype(int), true_empty).mean() > 0.01                       # V1c fails
    assert tv_distance(pi, paths["real_i"]) > 0.005                                 # V1h fails
    # code table without fill-in: background code + message, looked up in the table
    bi, bq = conv.to_codes(paths["before"])
    ni = conv.ch["i"].code_of(np.round(bi) + (ti - bi))
    nq = conv.ch["q"].code_of(np.round(bq) + (tq - bq))
    d = hf_power_db(ni, nq) - hf_power_db(paths["real_i"], paths["real_q"])
    assert abs(d) > 0.03, d                                                        # V1g fails


# --- V1i: clipping ---------------------------------------------------------------------------
def test_v1i_clipping_at_the_limits_is_counted_exactly(recording):
    d = dict(recording["conv_d"])
    d["i"] = dict(d["i"], rails=[-40, 60])
    d["q"] = dict(d["q"], rails=[-30, 70])
    conv = Converter(d)
    before = normalize(recording["raw"])[:100_000]
    rng = np.random.default_rng(4)
    msg = band_limited(100_000, rng, 2e6, 60.0)
    after = (before + msg / (SCALE * float(conv.std))).astype(np.complex64)
    st = {}
    out = quantize(after, 12, conv, before=before, rng=np.random.default_rng(5), stats=st)
    oi, oq = conv.to_codes(out)
    oi, oq = np.round(oi), np.round(oq)
    assert oi.min() >= -40 and oi.max() <= 60 and oq.min() >= -30 and oq.max() <= 70
    # the same draws without limits give the true clipped counts
    d2 = dict(d, i=dict(d["i"], rails=[-2048, 2047]), q=dict(d["q"], rails=[-2048, 2047]))
    free = quantize(after, 12, Converter(d2), before=before, rng=np.random.default_rng(5))
    fi, fq = Converter(d2).to_codes(free)
    fi, fq = np.round(fi), np.round(fq)
    assert st["clipped_i"] == int(np.sum((fi < -40) | (fi > 60))) > 0
    assert st["clipped_q"] == int(np.sum((fq < -30) | (fq > 70))) > 0


# --- V1j: refuses a background that is not on A's codes -------------------------------------
def test_v1j_silent_gaps_both_real_and_wrong_files_are_refused(recording):
    conv = recording["conv"]
    rng = np.random.default_rng(6)
    x = normalize(recording["raw"])[:100_000]
    msg = np.zeros(len(x), np.complex64)
    msg[1000:2000] = 0.5
    zero = np.zeros(len(x), np.complex64)                           # Level 0 silent gaps
    with pytest.raises(ValueError, match="codes"):
        quantize(zero + msg, 12, conv, before=zero, rng=rng)
    both = (x + x[::-1] * np.float32(0.7)).astype(np.complex64)     # two receivers added
    with pytest.raises(ValueError, match="codes"):
        quantize(both + msg, 12, conv, before=both, rng=rng)
    d = dict(recording["conv_d"], norm_std=recording["conv_d"]["norm_std"] * 1.37)
    with pytest.raises(ValueError, match="codes"):                  # another recording's file
        quantize(x + msg, 12, Converter(d), before=x, rng=rng)


def test_quantize_needs_the_converter_and_the_stream_before():
    x = np.zeros(10, np.complex64)
    with pytest.raises(ValueError):
        quantize(x, 12)


# --- V1k: off by default -------------------------------------------------------------------
def test_v1k_bits_zero_returns_the_input_unchanged():
    x = np.ones(10, np.complex64)
    assert quantize(x, 0) is x


# --- converter files -------------------------------------------------------------------------
def test_converter_file_is_saved_and_loaded(recording, tmp_path):
    path = save_converter(recording["conv_d"], str(tmp_path))
    conv = load_converter(str(tmp_path), "FAKE_0000_00")
    assert conv.std == recording["conv"].std and conv.mean == recording["conv"].mean
    with pytest.raises(FileNotFoundError):
        load_converter(str(tmp_path), "OTHER_0000_00")
    assert path.endswith("FAKE_0000_00.json")


def test_normalization_matches_conditioning_normalize(recording):
    m, s = normalization(recording["raw"])
    mine = ((recording["raw"] - m) / s).astype(np.complex64)
    assert np.array_equal(mine.view(np.uint64), normalize(recording["raw"]).view(np.uint64))


def test_bad_converter_files_are_refused(recording):
    d = recording["conv_d"]
    with pytest.raises(ValueError):
        Converter(dict(d, format="other"))
    with pytest.raises(ValueError):
        Converter(dict(d, norm_std=0.0))
    with pytest.raises(ValueError):
        Converter(dict(d, code_scale=1024))
    with pytest.raises(ValueError):
        Converter(dict(d, i=dict(d["i"], widths=[-1.0] + d["i"]["widths"][1:])))

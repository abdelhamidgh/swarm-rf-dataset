"""The converter files' noise values (option A, docs/validation/A6_rounding.md section 7):
measured on clean windows with the rounding taken out THROUGH THE BOXES of the uneven code table.

Cross-check of the box formula by direct simulation: known smooth noise rounded once with an even
ruler and once with the receiver's uneven ruler; the extra rounding noise from the simulation must
equal the formula's (_rounded_moments), on every real recording's own table.
"""
import glob
import os

import numpy as np
import pytest

from swarmrf.realism.converter import (_Channel, _rounded_moments, clean_noise, load_converter)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONVERTER = os.path.join(ROOT, "configs", "realism", "converter")
NAMES = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(CONVERTER, "*.json")))


def even_channel():
    return _Channel({"kmin": -3000, "widths": [1.0] * 6000, "rails": [-2048, 2047],
                     "noise_mean": 0.0, "noise_sd_analog": 1.0}, "even")


def uneven_channel():
    k = np.arange(-800, 801)
    w = np.ones(len(k))
    for e in k[k % 16 == 4]:
        j = e - k[0]
        w[j] = 0.0
        w[j - 1] += 0.5
        w[j + 1] += 0.5
    near = np.abs(k - 3) <= 40
    w[near & (k % 2 != 0)] = 0.4
    w[near & (k % 2 == 0)] = 1.6
    return _Channel({"kmin": int(k[0]), "widths": list(w), "rails": [-2048, 2047],
                     "noise_mean": 0.0, "noise_sd_analog": 1.0}, "uneven")


# --- the box formula vs direct simulation (even and uneven ruler) ----------------------------
def test_even_ruler_gives_sheppard():
    rng = np.random.default_rng(1)
    v = 3.3 + 1.2 * rng.standard_normal(2_000_000)
    ch = even_channel()
    sim = np.var(ch.code_of(v)) - np.var(v)
    assert abs(sim - 1 / 12) < 0.003
    assert abs(_rounded_moments(ch, 3.3, 1.2)[1] - 1.2 ** 2 - 1 / 12) < 0.002


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("c", ["i", "q"])
def test_box_formula_matches_simulation_on_each_real_table(name, c):
    """Smooth noise at the recording's own noise centre and spread (spread capped at 4 codes,
    where the rounding matters), rounded with its uneven table: simulated variance = formula."""
    conv = load_converter(CONVERTER, name)
    ch = conv.ch[c]
    mu, sd = ch.noise_mean, min(ch.noise_sd, 4.0)
    rng = np.random.default_rng(2)
    v = mu + sd * rng.standard_normal(2_000_000)
    k = ch.code_of(v)
    m, var = _rounded_moments(ch, mu, sd)
    assert abs(np.var(k) - var) < 0.01 * var + 0.003, (np.var(k), var)
    assert abs(np.mean(k) - m) < 0.01
    extra_even = np.var(even_channel().code_of(v)) - np.var(v)
    assert abs(extra_even - 1 / 12) < 0.01            # the textbook value holds only for even codes


# --- clean_noise: known truth ------------------------------------------------------------
def test_clean_noise_recovers_the_noise_before_rounding():
    """Noise with a known spread and a DC offset that drifts per stretch, rounded with an uneven
    table, plus a few windows holding a strong packet: the noise before rounding comes back;
    Sheppard's 1/12 (the old way) does not."""
    rng = np.random.default_rng(3)
    ch = uneven_channel()
    sd, w, nwin = 1.2, 480, 6000
    starts = np.arange(nwin) * w * 2                   # windows with gaps between them
    run = np.arange(nwin) // 50                        # 120 clean stretches
    n = starts[-1] + w
    dc = 3.0 + 0.6 * rng.standard_normal(run.max() + 1)
    vi = np.zeros(n)
    vq = np.zeros(n)
    for s, r in zip(starts, run):
        vi[s:s + w] = dc[r] + sd * rng.standard_normal(w)
        vq[s:s + w] = dc[r] + sd * rng.standard_normal(w)
    for s in starts[::500]:                            # packets nothing flagged
        vi[s:s + w] += 20 * rng.standard_normal(w)
    ci, cq = ch.code_of(vi), ch.code_of(vq)
    out = clean_noise(ci, cq, starts, run, w, {"i": ch, "q": ch})
    assert out["n_kept"] < out["n_windows"]           # the packet windows are left out
    for c in ("i", "q"):
        assert abs(out[c]["noise_sd_analog"] / sd - 1) < 0.01, out[c]
        assert out[c]["rounding_var"] > 2 / 12        # uneven codes: far above 1/12
        old = np.sqrt(out[c]["noise_sd_codes"] ** 2 - 1 / 12)
        assert old / sd - 1 > 0.03                    # Sheppard over-states the spread
    assert abs(out["i"]["noise_mean"] - dc[run].mean()) < 0.05

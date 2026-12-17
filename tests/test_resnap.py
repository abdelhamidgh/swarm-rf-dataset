"""A6 re-snap of recording B in one_real (option 4): the synthetic checks R1-R8 of
docs/validation/A6_rounding.md, section 6.

Two fake receivers with known code tables stand in for recordings A and B (A6's fake pattern: in I
every 16th code is never used plus 2 extra empty codes; in Q codes near the centre alternate half
and 1.5 widths; A's and B's patterns at different places). The smooth (analog) values are kept, so
the truth is known: B's (and, where both transmit, A's) smooth values, scaled with the true analog
factor and rounded ONCE with A's table.
"""
import numpy as np
import pytest

from swarmrf.conditioning import normalize
from swarmrf.realism.converter import (FORMAT, GRID_TOL, Converter, _Channel, analog_factor, normalization,
                                       predicted_noise_ratio, predicted_noise_terms, round_touched,
                                       snap_other_recording)

SCALE = 2048
N = 3_000_000
DC_A, SD_A = (11.3, 15.7), 2.5
DC_B, SD_B = (40.2, -25.6), 0.8
A_BURST = (1_000_000, 1_800_000, 25.0)                   # start, end, spread per channel (codes)
B_BURSTS = ((1_500_000, 2_500_000, 8.0), (2_700_000, 2_900_000, 3.0))
TV_MAX, MIN_TRUTH_COUNT = 0.02, 100                      # R8


# --- the fake receivers ------------------------------------------------------------------
def widths(empty_mod, extra, q_centre):
    k = np.arange(-800, 801)
    wi = np.ones(len(k))
    for e in list(k[k % 16 == empty_mod]) + list(extra):
        j = e - k[0]
        wi[j] = 0.0
        wi[j - 1] += 0.5
        wi[j + 1] += 0.5
    wq = np.ones(len(k))
    near = np.abs(k - q_centre) <= 60
    wq[near & (k % 2 != 0)] = 0.5
    wq[near & (k % 2 == 0)] = 1.5
    return int(k[0]), wi, wq


def channel_dict(kmin, w, rails, mean, sd):
    return {"kmin": kmin, "widths": [float(v) for v in w], "rails": list(rails),
            "noise_mean": float(mean), "noise_sd_analog": float(sd)}


def converter(name, raw, table, dc, sd, rails=(-2048, 2047)):
    kmin, wi, wq = table
    m, s = normalization(raw)
    return Converter({"format": FORMAT, "recording": name, "bits": 12, "code_scale": SCALE,
                      "norm_mean": [float(np.real(m)), float(np.imag(m))], "norm_std": float(s),
                      "i": channel_dict(kmin, wi, rails, dc[0], sd),
                      "q": channel_dict(kmin, wq, rails, dc[1], sd)}, where=name)


def adc(table, v, rails=(-2048, 2047)):
    """Smooth complex values (codes) -> whole codes, through a fake table."""
    kmin, wi, wq = table
    ki = np.clip(_Channel(channel_dict(kmin, wi, rails, 0, 1), "i").code_of(v.real), *rails)
    kq = np.clip(_Channel(channel_dict(kmin, wq, rails, 0, 1), "q").code_of(v.imag), *rails)
    return ki, kq


def to_raw(ki, kq):
    return (ki.astype(np.float32) / SCALE + 1j * (kq.astype(np.float32) / SCALE)).astype(np.complex64)


def cnoise(n, rng, sd):
    return sd * (rng.standard_normal(n) + 1j * rng.standard_normal(n))


TABLE_A = widths(4, (-50, 77), 16)
TABLE_B = widths(14, (-37, 61), -20)


@pytest.fixture(scope="module")
def pair():
    rng = np.random.default_rng(11)
    a_s = (DC_A[0] + 1j * DC_A[1]) + cnoise(N, rng, SD_A)
    b_s = (DC_B[0] + 1j * DC_B[1]) + cnoise(N, rng, SD_B)
    mx = np.zeros(N, bool)
    my = np.zeros(N, bool)
    s, e, sd = A_BURST
    a_s[s:e] += cnoise(e - s, rng, sd)
    mx[s:e] = True
    for s, e, sd in B_BURSTS:
        b_s[s:e] += cnoise(e - s, rng, sd)
        my[s:e] = True
    raw_a, raw_b = to_raw(*adc(TABLE_A, a_s)), to_raw(*adc(TABLE_B, b_s))
    conv_a = converter("A", raw_a, TABLE_A, DC_A, SD_A)
    conv_b = converter("B", raw_b, TABLE_B, DC_B, SD_B)
    x, y = normalize(raw_a), normalize(raw_b)
    quiet = ~mx & ~my
    floor_x = float(np.mean(np.abs(x[quiet].astype(np.complex128)) ** 2))
    floor_y = float(np.mean(np.abs(y[quiet].astype(np.complex128)) ** 2))
    s40 = np.sqrt(floor_x / floor_y)
    bg = x.copy()                                        # PR 40's one_real background
    only_b, both = ~mx & my, mx & my
    bg[only_b] = y[only_b] * s40
    bg[both] += y[both] * s40
    # the truth: smooth values, true analog factor, rounded once with A's table
    f = analog_factor(conv_a, conv_b)
    ua, ub = SCALE * float(conv_a.std), SCALE * float(conv_b.std)
    # each receiver's own offset (DC) is its quiet noise's centre: B's is taken out, A's put in
    v = (b_s - complex(*DC_B)) * (f * ua / ub)
    v = np.where(mx, a_s + v, v + complex(*DC_A))
    ti, tq = adc(TABLE_A, v[my])
    return dict(a_s=a_s, b_s=b_s, x=x, y=y, mx=mx, my=my, conv_a=conv_a, conv_b=conv_b, bg=bg,
                floor_x=floor_x, floor_y=floor_y, s40=s40, f=f, truth=(ti, tq))


def snap(p, seed=4, **kw):
    kw.setdefault("conv_b", p["conv_b"])
    conv_b = kw.pop("conv_b")
    return snap_other_recording(p["bg"], p["x"], p["y"], p["mx"], p["my"], p["conv_a"], conv_b,
                                np.random.default_rng(seed), floor_x=p["floor_x"],
                                floor_y=p["floor_y"], **kw)


@pytest.fixture(scope="module")
def ours(pair):
    return snap(pair)


def codes_of(conv, iq):
    ci, cq = conv.to_codes(iq)
    return ci, cq


def tv_and_extra(ours_k, truth_k):
    lo = int(min(ours_k.min(), truth_k.min()))
    hi = int(max(ours_k.max(), truth_k.max()))
    a = np.bincount((ours_k - lo).astype(np.int64), minlength=hi - lo + 1)
    b = np.bincount((truth_k - lo).astype(np.int64), minlength=hi - lo + 1)
    tv = 0.5 * np.abs(a / a.sum() - b / b.sum()).sum()
    extra = int(np.sum((b >= MIN_TRUTH_COUNT) & (a == 0)))
    return float(tv), extra


def r8(pair, out):
    ci, cq = codes_of(pair["conv_a"], out[pair["my"]])
    res = [tv_and_extra(np.round(c), t) for c, t in zip((ci, cq), pair["truth"])]
    ok = all(tv <= TV_MAX and extra == 0 for tv, extra in res)
    return ok, res


# --- R1, R2, R5: on A's codes, never on empty codes, the rest untouched -------------------
def test_r1_b_region_sits_on_a_codes(pair, ours):
    out, st = ours
    ci, cq = codes_of(pair["conv_a"], out[pair["my"]])
    on = (np.abs(ci - np.round(ci)) <= GRID_TOL) & (np.abs(cq - np.round(cq)) <= GRID_TOL)
    assert on.mean() >= 0.9999
    assert on.all() and st["on_grid_share"] == 1.0
    # PR 40's background is not (this is the clash being fixed)
    ci, cq = codes_of(pair["conv_a"], pair["bg"][pair["my"]])
    assert ((np.abs(ci - np.round(ci)) <= GRID_TOL) & (np.abs(cq - np.round(cq)) <= GRID_TOL)).mean() < 0.1


def test_r2_no_b_sample_on_a_empty_codes(pair, ours):
    out, st = ours
    ci, cq = codes_of(pair["conv_a"], out[pair["my"]])
    for c, k in (("i", ci), ("q", cq)):
        empty = pair["conv_a"].ch[c].empty
        assert int(np.isin(np.round(k), list(empty)).sum()) == 0 if empty else True
    assert len(pair["conv_a"].ch["i"].empty) > 100            # the check has empty codes to hit
    assert st["on_empty_code"] == 0


def test_r5_every_other_sample_is_bit_identical(pair, ours):
    out, st = ours
    keep = ~pair["my"]
    assert out.dtype == np.complex64 and len(out) == len(pair["bg"])
    assert np.array_equal(out[keep].view(np.float32), pair["bg"][keep].view(np.float32))
    assert np.array_equal(out[keep].view(np.float32), pair["x"][keep].view(np.float32))
    assert st["n_region"] == int(pair["my"].sum())
    assert st["n_both"] == int((pair["mx"] & pair["my"]).sum()) > 0
    assert st["n_runs_b"] == 2 and st["n_runs_both"] == 1


def test_same_seed_same_output_and_own_stream(pair, ours):
    out2, _ = snap(pair)
    assert np.array_equal(out2.view(np.float32), ours[0].view(np.float32))
    out3, _ = snap(pair, seed=5)
    assert not np.array_equal(out3, ours[0])


# --- R3: B's noise change = predicted; B's floor = A's floor ------------------------------
def test_r3_noise_change_matches_the_prediction_and_a_floor(pair):
    """Function-level: the re-snap on all of B's quiet time (B's mask off; segments = its quiet
    runs). Before = B's codes times the analog factor; after = re-snapped."""
    p, f = pair, pair["f"]
    quiet_b = ~p["my"]
    before = (p["y"] * np.float32(f)).astype(np.complex64)
    out, _ = snap_other_recording(before, p["x"], p["y"], np.zeros(N, bool), quiet_b,
                                  p["conv_a"], p["conv_b"], np.random.default_rng(4))

    def pw(z):
        z = z[quiet_b].astype(np.complex128)
        return float(np.mean(np.abs(z - z.mean()) ** 2))

    measured = 10 * np.log10(pw(out) / pw(before))
    predicted = 10 * np.log10(predicted_noise_ratio(p["conv_a"], p["conv_b"], f))
    assert abs(measured - predicted) <= 0.03, (measured, predicted)
    assert abs(predicted) > 0.1                       # the change is there to be predicted
    quiet_a = ~p["mx"]
    za = p["x"][quiet_a].astype(np.complex128)
    floor_a = float(np.mean(np.abs(za - za.mean()) ** 2))
    assert abs(10 * np.log10(pw(out) / floor_a)) <= 0.1


# --- R4 (synthetic part): gaps unchanged, B's floor near A's ------------------------------
def test_r4_gap_samples_unchanged(pair, ours):
    out, _ = ours
    gaps = ~pair["mx"] & ~pair["my"]
    assert np.array_equal(out[gaps], pair["bg"][gaps])


# --- R6: clipping counted --------------------------------------------------------------
def test_r6_clipping_is_counted(pair):
    p = pair
    rails = (-40, 60)
    conv_a = converter("A", to_raw(*adc(TABLE_A, p["a_s"])), TABLE_A, DC_A, SD_A, rails=rails)
    out, st = snap_other_recording(p["bg"], p["x"], p["y"], p["mx"], p["my"], conv_a, p["conv_b"],
                                   np.random.default_rng(4))
    ci, cq = (np.round(c) for c in codes_of(conv_a, out[p["my"]]))
    assert ci.min() >= rails[0] and ci.max() <= rails[1] and cq.min() >= rails[0] and cq.max() <= rails[1]
    # the truth's clipped count (same smooth values, A's table without limits)
    f = analog_factor(conv_a, p["conv_b"])
    ua, ub = SCALE * float(conv_a.std), SCALE * float(p["conv_b"].std)
    v = (p["b_s"] - complex(*DC_B)) * (f * ua / ub)
    v = np.where(p["mx"], p["a_s"] + v, v + complex(*DC_A))[p["my"]]
    ti, tq = adc(TABLE_A, v)
    for c, t in (("i", ti), ("q", tq)):
        true = int(np.sum((t < rails[0]) | (t > rails[1])))
        assert true > 1000
        assert abs(st[f"clipped_{c}"] - true) <= 5 * np.sqrt(true), (c, st[f"clipped_{c}"], true)
    assert st["clipped"] >= max(st["clipped_i"], st["clipped_q"])
    assert st["b_at_own_limits"] == 0


def test_r6_b_samples_at_their_own_limits_are_counted(pair):
    p = pair
    rails = (-3, 80)
    raw_b = to_raw(*adc(TABLE_B, p["b_s"], rails))
    conv_b = converter("B", raw_b, TABLE_B, DC_B, SD_B, rails=rails)
    y = normalize(raw_b)
    ki, kq = conv_b.to_codes(y[p["my"]])
    true = int(np.sum((np.round(ki) <= rails[0]) | (np.round(ki) >= rails[1]))
               + np.sum((np.round(kq) <= rails[0]) | (np.round(kq) >= rails[1])))
    assert true > 1000
    _, st = snap_other_recording(p["bg"], p["x"], y, p["mx"], p["my"], p["conv_a"], conv_b,
                                 np.random.default_rng(4))
    assert st["b_at_own_limits"] == true


# --- R7: a wrong file stops it --------------------------------------------------------------
def test_r7_wrong_b_file_raises(pair):
    with pytest.raises(ValueError, match="wrong converter file"):
        snap(pair, conv_b=pair["conv_a"])                # A's file given as B's
    other = converter("C", to_raw(*adc(TABLE_B, pair["b_s"][::-1] * 1.3)), TABLE_B, DC_B, SD_B)
    with pytest.raises(ValueError, match="wrong converter file"):
        snap(pair, conv_b=other)


def test_r7_wrong_a_file_raises(pair):
    p = pair
    with pytest.raises(ValueError, match="wrong converter file"):
        snap_other_recording(p["bg"], p["x"], p["y"], p["mx"], p["my"], p["conv_b"], p["conv_b"],
                             np.random.default_rng(4))


# --- R8: known truth, and the broken versions fail ------------------------------------------
def test_r8_code_use_matches_the_truth(pair, ours):
    ok, res = r8(pair, ours[0])
    assert ok, res
    assert res[0][0] < TV_MAX / 2 and res[1][0] < TV_MAX / 2


def test_r8_factors_reported(pair, ours):
    _, st = ours
    assert st["factor_analog"] == pytest.approx(pair["f"])
    assert st["factor_used"] == st["factor_analog"]
    assert st["factor_pr40"] == pytest.approx(pair["s40"])
    assert st["factor_codes"] == pytest.approx(SD_A / SD_B, rel=1e-6)
    assert abs(st["factor_pr40"] / st["factor_analog"] - 1) > 0.04   # the scenario tells them apart


@pytest.mark.parametrize("broken", ["a_quiet_noise_prior", "b_pr40_factor", "c_no_fill_in"])
def test_r8_broken_versions_fail(pair, broken):
    kw = {"a_quiet_noise_prior": {"fill": "quiet"},
          "b_pr40_factor": {"factor": pair["s40"]},
          "c_no_fill_in": {"fill": "none"}}[broken]
    out, _ = snap(pair, **kw)
    ok, res = r8(pair, out)
    assert not ok, (broken, res)


def test_r8_broken_d_wrong_b_file_fails(pair):
    with pytest.raises(ValueError):
        snap(pair, conv_b=pair["conv_a"])


# --- with quantize: the lock passes after the re-snap, refuses PR 40's background ----------
def test_quantize_lock_passes_after_resnap_and_refuses_before(pair, ours):
    p = pair
    out, _ = ours
    msg = np.zeros(N, np.complex64)
    s = 400_000                                        # a message in a gap (A only)
    msg[s:s + 50_000] = cnoise(50_000, np.random.default_rng(3), 0.3).astype(np.complex64)
    after = (out + msg).astype(np.complex64)
    st = {}
    q = round_touched(after, out, p["conv_a"], np.random.default_rng(7), stats=st)
    assert st["touched"] > 40_000
    ci, cq = codes_of(p["conv_a"], q)
    assert np.all(np.abs(ci - np.round(ci)) <= GRID_TOL) and np.all(np.abs(cq - np.round(cq)) <= GRID_TOL)
    with pytest.raises(ValueError, match="sit on recording"):
        round_touched((p["bg"] + msg).astype(np.complex64), p["bg"], p["conv_a"], np.random.default_rng(7))


def test_bad_inputs(pair):
    p = pair
    with pytest.raises(ValueError):
        snap(pair, fill="nonsense")
    with pytest.raises(ValueError):
        snap_other_recording(p["bg"], p["x"][:10], p["y"], p["mx"], p["my"], p["conv_a"], p["conv_b"],
                             np.random.default_rng(0))
    empty, st = snap_other_recording(p["bg"], p["x"], p["y"], p["mx"], np.zeros(N, bool),
                                     p["conv_a"], p["conv_b"], np.random.default_rng(0))
    assert np.array_equal(empty, p["bg"]) and st["n_region"] == 0


# --- wiring in run_batch ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    import os
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(root, "scripts"))
    import make_demo_corpus
    cat = make_demo_corpus.build(str(tmp_path_factory.mktemp("corpus")))
    return cat, os.path.join(root, "configs", "realism", "dummy")


@pytest.mark.parametrize("mode,bits,called", [("one_real", 12, True), ("one_real", 0, False),
                                              ("both_real", 12, False)])
def test_run_batch_calls_the_resnap_only_for_one_real_with_rounding(demo, tmp_path, monkeypatch,
                                                                     mode, bits, called):
    from swarmrf import assembly
    from swarmrf.cli import DEMO_SPS
    from swarmrf.config import Config
    cat, dummy = demo
    calls = []

    def fake_bg(x, y, mx, my, mode, zeroed=None, floor_x=None, floor_y=None):   # PR 40's formula
        n = len(zeroed)
        out = x[:n].astype(np.complex64, copy=True)
        if mode == "one_real":
            s = np.sqrt(floor_x / floor_y)
            ob, bo = ~mx[:n] & my[:n], mx[:n] & my[:n]
            out[ob] = y[:n][ob] * s
            out[bo] += y[:n][bo] * s
        else:
            out = (x[:n] + y[:n]).astype(np.complex64)
        return out

    def spy(bg, x, y, mx, my, conv_a, conv_b, rng, floor_x=None, floor_y=None):
        calls.append((conv_a, conv_b, rng.random(), floor_x, floor_y))
        return bg, {}

    monkeypatch.setattr(assembly, "build_background", fake_bg)
    monkeypatch.setattr(assembly, "snap_other_recording", spy)
    monkeypatch.setattr(assembly, "load_converter", lambda folder, name: ("conv", name))
    monkeypatch.setattr(assembly, "quantize", lambda iq, *a, **k: iq)
    cfg = Config(fs_hz=2_000_000, sps=DEMO_SPS, background_mode=mode, receiver_flaws_dir=dummy,
                 adc_bits=bits, adc_converter_dir="conv" if bits else "")
    labels, _, _ = assembly.run_batch(cat, cfg, str(tmp_path / "iq"), max_pairs=1)
    assert bool(calls) == called
    if called:
        assert len(calls) == 1
        (_, name_a), (_, name_b), first, fx, fy = calls[0]
        assert name_a != name_b and fx is not None and fy is not None
        pair_id = f"{labels['rec_a'].iloc[0]}__{labels['rec_b'].iloc[0]}"
        assert first == np.random.default_rng([assembly.pair_seed(pair_id, cfg.seed), 4]).random()


# --- DC alignment (section 8): B carries A's receiver offset, known truth ---------------------
def test_dc_alignment_puts_b_on_a_noise_centre_known_truth():
    """Each receiver adds its own constant offset (DC), its quiet noise's centre. Here both
    recordings' bursts are off-centre, so each one's overall average (normalize's zero) is several
    codes away from its noise centre. After the re-snap B's quiet noise must sit on A's noise centre
    (plus the small shift A's uneven boxes give the average), not on A's overall average; and the
    R3a model's offset term must match what is measured. The old mapping (align_dc=False) must fail."""
    rng = np.random.default_rng(23)
    n = 1_000_000
    dc_a, dc_b = (11.3, 15.7), (40.2, -25.6)
    a_s = complex(*dc_a) + cnoise(n, rng, SD_A)
    b_s = complex(*dc_b) + cnoise(n, rng, 1.2)
    a_s[:300_000] += (30 - 20j) + cnoise(300_000, rng, 10.0)          # off-centre bursts
    my = np.zeros(n, bool)
    my[500_000:800_000] = True
    b_s[my] += (-25 + 35j) + cnoise(300_000, rng, 6.0)
    conv_a = converter("A", to_raw(*adc(TABLE_A, a_s)), TABLE_A, dc_a, SD_A)
    conv_b = converter("B", to_raw(*adc(TABLE_B, b_s)), TABLE_B, dc_b, 1.2)
    y = normalize(to_raw(*adc(TABLE_B, b_s)))
    assert abs(complex(conv_a.mean) * SCALE - complex(*dc_a)) > 5      # the scenario tells them apart
    assert abs(complex(conv_b.mean) * SCALE - complex(*dc_b)) > 5
    quiet = ~my
    f = analog_factor(conv_a, conv_b)
    before = (y * np.float32(f)).astype(np.complex64)
    for align, ok in ((True, True), (False, False)):
        out, _ = snap_other_recording(before, y, y, np.zeros(n, bool), quiet, conv_a, conv_b,
                                      np.random.default_rng(5), align_dc=align)
        ci, cq = conv_a.to_codes(out[quiet])
        centre = complex(ci.mean(), cq.mean())
        on_a = abs(centre - complex(*dc_a)) <= 0.3
        assert on_a == ok, (align, centre)
        if align:
            terms = predicted_noise_terms(conv_a, conv_b, f, align_dc=True)
            z = out[quiet].astype(np.complex128)
            assert abs(np.abs(z.mean()) ** 2 / terms["dc_after"] - 1) < 0.05
            zb = before[quiet].astype(np.complex128)
            assert abs(np.abs(zb.mean()) ** 2 / terms["dc_before"] - 1) < 0.05

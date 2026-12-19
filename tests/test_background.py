"""A1 background validation (Member 4)."""

import numpy as np
import pytest

from swarmrf.realism.background import build_background


def power(x):
    return np.mean(np.abs(x.astype(np.complex128)) ** 2)


def db_ratio(a, b):
    return 10 * np.log10(a / b)


def noise(rng, n, floor):
    return (
        np.sqrt(floor / 2)
        * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    ).astype(np.complex64)


def test_v1_sample_selection():
    x = np.array([1+1j, 2+2j, 3+3j, 4+4j], dtype=np.complex64)
    y = np.array([8+8j, 6+6j, 4+4j, 2+2j], dtype=np.complex64)
    mx = np.array([False, True, False, True])
    my = np.array([False, False, True, True])

    original_x = x.copy()
    original_y = y.copy()

    out = build_background(
        x, y, mx, my, "one_real", floor_x=1.0, floor_y=4.0
    )

    expected = np.array(
        [1+1j, 2+2j, 2+2j, 5+5j], dtype=np.complex64
    )

    np.testing.assert_array_equal(out, expected)
    np.testing.assert_array_equal(x, original_x)
    np.testing.assert_array_equal(y, original_y)
    assert out.dtype == np.complex64
    assert len(out) == len(x)
    assert np.count_nonzero(mx & my) == 1


def test_v1_noise_floor_matching():
    rng = np.random.default_rng(2026)
    n = 100_000
    x = noise(rng, n, 1.0)
    y = noise(rng, n, 4.0)

    mx = np.zeros(n, dtype=bool)
    my = np.zeros(n, dtype=bool)
    my[n//2:] = True

    out = build_background(
        x, y, mx, my, "one_real", floor_x=1.0, floor_y=4.0
    )

    assert abs(db_ratio(power(out[:n//2]), 1.0)) <= 0.5
    assert abs(db_ratio(power(out[n//2:]), 1.0)) <= 0.5


def test_v1_legacy_modes():
    rng = np.random.default_rng(2026)
    x = noise(rng, 1000, 1.0)
    y = noise(rng, 1000, 4.0)
    z = np.zeros(1000, dtype=np.complex64)

    assert build_background(
        x, y, None, None, "zero", zeroed=z
    ) is z

    np.testing.assert_array_equal(
        build_background(x, y, None, None, "both_real"),
        x + y,
    )


def test_v4_disabled_level_matching():
    rng = np.random.default_rng(2026)
    n = 100_000
    x = noise(rng, n, 1.0)
    y = noise(rng, n, 4.0)

    mx = np.zeros(n, dtype=bool)
    my = np.zeros(n, dtype=bool)
    my[n//2:] = True

    good = build_background(
        x, y, mx, my, "one_real", floor_x=1.0, floor_y=4.0
    )

    broken = build_background(
        x, y, mx, my, "one_real", floor_x=1.0, floor_y=1.0
    )

    good_jump = db_ratio(
        power(good[n//2:]), power(good[:n//2])
    )
    broken_jump = db_ratio(
        power(broken[n//2:]), power(broken[:n//2])
    )

    assert abs(good_jump) <= 0.5
    assert abs(broken_jump) > 0.5


def test_v4_both_real_noise_rise():
    rng = np.random.default_rng(2026)
    x = noise(rng, 100_000, 1.0)
    y = noise(rng, 100_000, 1.0)

    out = build_background(x, y, None, None, "both_real")

    rise = db_ratio(power(out), power(x))
    expected = db_ratio(power(x) + power(y), power(x))

    assert rise > 0.5
    assert abs(rise - expected) <= 0.5


@pytest.mark.parametrize(
    "bad_floor", [None, 0.0, -1.0, np.nan, np.inf]
)
@pytest.mark.parametrize("side", ["x", "y"])
def test_invalid_floor(bad_floor, side):
    x = np.ones(10, dtype=np.complex64)
    mask = np.zeros(10, dtype=bool)

    floors = {"floor_x": 1.0, "floor_y": 1.0}
    floors[f"floor_{side}"] = bad_floor

    with pytest.raises(ValueError, match=f"floor_{side}"):
        build_background(
            x, x, mask, mask, "one_real", **floors
        )


def test_missing_masks():
    x = np.ones(10, dtype=np.complex64)

    with pytest.raises(ValueError, match="activity masks"):
        build_background(
            x, x, None, None, "one_real",
            floor_x=1.0, floor_y=1.0
        )


def test_mask_length_mismatch():
    x = np.ones(10, dtype=np.complex64)
    mx = np.zeros(9, dtype=bool)
    my = np.zeros(10, dtype=bool)

    with pytest.raises(ValueError, match="match recording lengths"):
        build_background(
            x, x, mx, my, "one_real",
            floor_x=1.0, floor_y=1.0
        )


def test_output_length():
    x = np.ones(10, dtype=np.complex64)
    mask = np.zeros(10, dtype=bool)
    z = np.zeros(6, dtype=np.complex64)

    out = build_background(
        x, x, mask, mask, "one_real",
        zeroed=z, floor_x=1.0, floor_y=1.0
    )

    np.testing.assert_array_equal(out, x[:6])


def test_invalid_output_length():
    x = np.ones(10, dtype=np.complex64)
    mask = np.zeros(10, dtype=bool)
    z = np.zeros(11, dtype=np.complex64)

    with pytest.raises(ValueError, match="output length"):
        build_background(
            x, x, mask, mask, "one_real",
            zeroed=z, floor_x=1.0, floor_y=1.0
        )

import argparse
import csv
import json
import gc
import importlib.util
import numpy as np
from pathlib import Path
from swarmrf.io import load_conditioned
from swarmrf.realism.background import build_background

parser = argparse.ArgumentParser(
    description="A1 real-recording background validation"
)
parser.add_argument("--data-root", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
root = args.data_root.resolve()

spec = importlib.util.spec_from_file_location(
    "swarmrf.realism.measure_m1",
    root / "measure_m1.py"
)
m1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m1)

pairs = [
    ("AIR_0010_00", "DIS_0010_00"),
    ("DIS_0010_01", "INS_0010_02"),
    ("INS_0010_03", "MA1_0010_00"),
    ("MA1_0010_01", "MAV_0010_00"),
    ("MAV_0010_01", "MIN_0010_00"),
    ("MIN_0010_01", "AIR_0010_01"),
]

def load(rid):
    iq, mask, meta = load_conditioned(
        str(root / "conditioned_a1" /
            f"{rid}_conditioned.npz")
    )
    with (root / "measurements" / f"{rid}.json").open(
        encoding="utf-8-sig"
    ) as f:
        floor = json.load(f)["floor_power"]

    return iq, mask.astype(bool), meta, floor

def measure(iq, mask, fs, bands=None):
    if bands is None:
        bands = m1.find_band(iq, mask, fs)

    p = m1.measure_floor(
        iq, mask,
        band_mask=bands["band_on_mask"],
        fs=fs,
        checked_mask=bands["band_checked_mask"]
    )

    if p is None or not np.isfinite(p) or p <= 0:
        raise RuntimeError("Invalid floor measurement")

    return p

def db(a, b):
    return float(10 * np.log10(a / b))

def check_pair(a, b):
    x, mx, meta, fx = load(a)
    y, my, meta_y, fy = load(b)

    fs = meta["fs_hz"]
    assert fs == meta_y["fs_hz"]

    n = min(len(x), len(y))
    x, mx = x[:n], mx[:n]
    y, my = y[:n], my[:n]

    scale = np.sqrt(fx / fy)
    active = mx | my

    out = build_background(
        x, y, mx, my,
        mode="one_real",
        floor_x=fx,
        floor_y=fy
    )

    counts = np.zeros(4, dtype=np.int64)
    selection_pass = True

    for start in range(0, n, 1000000):
        end = min(start + 1000000, n)

        ma = mx[start:end]
        mb = my[start:end]

        states = [
            ~ma & ~mb,
            ma & ~mb,
            ~ma & mb,
            ma & mb
        ]

        counts += [np.count_nonzero(s) for s in states]

        expected = x[start:end].copy()
        expected[states[2]] = y[start:end][states[2]] * scale
        expected[states[3]] += y[start:end][states[3]] * scale

        if not np.allclose(
            out[start:end], expected,
            rtol=1e-6, atol=1e-7
        ):
            selection_pass = False

    selection_pass = bool(
        selection_pass and np.all(counts > 0)
        and len(out) == n
        and out.dtype == np.complex64
    )

    print("  Measuring merged gaps...", flush=True)
    gap_db = db(measure(out, active, fs), fx)
    del out
    gc.collect()

    print("  Measuring both-real control...", flush=True)
    out = build_background(
        x, y, mx, my, mode="both_real"
    )

    both_floor = measure(out, active, fs)
    both_rise = db(both_floor, fx)
    both_error = db(both_floor, fx + fy)

    del out, x
    gc.collect()

    print("  Measuring B before and after scaling...", flush=True)
    bands = m1.find_band(y, my, fs)

    unscaled = measure(y, my, fs, bands)
    mismatch_db = db(unscaled, fx)

    y *= scale
    scaled_db = db(measure(y, my, fs, bands), fx)

    v4a = (
        "PASS" if abs(mismatch_db) > 0.5
        else "NOT_INFORMATIVE"
    )

    v4b = (
        "PASS" if both_rise > 0.5
        and abs(both_error) <= 0.5
        else "FAIL"
    )

    passed = (
        selection_pass
        and abs(gap_db) <= 0.5
        and abs(scaled_db) <= 0.5
        and v4b == "PASS"
    )

    return {
        "recording_a": a,
        "recording_b": b,
        "samples": n,
        "floor_a": fx,
        "floor_b": fy,
        "scale": scale,
        "neither_active": int(counts[0]),
        "only_a": int(counts[1]),
        "only_b": int(counts[2]),
        "overlap": int(counts[3]),
        "selection": "PASS" if selection_pass else "FAIL",
        "gap_db": gap_db,
        "scaled_b_db": scaled_db,
        "unscaled_mismatch_db": mismatch_db,
        "v4a": v4a,
        "both_real_rise_db": both_rise,
        "both_real_error_db": both_error,
        "v4b": v4b,
        "status": "PASS" if passed else "FAIL"
    }

results = []
output = args.out.resolve()
output.parent.mkdir(parents=True, exist_ok=True)

for i, (a, b) in enumerate(pairs, 1):
    print(f"\n=== Pair {i}/6: {a} + {b} ===", flush=True)

    row = check_pair(a, b)
    results.append(row)

    with output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        writer.writeheader()
        writer.writerows(results)

    print(f"Selection: {row['selection']}")
    print(f"Gap difference: {row['gap_db']:.6f} dB")
    print(f"Scaled B difference: {row['scaled_b_db']:.6f} dB")
    print(f"Overlap samples: {row['overlap']}")
    print(f"V4a: {row['v4a']}")
    print(f"V4b: {row['v4b']}")
    print(f"Pair result: {row['status']}", flush=True)

    gc.collect()

passed = sum(r["status"] == "PASS" for r in results)

print(f"\nFINAL: {passed}/{len(pairs)} pairs passed")
print("Results saved:", output)

if passed != len(pairs):
    raise SystemExit(1)

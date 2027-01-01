import os
import json
import runpy
import numpy as np
from pathlib import Path

t = runpy.run_path("tests/test_quantize.py")

recording = t["recording"].__wrapped__()
paths = t["paths"].__wrapped__(recording)

conv = paths["conv"]
hf = t["hf_power_db"]
tv = t["tv_distance"]

oi, oq = paths["oi"], paths["oq"]
ri, rq = paths["real_i"], paths["real_q"]

grid_error = float(max(
    np.max(np.abs(oi - np.round(oi))),
    np.max(np.abs(oq - np.round(oq))),
))

noise_error = float(abs(hf(oi, oq) - hf(ri, rq)))

tv_i = float(tv(np.round(oi), ri))
tv_q = float(tv(np.round(oq), rq))

ti, tq = conv.to_codes(paths["after"])
pi = np.round(ti)

true_empty = [
    int(k) for k in np.arange(-600, 601) if k % 16 == 4
] + list(t["EXTRA_EMPTY"])

plain_empty = float(np.isin(pi.astype(int), true_empty).mean())
plain_tv = float(tv(pi, ri))

bi, bq = conv.to_codes(paths["before"])

ni = conv.ch["i"].code_of(np.round(bi) + (ti - bi))
nq = conv.ch["q"].code_of(np.round(bq) + (tq - bq))

no_fill_error = float(abs(hf(ni, nq) - hf(ri, rq)))

checks = {
    "V1b_grid": {
        "value": grid_error,
        "limit": 0.001,
        "pass": grid_error <= 0.001,
    },
    "V1g_noise": {
        "value_db": noise_error,
        "limit_db": 0.03,
        "pass": noise_error <= 0.03,
    },
    "V1h_distribution_i": {
        "value": tv_i,
        "limit": 0.005,
        "pass": tv_i <= 0.005,
    },
    "V1h_distribution_q": {
        "value": tv_q,
        "limit": 0.005,
        "pass": tv_q <= 0.005,
    },
    "negative_plain_empty": {
        "value": plain_empty,
        "pass": plain_empty > 0.01,
    },
    "negative_plain_tv": {
        "value": plain_tv,
        "pass": plain_tv > 0.005,
    },
    "negative_no_fill": {
        "value_db": no_fill_error,
        "pass": no_fill_error > 0.03,
    },
}

report = {
    "check": "A6_numeric",
    "official": False,
    "scope": "Local reproduction of original synthetic fixtures",
    "samples": int(len(oi)),
    "fixture_seeds": [1, 2, 3],
    "pass": all(c["pass"] for c in checks.values()),
    "checks": checks,
}

out = Path(os.environ["A6_RESULTS"]) / "a6_numeric_results.json"

out.write_text(json.dumps(report, indent=2), encoding="utf-8")

print(json.dumps(report, indent=2))
print("Evidence saved:", out)

raise SystemExit(0 if report["pass"] else 1)

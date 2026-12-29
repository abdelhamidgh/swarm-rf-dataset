#!/usr/bin/env python3
"""B4 echoes: the frozen validation run (rules: docs/validation/B4_echoes.md, section 1).

Known truth on the 5 real protocol message types. The delay spread is measured back blind: the
channel over the message's band from the known message and the output, the delays by a matrix
pencil, the gains by least squares; the drawn taps are never used. Messages are put between zeros,
so no echo is cut off in the measurement.

  python scripts/validate_echoes.py                (writes docs/validation/B4_echoes_evidence.json)
"""
import argparse
import json
import os
import random
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from swarmrf.config import Config                                            # noqa: E402
from swarmrf.protocol.messages import MsgType, make_random_message           # noqa: E402
from swarmrf.realism import MessageChain                                     # noqa: E402
from swarmrf.scenario import ScenarioChannel                                 # noqa: E402
from swarmrf.scenario.fading import apply_echoes, delay_spread, echo_taps    # noqa: E402
from swarmrf.synthesis import _qpsk_shape                                    # noqa: E402

FS = 60e6
SEED = 20261224
SPREADS_NS = (10.0, 30.0, 50.0, 100.0, 150.0)
K_DB = (10.0, 15.0)
GUARD = 16384             # zeros on both sides in the measurement
NFFT = 2 ** 17
STEP = 104                # the measurement uses every 104th FFT bin (47.6 kHz) ...
N_FREQ = 81               # ... 81 of them: +-1.9 MHz, inside the message's own band (+-2.03 MHz)


def messages(rng):
    """{type name: unit-power complex64 message} for the 5 types."""
    cfg, out = Config(), {}
    for mt in MsgType:
        msg = make_random_message(mt, random.Random(int(rng.integers(2 ** 31))), 1, 2, 0)
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        out[mt.value] = _qpsk_shape(bits, cfg.sps, cfg.rrc_beta).astype(np.complex64)
    return out


def power_db(x):
    return float(10 * np.log10(np.mean(np.abs(np.asarray(x, np.complex128)) ** 2)))


def through(x, taps):
    """The message between zeros, through the echoes (None = off), in double precision: at 10 ns the
    paths are so close that single-precision rounding alone moves the measured spread by up to 2 ns."""
    return apply_echoes(np.pad(x, GUARD).astype(np.complex128), taps, FS)


def channel(x, y):
    """(f in Hz, H) at N_FREQ evenly spaced frequencies over the message's band."""
    if len(y) != len(x) + 2 * GUARD or len(y) > NFFT:
        raise ValueError("y must be through(x, taps)")
    bins = (np.arange(N_FREQ) - N_FREQ // 2) * STEP
    fx = np.fft.fft(np.pad(x, GUARD).astype(np.complex128), NFFT)
    return bins * FS / NFFT, np.fft.fft(y, NFFT)[bins] / fx[bins]


def measured_spread_ns(x, y, paths=3):
    """Delay spread (ns) of the channel between x and y, without knowing the taps."""
    f, h = channel(x, y)
    m = N_FREQ // 2
    hank = np.array([h[i:i + m + 1] for i in range(N_FREQ - m)])
    # always `paths` paths (a path that is not there gets a gain near 0); cutting by a noise
    # threshold instead dropped a real, close echo at 10 ns now and then
    v = np.linalg.svd(hank, full_matrices=False)[2][:paths].T
    z = np.linalg.eigvals(np.linalg.pinv(v[:-1]) @ v[1:])
    t = -np.angle(z) / (2 * np.pi * (f[1] - f[0]))
    a = np.exp(-2j * np.pi * f[:, None] * t[None, :])
    g = np.linalg.lstsq(a, h, rcond=None)[0]
    return delay_spread(t, g) * 1e9


def measured_delay(x, y):
    """Delay (samples) from the phase slope of the channel."""
    f, h = channel(x, y)
    return float(-np.polyfit(f, np.unwrap(np.angle(h)), 1)[0] / (2 * np.pi) * FS)


def spread_ok(got, want):
    return abs(got - want) <= max(0.10 * want, 2.0)


def run(seed=SEED, n_spread=200, n_draws=10_000):
    ss = np.random.SeedSequence(seed).spawn(6)
    rng = [np.random.default_rng(s) for s in ss]
    msgs = messages(rng[0])
    names = list(msgs)
    res = {}

    err = []
    for i in range(n_draws):
        cfg = Config(echoes="taps", rician_k_db=K_DB[i % 2], echo_delay_spread_ns=SPREADS_NS[i % 5])
        err.append(abs(sum(abs(g) ** 2 for _, g in echo_taps(cfg, rng[1], FS)) - 1))
    res["B4-a"] = {"worst_error": max(err), "draws": n_draws, "pass": max(err) <= 1e-6}

    rows, off = [], []
    base = {n: measured_spread_ns(x, through(x, None)) for n, x in msgs.items()}
    for k in K_DB:
        for ds in SPREADS_NS:
            cfg = Config(echoes="taps", rician_k_db=k, echo_delay_spread_ns=ds)
            got = []
            for i in range(n_spread):
                x = msgs[names[i % len(names)]]
                got.append(measured_spread_ns(x, through(x, echo_taps(cfg, rng[2], FS))))
            ok = [spread_ok(g, ds) for g in got]
            rows.append({"k_db": k, "set_ns": ds, "min_ns": min(got), "median_ns": float(np.median(got)),
                         "max_ns": max(got), "n": len(got), "share_ok": float(np.mean(ok)), "pass": all(ok)})
    for ds in SPREADS_NS:
        off.append({"set_ns": ds, "measured_ns": max(base.values()),
                    "rule_passes": any(spread_ok(b, ds) for b in base.values())})
    res["B4-b"] = {"rows": rows, "pass": all(r["pass"] for r in rows)}
    res["B4-g"] = {"rows": off, "pass": not any(r["rule_passes"] for r in off)}

    rows = [{"set": d, "type": n, "measured": measured_delay(x, through(x, [(d, 1.0)]))}
            for d in (0.3, 0.5, 2.7) for n, x in msgs.items()]
    worst = max(abs(r["measured"] - r["set"]) for r in rows)
    res["B4-c"] = {"worst_error_samples": worst, "pass": worst <= 0.05}

    worst = max(float(np.max(np.abs(apply_echoes(x, [(0.0, 1.0)], FS) - x))) for x in msgs.values())
    res["B4-d"] = {"worst_error": worst, "pass": worst <= 1e-6}

    d_db = []
    for i in range(n_draws):
        cfg = Config(echoes="taps", rician_k_db=K_DB[i % 2], echo_delay_spread_ns=SPREADS_NS[i % 5])
        x = msgs[names[int(rng[3].integers(len(names)))]]
        d_db.append(abs(power_db(apply_echoes(x, echo_taps(cfg, rng[3], FS), FS)) - power_db(x)))
    res["B4-e"] = {"worst_change_db": max(d_db), "messages": n_draws, "pass": max(d_db) <= 0.05}

    def chain(channel_on, **kw):
        cfg = Config(msg_power=2.0, freq_shift_ppm=20.0, **kw)
        ch = ScenarioChannel(cfg, FS, rng=np.random.default_rng([seed, 1])) if channel_on else None
        c = MessageChain(cfg, FS, rng=np.random.default_rng([seed, 2]), channel=ch)
        return [c.apply(x, 1 + i % 2, dst_id=2 - i % 2, start=0) for i, x in enumerate(msgs.values())]
    before, off_, on = chain(False), chain(True), chain(True, echoes="taps")
    same_off = all(np.array_equal(a, b) and ia == ib for (a, ia), (b, ib) in zip(before, off_))
    same_on = all(ia == ib and not np.array_equal(a, b) and abs(power_db(a) - power_db(b)) <= 0.05
                  for (a, ia), (b, ib) in zip(off_, on))
    res["B4-h"] = {"off_bit_identical": same_off, "on_changes_only_the_shape": same_on,
                   "pass": same_off and same_on}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "validation", "B4_echoes_evidence.json"))
    a = ap.parse_args(argv)

    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    ev = {"commit": git("rev-parse", "--short", "HEAD"),
          "uncommitted_changes": bool(git("status", "--porcelain", "--untracked-files=no")),
          "seed": SEED, "results": run()}
    ev["verdict"] = "PASS" if all(r["pass"] for r in ev["results"].values()) else "FAIL"
    for k, r in ev["results"].items():
        print(k, "PASS" if r["pass"] else "FAIL", {x: y for x, y in r.items() if x not in ("rows", "pass")})
        for row in r.get("rows", []):
            print("   ", row)
    print("verdict:", ev["verdict"], "| commit", ev["commit"], "| uncommitted:", ev["uncommitted_changes"])
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(ev, fh, indent=1)
        fh.write("\n")
    return ev


if __name__ == "__main__":
    main()

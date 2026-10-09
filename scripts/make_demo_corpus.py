#!/usr/bin/env python3
"""Fabricate a tiny stand-in corpus so the pipeline runs without the ~1 GB
real DroneDetect files. Writes a few conditioned .npz + a corpus_catalog.csv
and exposes CATALOG_PATH for the `swarmrf demo` command.
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from swarmrf.conditioning import normalize, activity_mask   # noqa: E402
from swarmrf import io as sio                                # noqa: E402

FS, FC, DUR_S = 2_000_000, 2.4375e9, 0.30
# 8 recordings (two of the same model) so the recording-level split can make
# train/val/test and the cross-check has pairs that share no recording.
DRONES = [("DEMO_Air", 55_000), ("DEMO_Mavic", 80_000), ("DEMO_Phantom", 30_000),
          ("DEMO_Inspire", 120_000), ("DEMO_Mini", 95_000), ("DEMO_Mavic2", 65_000),
          ("DEMO_Parrot", 140_000), ("DEMO_Mavic", 82_000)]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo_corpus")


def _bursty(fs, dur_s, tone_hz, rng):
    n = int(fs * dur_s)
    iq = (rng.normal(0, 0.02, n) + 1j * rng.normal(0, 0.02, n)).astype(np.complex64)
    t = np.arange(n) / fs
    pos = 0
    while pos < n:
        burst = rng.integers(int(0.004 * fs), int(0.012 * fs))
        gap = rng.integers(int(0.006 * fs), int(0.020 * fs))
        a, b = pos, min(pos + burst, n)
        iq[a:b] += (0.5 * np.exp(1j * 2 * np.pi * tone_hz * t[a:b])).astype(np.complex64)
        pos = b + gap
    return iq


def build(out=OUT):
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(1)
    rows = []
    for name, tone in DRONES:
        iq = normalize(_bursty(FS, DUR_S, tone, rng))
        mask = activity_mask(iq, FS)
        meta = {"fs_hz": FS, "fc_hz": FC, "drone": name,
                "condition": "clean", "source_file": f"{name}.dat"}
        npz = os.path.join(out, f"drone{name}_{len(rows)}_conditioned.npz")
        sio.save_conditioned(npz, iq, mask, meta)
        rows.append({"drone_model": name, "condition": "clean",
                     "source_file": f"{name}.dat", "conditioned_npz_path": npz,
                     "fs_hz": FS, "fc_hz": FC, "duration_s": len(iq) / FS,
                     "activity_fraction": float(mask.mean())})
    catalog = os.path.join(out, "corpus_catalog.csv")
    sio.write_catalog(catalog, rows)
    return catalog


CATALOG_PATH = None
if __name__ == "__main__":
    CATALOG_PATH = build()
    print(f"demo corpus -> {CATALOG_PATH} ({len(DRONES)} recordings, "
          f"{len(DRONES)*(len(DRONES)-1)//2} pairs)")

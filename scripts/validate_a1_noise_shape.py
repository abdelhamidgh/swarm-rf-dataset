import argparse
import gc
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import welch

from swarmrf.io import load_conditioned
from swarmrf.realism import measure
from swarmrf.realism.gates import suggest_block, MIN_BLOCKS, Z95

NFFT = 256
SEED = 2026
N_BOOT = 1000
EPS = 1e-12

REFERENCE_PAIRS = [
    ("AIR_0010_00", "AIR_0010_01"),
    ("DIS_0010_00", "DIS_0010_01"),
    ("INS_0010_02", "INS_0010_03"),
    ("MA1_0010_00", "MA1_0010_01"),
    ("MAV_0010_00", "MAV_0010_01"),
    ("MIN_0010_00", "MIN_0010_01"),
]

A1_PAIRS = [
    ("AIR_0010_00", "DIS_0010_00"),
    ("DIS_0010_01", "INS_0010_02"),
    ("INS_0010_03", "MA1_0010_00"),
    ("MA1_0010_01", "MAV_0010_00"),
    ("MAV_0010_01", "MIN_0010_00"),
    ("MIN_0010_01", "AIR_0010_01"),
]


def normalize_psd(p):
    p = np.asarray(p, dtype=np.float64)
    if not np.all(np.isfinite(p)) or np.any(p < 0):
        raise ValueError("Invalid PSD")
    mean = p.mean(axis=-1, keepdims=True)
    if np.any(mean <= 0):
        raise ValueError("Zero PSD")
    return np.maximum(p / mean, EPS)


def spectral_distance(a, b):
    a = normalize_psd(a)
    b = normalize_psd(b)
    if a.shape != b.shape:
        raise ValueError("PSD shape mismatch")
    diff = 10 * np.log10(a / b)
    return np.sqrt(np.mean(diff ** 2, axis=-1))


def window_psd(samples, fs):
    _, p = welch(
        samples,
        fs=fs,
        window="hann",
        nperseg=NFFT,
        noverlap=NFFT // 2,
        detrend="constant",
        return_onesided=False,
        scaling="density",
        axis=-1,
    )
    return np.fft.fftshift(p, axes=-1)


def contiguous_runs(starts, runs, w):
    cuts = np.flatnonzero(
        (np.diff(starts) != w) |
        (np.diff(runs) != 0)
    ) + 1
    return np.split(np.arange(len(starts)), cuts)


def bootstrap_spectra(spectra, starts, runs, w, rng):
    segments = contiguous_runs(starts, runs, w)

    # Estimate dependence within each continuous stretch.
    # Use both total power and spectral-bin time series.
    lengths = []
    for idx in segments:
        if len(idx) >= 4:
            p = spectra[idx]
            lengths.append(suggest_block(p.mean(axis=1)))
            for k in range(p.shape[1]):
                lengths.append(suggest_block(p[:, k]))

    block = max(lengths, default=1)

    # Non-overlapping blocks never cross a noise gap.
    sums = []
    for idx in segments:
        for i in range(0, len(idx) - block + 1, block):
            sums.append(
                spectra[idx[i:i + block]].sum(axis=0)
            )

    if len(sums) < MIN_BLOCKS:
        raise ValueError(
            f"Only {len(sums)} valid bootstrap blocks"
        )

    sums = np.asarray(sums, dtype=np.float64)
    n = len(sums)
    draws = np.empty((N_BOOT, NFFT))

    for i in range(N_BOOT):
        counts = rng.multinomial(n, np.full(n, 1 / n))
        draws[i] = counts @ sums / (n * block)

    used_psd = sums.sum(axis=0) / (n * block)
    coverage = {
        "used_windows": int(n * block),
        "excluded_windows": int(len(spectra) - n * block),
        "coverage_pct": float(100 * n * block / len(spectra)),
        "excluded_shape_effect_db": float(
            spectral_distance(spectra.mean(axis=0), used_psd)
        ),
    }

    return draws, block, n, coverage, used_psd


def recording_psd(root, rid, rng):
    iq, mask, meta = load_conditioned(
        str(root / "conditioned_a1" /
            f"{rid}_conditioned.npz")
    )

    mask = np.asarray(mask, dtype=bool)
    fs = float(meta["fs_hz"])

    with (root / "measurements" /
          f"{rid}.json").open(encoding="utf-8-sig") as f:
        floor = float(json.load(f)["floor_power"])

    if not np.isfinite(floor) or floor <= 0:
        raise ValueError(f"{rid}: invalid floor")

    bands = measure.find_band(iq, mask, fs)
    w = int(round(measure.FLOOR_WIN_US * 1e-6 * fs))

    if w < NFFT:
        raise ValueError(f"{rid}: window too short")

    starts, runs = measure.clean_windows(
        len(iq), mask, fs,
        bands["band_on_mask"],
        bands["band_checked_mask"], w
    )

    del bands

    real_parts = []
    awgn_parts = []
    kept_starts = []
    kept_runs = []
    offsets = np.arange(w)

    for i in range(0, len(starts), 512):
        s = starts[i:i + 512]
        r = runs[i:i + 512]
        indices = s[:, None] + offsets

        valid = ~mask[indices].any(axis=1)
        indices = indices[valid]

        if not len(indices):
            continue

        x = iq[indices]
        real_parts.append(window_psd(x, fs))

        noise = (
            rng.standard_normal(x.shape)
            + 1j * rng.standard_normal(x.shape)
        ) * np.sqrt(floor / 2)

        awgn_parts.append(window_psd(noise, fs))
        kept_starts.append(s[valid])
        kept_runs.append(r[valid])

    if not real_parts:
        raise ValueError(f"{rid}: no valid noise windows")

    real = np.concatenate(real_parts)
    awgn = np.concatenate(awgn_parts)
    starts = np.concatenate(kept_starts)
    runs = np.concatenate(kept_runs)

    del iq, mask, real_parts, awgn_parts
    gc.collect()

    draws, block, n_blocks, coverage, retained_psd = bootstrap_spectra(
        real, starts, runs, w, rng
    )

    result = {
        "psd": real.mean(axis=0),
        "retained_psd": retained_psd,
        "awgn_psd": awgn.mean(axis=0),
        "draws": draws,
        "floor": floor,
        "fs": fs,
        "windows": len(real),
        "block_windows": block,
        "n_blocks": n_blocks,
        **coverage,
    }

    print(
        f"{rid}: {len(real)} windows, "
        f"block={block}, blocks={n_blocks}",
        flush=True
    )

    return result


def compare(a, b, limit=None):
    if a["fs"] != b["fs"]:
        raise ValueError("Sampling rate mismatch")

    scale = np.sqrt(a["floor"] / b["floor"])

    distance = float(spectral_distance(
        a["psd"], b["psd"] * scale ** 2
    ))

    draws = spectral_distance(
        a["draws"], b["draws"] * scale ** 2
    )

    retained_distance = float(spectral_distance(
        a["retained_psd"], b["retained_psd"] * scale ** 2
    ))

    low, high = np.percentile(draws, [2.5, 97.5])

    result = {
        "scale": float(scale),
        "distance_db": distance,
        "retained_distance_db": retained_distance,
        "ci_low_db": float(low),
        "ci_high_db": float(high),
    }

    if limit is not None:
        result.update(
            reference_limit_db=float(limit),
            effect_db=float(distance - limit),
            passed=bool(distance < limit),
        )

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    rng = np.random.default_rng(SEED)
    recordings = {}

    ids = sorted({
        rid for pair in REFERENCE_PAIRS for rid in pair
    })

    for rid in ids:
        recordings[rid] = recording_psd(
            args.data_root, rid, rng
        )
        gc.collect()

    references = []

    for a, b in REFERENCE_PAIRS:
        row = compare(recordings[a], recordings[b])
        references.append({"a": a, "b": b, **row})

    distances = [r["distance_db"] for r in references]
    limit = Z95 * np.sqrt(np.mean(np.square(distances)))

    results = []

    for a, b in A1_PAIRS:
        row = compare(
            recordings[a], recordings[b], limit
        )
        control = float(spectral_distance(
            recordings[a]["psd"],
            recordings[b]["awgn_psd"]
        ))

        row.update(
            a=a,
            b=b,
            awgn_distance_db=control,
            awgn_control=(
                "DETECTED" if control > limit
                else "NOT_INFORMATIVE"
            )
        )
        results.append(row)

        status = "PASS" if row["passed"] else "FAIL"
        print(
            f"{a} / {b}: {status}, "
            f"distance={row['distance_db']:.4f} dB, "
            f"limit={limit:.4f} dB",
            flush=True
        )

    report = {
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "seed": SEED,
        "nfft": NFFT,
        "n_boot": N_BOOT,
        "min_blocks": MIN_BLOCKS,
        "reference_limit_db": float(limit),
        "reference_pairs": references,
        "a1_pairs": results,
        "recordings": {
            rid: {
                k: v for k, v in rec.items()
                if k not in ("psd", "awgn_psd", "draws", "retained_psd")
            }
            for rid, rec in recordings.items()
        },
        "passed": all(r["passed"] for r in results),
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, allow_nan=False),
        encoding="utf-8"
    )

    print(f"Evidence: {args.out}")
    print("FINAL:", "PASS" if report["passed"] else "FAIL")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

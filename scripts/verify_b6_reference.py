"""Frozen-reference checks for B6 raw identity and conditioned integrity."""
import csv
import hashlib
import re
import platform
import subprocess
import scipy
from pathlib import Path
import numpy as np
from scripts.verify_b6_provenance import digest, specs
from swarmrf.config import Config
from swarmrf.conditioning import condition_file


REFERENCE_FIELDS = {
    "recording_id", "drone_model", "condition", "source_path",
    "bytes", "sha256", "archive_bytes", "archive_sha256",
    "archive_match",
}

CATALOG_FIELDS = {
    "drone_model", "condition", "source_file",
    "conditioned_npz_path", "fs_hz", "fc_hz",
    "duration_s", "activity_fraction",
}


def read_csv_strict(path, required_fields):
    """Reject malformed CSV structure before verifying recordings."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            fields = reader.fieldnames

            if not fields or any(not field.strip() for field in fields):
                raise ValueError("Missing or empty CSV header")

            if len(fields) != len(set(fields)):
                raise ValueError("Duplicate CSV header")

            if not required_fields.issubset(fields):
                raise ValueError("Missing required CSV columns")

            rows = []
            for row in reader:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("Invalid CSV row length")

                if any(not row[field].strip() for field in required_fields):
                    raise ValueError("Missing required CSV value")

                rows.append(row)

            return rows
    except csv.Error as exc:
        raise ValueError("Malformed CSV") from exc


def working_tree_fingerprint():
    """Fingerprint tracked changes relative to the current HEAD."""
    repo = Path(__file__).resolve().parents[1]

    diff = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--binary", "HEAD", "--"],
        cwd=repo,
    )

    return hashlib.sha256(diff).hexdigest()


def validate_reference(root, refs):
    """Validate the frozen manifest against the fixed recording selection."""
    expected = {
        name: (drone, condition, source.relative_to(root).as_posix())
        for drone, condition, name, source in specs(root)
    }

    if len(refs) != 48 or len(expected) != 48:
        raise ValueError("Invalid frozen reference count")

    identities, paths, hashes = set(), set(), set()

    for row in refs:
        name = row["recording_id"]
        path = row["source_path"]
        sha = row["sha256"]

        identity = (row["drone_model"], row["condition"], path)

        if name not in expected or identity != expected[name]:
            raise ValueError("Invalid frozen reference identity")

        if name in identities or path in paths:
            raise ValueError("Duplicate frozen reference identity or path")

        if not re.fullmatch(r"[0-9a-fA-F]{64}", sha):
            raise ValueError("Invalid frozen reference SHA256")

        if sha.lower() in hashes:
            raise ValueError("Duplicate frozen reference SHA256")

        size = int(row["bytes"])

        if size <= 0 or size % 8 != 0:
            raise ValueError("Invalid frozen reference byte count")

        if int(row["archive_bytes"]) != size:
            raise ValueError("Archive byte count mismatch")

        if row["archive_sha256"].lower() != sha.lower():
            raise ValueError("Archive SHA256 mismatch")

        if str(row["archive_match"]).strip().lower() != "true":
            raise ValueError("Archive match is not true")

        identities.add(name)
        paths.add(path)
        hashes.add(sha.lower())

    if identities != set(expected):
        raise ValueError("Incomplete frozen reference set")

    return {row["recording_id"]: row for row in refs}


def arrays_equal_exact(a, b, chunk_size=1000000):
    """Compare every element exactly without a full-size boolean array."""
    if a.shape != b.shape or a.dtype != b.dtype:
        return False

    if a.ndim != 1 or b.ndim != 1:
        return False

    return all(
        np.array_equal(a[i:i+chunk_size], b[i:i+chunk_size])
        for i in range(0, len(a), chunk_size)
    )


def check_record(root, row, reference, recondition=False):
    checks = {}
    try:
        root = root.resolve()
        source = Path(row["source_file"]).resolve()
        target = Path(row["conditioned_npz_path"]).resolve()
        expected = (root / reference["source_path"]).resolve()
        expected_target = (
            root / "conditioned_b6"
            / (reference["recording_id"] + "_conditioned.npz")
        ).resolve()

        checks["identity"] = (
            source.is_relative_to(root)
            and source == expected
            and source.stem == reference["recording_id"]
            and row["condition"] == reference["condition"]
            and row["drone_model"] == reference["drone_model"]
        )

        checks["target_identity"] = (
            target.is_relative_to(root)
            and target == expected_target
        )

        if not all(checks.values()):
            return [k for k, v in checks.items() if not v]

        with source.open("rb") as f:
            size, sha = digest(f)
        checks["raw_reference"] = size == int(reference["bytes"]) and size > 0 and size % 8 == 0 and sha.lower() == reference["sha256"].lower()

        if not checks["raw_reference"]:
            return ["raw_reference"]

        if recondition:
            cfg = Config(
                fs_hz=60000000,
                fc_hz=2437500000,
                activity_win_ms=0.2,
                activity_k=5.0,
            )

            replay_iq, replay_mask, _ = condition_file(
                str(source),
                cfg,
                reference["drone_model"],
                condition=reference["condition"],
            )

        # Project NPZ metadata is an object array. Only load trusted local outputs.
        with np.load(target, allow_pickle=True) as data:
            iq, mask, meta = data["iq"], data["mask"], data["meta"].item()
        if recondition:
            checks["replay_iq_shape"] = replay_iq.shape == iq.shape
            checks["replay_iq_dtype"] = replay_iq.dtype == iq.dtype
            checks["replay_iq_exact"] = (
                checks["replay_iq_shape"]
                and checks["replay_iq_dtype"]
                and arrays_equal_exact(replay_iq, iq)
            )

            checks["replay_mask_shape"] = replay_mask.shape == mask.shape
            checks["replay_mask_dtype"] = replay_mask.dtype == mask.dtype
            checks["replay_mask_exact"] = (
                checks["replay_mask_shape"]
                and checks["replay_mask_dtype"]
                and arrays_equal_exact(replay_mask, mask)
            )

            del replay_iq, replay_mask

        checks.update({
            "dimensions": iq.ndim == mask.ndim == 1,
            "sample_count": len(iq) == size // 8,
            "mask_length": len(mask) == len(iq),
            "iq_dtype": iq.dtype == np.complex64,
            "mask_dtype": mask.dtype == np.bool_,
            "finite_iq": all(np.isfinite(iq[i:i+1000000]).all() for i in range(0,len(iq),1000000)),
            "normalized_mean": abs(iq.mean(dtype=np.complex128)) < 1e-5,
            "normalized_variance": abs(iq.var(dtype=np.complex128).real - 1) < 1e-5,
            "fs_match": meta["fs_hz"] == float(row["fs_hz"]) == 60000000,
            "fc_match": meta["fc_hz"] == float(row["fc_hz"]) == 2437500000,
            "drone_match": meta["drone"] == row["drone_model"],
            "condition_match": meta["condition"] == row["condition"],
            "source_match": Path(meta["source_file"]).resolve() == source,
            "duration_match": abs(len(iq)/meta["fs_hz"]-float(row["duration_s"])) < 1e-10,
            "activity_match": abs(float(mask.mean())-float(row["activity_fraction"])) < 1e-10,
        })



    except Exception as exc:
        return [k for k,v in checks.items() if not v] + [f"read_error:{type(exc).__name__}"]
    return [k for k,v in checks.items() if not v]


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", type=Path, required=True)
    p.add_argument(
        "--reference",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "docs" / "validation" / "B6_raw_provenance.csv",
    )
    p.add_argument(
        "--recondition",
        action="store_true",
        help="Rerun conditioning and compare saved IQ and mask exactly",
    )
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists() or a.out.is_symlink():
        p.error("Output evidence already exists")
    root = a.data_root.resolve()
    refs = read_csv_strict(a.reference, REFERENCE_FIELDS)
    validated = validate_reference(root, refs)
    refs = {
        name: row for name, row in validated.items()
        if row["condition"] != "clean"
    }
    rows = read_csv_strict(
        root / "conditioned_b6" / "corpus_catalog.csv",
        CATALOG_FIELDS,
    )
    if len(rows)!=36 or {Path(r["source_file"]).stem for r in rows}!=set(refs):
        raise ValueError("Invalid B6 catalog set")
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).strip()

    dirty = bool(subprocess.check_output(
        ["git", "status", "--porcelain"],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).strip())

    diff_sha256 = working_tree_fingerprint()

    environment = (
        f"Python {platform.python_version()}; "
        f"NumPy {np.__version__}; "
        f"SciPy {scipy.__version__}; "
        f"{platform.system()} {platform.release()}; "
        f"{platform.machine()}"
    )

    mode = (
        "reference_replay"
        if a.recondition
        else "reference_integrity"
    )

    results=[]
    for row in rows:
        name=Path(row["source_file"]).stem
        failed=check_record(
            root, row, refs[name], recondition=a.recondition
        )
        results.append(dict(
            recording_id=name,
            status="FAIL" if failed else "PASS",
            failed_checks=";".join(failed),
            verification_mode=mode,
            code_revision=revision,
            working_tree_dirty=dirty,
            working_tree_diff_sha256=diff_sha256,
            environment=environment,
        ))
        print(name,results[-1]["status"],results[-1]["failed_checks"],flush=True)
    final_revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=Path(__file__).resolve().parents[1],
        text=True,
    ).strip()

    if final_revision != revision or working_tree_fingerprint() != diff_sha256:
        raise RuntimeError("Tracked code state changed during verification")

    with a.out.open("x",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
    passed = sum(r["status"] == "PASS" for r in results)
    print(f"Mode: {mode}")
    print(f"FINAL: {passed}/{len(results)} recordings passed")
    return int(any(r["status"] == "FAIL" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())

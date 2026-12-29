import os
import json
import hashlib
from pathlib import Path
import pandas as pd

root = Path(os.environ["A6_RESULTS"])

def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

results = {}

for mode in ("per_gap", "simulated"):
    before = root / f"before_{mode}"
    after = root / f"after_{mode}"

    b_files = {
        p.relative_to(before / "iq"): p
        for p in (before / "iq").rglob("*")
        if p.is_file()
    }

    a_files = {
        p.relative_to(after / "iq"): p
        for p in (after / "iq").rglob("*")
        if p.is_file()
    }

    same_names = b_files.keys() == a_files.keys()

    identical = sum(
        sha256(b_files[name]) == sha256(a_files[name])
        for name in b_files.keys() & a_files.keys()
    )

    b_labels = pd.read_csv(before / "labels.csv")
    a_labels = pd.read_csv(after / "labels.csv")
    b_logs = pd.read_csv(before / "insertion_log.csv")
    a_logs = pd.read_csv(after / "insertion_log.csv")

    labels_identical = b_labels.equals(a_labels)
    logs_identical = b_logs.equals(a_logs)

    labels_bytes = (
        sha256(before / "labels.csv")
        == sha256(after / "labels.csv")
    )

    logs_bytes = (
        sha256(before / "insertion_log.csv")
        == sha256(after / "insertion_log.csv")
    )

    expected_logs = 570 if mode == "per_gap" else 26

    passed = (
        same_names
        and identical == len(b_files) == len(a_files) == 400
        and labels_identical
        and logs_identical
        and labels_bytes
        and logs_bytes
        and len(b_labels) == len(a_labels) == 400
        and len(b_logs) == len(a_logs) == expected_logs
    )

    results[mode] = {
        "pass": passed,
        "iq_before": len(b_files),
        "iq_after": len(a_files),
        "iq_identical": identical,
        "same_file_names": same_names,
        "labels_identical": labels_identical,
        "logs_identical": logs_identical,
        "labels_byte_identical": labels_bytes,
        "logs_byte_identical": logs_bytes,
        "label_rows": len(b_labels),
        "log_rows": len(b_logs),
    }

report = {
    "check": "A6_V1k",
    "pass": all(r["pass"] for r in results.values()),
    "official": False,
    "scope": "Local ADC-disabled build regression",
    "before_commit": "22fcccb",
    "after_commit": "8dc2f66",
    "seed": 2026,
    "adc_bits": 0,
    "max_pairs": 1,
    "results": results,
}

path = root / "a6_v1k_results.json"
path.write_text(json.dumps(report, indent=2), encoding="utf-8")

print(json.dumps(report, indent=2))
print("Evidence saved:", path)

raise SystemExit(0 if report["pass"] else 1)

import sys
import json
import hashlib
from pathlib import Path
import pandas as pd

root = Path(sys.argv[1])
results = {}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

for mode in ("per_gap", "simulated"):
    before = root / f"before_{mode}"
    after = root / f"after_{mode}"

    x = pd.read_csv(before / "labels.csv")
    y = pd.read_csv(after / "labels.csv")

    pd.testing.assert_frame_equal(
        x.drop(columns=["overlaps_band"]),
        y.drop(columns=["overlaps_band"]),
        check_exact=True,
    )

    old = x["overlaps_band"]
    new = y["overlaps_band"]

    assert new.eq(False).all()
    assert (old.isna() | old.eq(False)).all()

    a = pd.read_csv(before / "insertion_log.csv")
    b = pd.read_csv(after / "insertion_log.csv")

    added = sorted(set(b.columns) - set(a.columns))

    assert added == ["band_on_during_msg", "overlaps_band"]

    pd.testing.assert_frame_equal(
        a, b[a.columns], check_exact=True
    )

    inserted = b["inserted"].eq(True)

    for col in added:
        assert b.loc[inserted, col].eq(False).all()

    files_a = {
        p.relative_to(before / "iq"): p
        for p in (before / "iq").rglob("*")
        if p.is_file()
    }

    files_b = {
        p.relative_to(after / "iq"): p
        for p in (after / "iq").rglob("*")
        if p.is_file()
    }

    assert len(files_a) == len(files_b) == 400
    assert files_a.keys() == files_b.keys()
    assert all(
        digest(files_a[k]) == digest(files_b[k])
        for k in files_a
    )

    results[mode] = {
        "pass": True,
        "iq_identical": len(files_a),
        "labels": len(y),
        "unknown_to_false": int(old.isna().sum()),
        "log_rows": len(b),
        "inserted_messages": int(inserted.sum()),
        "added_log_columns": added,
        "old_log_identical": True,
        "other_labels_identical": True,
    }

    print(mode, "PASS", results[mode])

report = {
    "check": "A5_V1e",
    "pass": True,
    "official": False,
    "before_commit": "ae49c6f",
    "after_commit": "f17dbe6",
    "seed": 2026,
    "max_pairs": 1,
    "scope": "Local default regression, both traffic modes",
    "results": results,
}

path = root / "a5_v1e_results.json"
path.write_text(json.dumps(report, indent=2), encoding="utf-8")

print("\nV1e: PASS")
print("Evidence saved:", path)

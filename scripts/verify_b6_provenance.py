"""Compare the fixed B6/CLEAN raw corpus against the original archive."""
import argparse
import csv
import hashlib
from pathlib import Path, PurePosixPath
import zipfile

from scripts.prepare_b6 import GROUPS, recording_specs


def digest(stream):
    h = hashlib.sha256()
    size = 0
    for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
        h.update(chunk)
        size += len(chunk)
    return size, h.hexdigest()


def specs(root):
    for drone, folder, runs in GROUPS:
        for run in runs:
            name = f"{drone}_0010_{run:02d}"
            yield drone, "clean", name, root / "FY" / folder / f"{name}.dat"
    yield from recording_specs(root)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", type=Path, required=True)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    rows = []
    with zipfile.ZipFile(a.archive) as z:
        for drone, condition, name, source in specs(a.data_root):
            matches = [i for i in z.infolist() if PurePosixPath(i.filename).name == source.name]
            if len(matches) != 1:
                raise ValueError(f"Missing or ambiguous archive entry: {name}")
            entry = matches[0]
            with source.open("rb") as f:
                size, sha = digest(f)
            with z.open(entry) as f:
                archive_size, archive_sha = digest(f)
            ok = size > 0 and size % 8 == 0 and size == archive_size == entry.file_size and sha == archive_sha
            rows.append(dict(recording_id=name, drone_model=drone, condition=condition,
                             source_path=source.relative_to(a.data_root).as_posix(),
                             bytes=size, sha256=sha, archive_entry=entry.filename,
                             archive_bytes=archive_size, archive_sha256=archive_sha,
                             archive_crc32=f"{entry.CRC:08x}", archive_match=ok))
            print(f"{len(rows)}/48 {name}: {ok}", flush=True)
    unique = len({r["sha256"] for r in rows}) == len(rows) == 48
    with a.out.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    passed = unique and all(r["archive_match"] for r in rows)
    print(f"Distinct hashes: {unique}; provenance: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

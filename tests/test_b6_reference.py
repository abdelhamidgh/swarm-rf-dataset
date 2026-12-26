import hashlib
import numpy as np
import pytest
from scripts.verify_b6_reference import check_record


@pytest.fixture
def fixture(tmp_path):
    name = "AIR_1010_00"
    source = tmp_path / "B6_raw" / "WIFI" / "AIR_FY" / (name + ".dat")
    target = tmp_path / "conditioned_b6" / (name + "_conditioned.npz")
    source.parent.mkdir(parents=True)
    target.parent.mkdir()
    iq = np.tile(np.array([1,-1,1j,-1j], dtype=np.complex64), 16)
    iq.tofile(source)
    mask = np.zeros(len(iq), dtype=bool)
    meta = dict(fs_hz=60000000,fc_hz=2437500000,drone="AIR",condition="wifi",source_file=str(source))
    row = dict(drone_model="AIR",condition="wifi",source_file=str(source),conditioned_npz_path=str(target),fs_hz=60000000,fc_hz=2437500000,duration_s=len(iq)/60000000,activity_fraction=0)
    ref = dict(recording_id=name,drone_model="AIR",condition="wifi",source_path=source.relative_to(tmp_path).as_posix(),bytes=source.stat().st_size,sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    np.savez(target,iq=iq,mask=mask,meta=np.array([meta],dtype=object))
    return tmp_path,row,ref,source,target,iq,mask,meta


@pytest.mark.parametrize("control,expected", [("valid",None),("truncated","read_error:"),("unnormalized","normalized_variance"),("swapped","identity"),("clean_substitution","raw_reference"),("dimensions","dimensions")])
def test_reference_controls(fixture,control,expected):
    root,row,ref,source,target,iq,mask,meta=fixture
    if control=="truncated":
        target.write_bytes(target.read_bytes()[:100])
    elif control=="unnormalized":
        np.savez(target,iq=iq*2,mask=mask,meta=np.array([meta],dtype=object))
    elif control=="swapped":
        row["condition"]=meta["condition"]="blue"
        np.savez(target,iq=iq,mask=mask,meta=np.array([meta],dtype=object))
    elif control=="clean_substitution":
        clean=root/"AIR_0010_00.dat"
        (iq*1j).tofile(clean)
        source.write_bytes(clean.read_bytes())
    elif control=="dimensions":
        np.savez(target,iq=iq.reshape(-1,1),mask=mask,meta=np.array([meta],dtype=object))
    failed=check_record(root,row,ref)
    if expected is None:
        assert failed==[]
    else:
        assert any(x.startswith(expected) for x in failed),failed

@pytest.mark.parametrize("control,expected", [
    ("valid", None),
    ("truncated", "read_error:"),
    ("unnormalized", "normalized_variance"),
    ("swapped", "identity"),
    ("clean_substitution", "raw_reference"),
    ("dimensions", "dimensions"),
    ("missing_raw", "read_error:"),
    ("missing_npz", "read_error:"),
])
def test_verifier_cli_controls(tmp_path, control, expected):
    import csv
    import subprocess
    import sys
    from pathlib import Path
    from scripts.verify_b6_provenance import specs

    root = tmp_path
    conditioned = root / "conditioned_b6"
    conditioned.mkdir()
    refs, rows, records = [], [], {}

    for i, (drone, condition, name, source) in enumerate(specs(root)):
        source.parent.mkdir(parents=True, exist_ok=True)
        iq = np.tile(
            np.array([1, -1, 1j, -1j], dtype=np.complex64), 16
        )
        raw = iq * np.complex64(i + 1)
        raw.tofile(source)

        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        size = source.stat().st_size

        refs.append(dict(
            recording_id=name, drone_model=drone,
            condition=condition,
            source_path=source.relative_to(root).as_posix(),
            bytes=size, sha256=sha,
            archive_bytes=size, archive_sha256=sha,
            archive_match="True"
        ))

        if condition == "clean":
            continue

        target = conditioned / (name + "_conditioned.npz")
        mask = np.zeros(len(iq), dtype=bool)
        meta = dict(
            fs_hz=60000000, fc_hz=2437500000,
            drone=drone, condition=condition,
            source_file=str(source)
        )
        row = dict(
            drone_model=drone, condition=condition,
            source_file=str(source),
            conditioned_npz_path=str(target),
            fs_hz=60000000, fc_hz=2437500000,
            duration_s=len(iq)/60000000,
            activity_fraction=0
        )
        np.savez(target, iq=iq, mask=mask,
                 meta=np.array([meta], dtype=object))
        rows.append(row)
        records[name] = (row, source, target, iq, mask, meta)

    name = "AIR_1010_00"
    row, source, target, iq, mask, meta = records[name]

    if control == "truncated":
        target.write_bytes(target.read_bytes()[:100])
    elif control == "unnormalized":
        np.savez(target, iq=iq*2, mask=mask,
                 meta=np.array([meta], dtype=object))
    elif control == "swapped":
        row["condition"] = meta["condition"] = "blue"
        np.savez(target, iq=iq, mask=mask,
                 meta=np.array([meta], dtype=object))
    elif control == "clean_substitution":
        clean = next(r for r in refs
                     if r["recording_id"] == "AIR_0010_00")
        source.write_bytes(
            (root / clean["source_path"]).read_bytes()
        )
    elif control == "dimensions":
        np.savez(target, iq=iq.reshape(-1, 1), mask=mask,
                 meta=np.array([meta], dtype=object))
    elif control == "missing_raw":
        source.unlink()
    elif control == "missing_npz":
        target.unlink()

    reference = root / "reference.csv"
    catalog = conditioned / "corpus_catalog.csv"
    out = root / "result.csv"

    for path, data in [(reference, refs), (catalog, rows)]:
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)

    result = subprocess.run(
        [sys.executable, "-m", "scripts.verify_b6_data",
         "--data-root", str(root),
         "--reference", str(reference),
         "--out", str(out)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True
    )

    assert result.returncode == (0 if expected is None else 1), (
        result.stdout, result.stderr
    )

    with out.open(encoding="utf-8") as f:
        results = list(csv.DictReader(f))

    assert len(results) == 36
    failed = [r for r in results if r["status"] == "FAIL"]

    if expected is None:
        assert failed == []
    else:
        assert len(failed) == 1
        assert failed[0]["recording_id"] == name
        assert expected in failed[0]["failed_checks"]


@pytest.fixture
def replay_corpus(tmp_path):
    import csv
    from scripts.verify_b6_provenance import specs
    from swarmrf.config import Config
    from swarmrf.conditioning import condition_file

    root = tmp_path
    conditioned = root / "conditioned_b6"
    conditioned.mkdir()

    cfg = Config(
        fs_hz=60000000,
        fc_hz=2437500000,
        activity_win_ms=0.2,
        activity_k=5.0,
    )

    refs, rows, records = [], [], {}

    for i, (drone, condition, name, source) in enumerate(specs(root)):
        source.parent.mkdir(parents=True, exist_ok=True)

        raw = np.tile(
            np.array([1, -1, 1j, -1j], dtype=np.complex64),
            30000,
        )

        raw[48000:72000] *= 20
        raw *= np.float32(i + 1)
        raw.tofile(source)

        sha = hashlib.sha256(source.read_bytes()).hexdigest()
        size = source.stat().st_size

        refs.append(dict(
            recording_id=name,
            drone_model=drone,
            condition=condition,
            source_path=source.relative_to(root).as_posix(),
            bytes=size,
            sha256=sha,
            archive_bytes=size,
            archive_sha256=sha,
            archive_match="True",
        ))

        if condition == "clean":
            continue

        iq, mask, meta = condition_file(
            str(source), cfg, drone, condition=condition
        )

        assert mask.any()
        assert not mask.all()

        target = conditioned / (name + "_conditioned.npz")

        np.savez(
            target, iq=iq, mask=mask,
            meta=np.array([meta], dtype=object)
        )

        rows.append(dict(
            drone_model=drone,
            condition=condition,
            source_file=str(source),
            conditioned_npz_path=str(target),
            fs_hz=cfg.fs_hz,
            fc_hz=cfg.fc_hz,
            duration_s=len(iq) / cfg.fs_hz,
            activity_fraction=float(mask.mean()),
        ))

        records[name] = (target, iq, mask, meta)

    catalog = conditioned / "corpus_catalog.csv"

    with catalog.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    return root, refs, records


def write_replay_reference(root, refs):
    import csv

    reference = root / "reference.csv"

    with reference.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(refs[0]))
        writer.writeheader()
        writer.writerows(refs)

    return reference


def run_replay_cli(root, reference, mode):
    import csv
    import subprocess
    import sys
    from pathlib import Path

    out = root / (mode + "_result.csv")

    command = [
        sys.executable, "-m", "scripts.verify_b6_data",
        "--data-root", str(root),
        "--reference", str(reference),
        "--out", str(out),
    ]

    if mode == "replay":
        command.append("--recondition")

    result = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=120,
    )

    rows = []

    if out.exists():
        with out.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

    return result, rows


@pytest.mark.parametrize("control,expected", [
    ("valid", None),
    ("iq_corruption", "replay_iq_exact"),
    ("mask_corruption", "replay_mask_exact"),
])
def test_deterministic_replay_controls(
    replay_corpus, control, expected
):
    root, refs, records = replay_corpus
    name = "AIR_1010_00"
    target, iq, mask, meta = records[name]

    if control == "iq_corruption":
        changed = np.roll(iq, 1)

        assert not np.array_equal(changed, iq)
        assert changed.dtype == iq.dtype
        assert changed.shape == iq.shape
        assert abs(changed.mean(dtype=np.complex128)
                   - iq.mean(dtype=np.complex128)) < 1e-10
        assert abs(changed.var(dtype=np.complex128)
                   - iq.var(dtype=np.complex128)) < 1e-10

        iq = changed

    elif control == "mask_corruption":
        changed = np.roll(mask, 1000)

        assert not np.array_equal(changed, mask)
        assert changed.dtype == mask.dtype
        assert changed.shape == mask.shape
        assert changed.sum() == mask.sum()

        mask = changed

    if control != "valid":
        np.savez(
            target, iq=iq, mask=mask,
            meta=np.array([meta], dtype=object)
        )

    reference = write_replay_reference(root, refs)

    integrity, integrity_rows = run_replay_cli(
        root, reference, "integrity"
    )

    assert integrity.returncode == 0, (
        integrity.stdout, integrity.stderr
    )
    assert len(integrity_rows) == 36
    assert all(r["status"] == "PASS" for r in integrity_rows)
    assert all(
        r["verification_mode"] == "reference_integrity"
        for r in integrity_rows
    )

    replay, replay_rows = run_replay_cli(
        root, reference, "replay"
    )

    assert replay.returncode == (
        0 if expected is None else 1
    ), (replay.stdout, replay.stderr)

    assert len(replay_rows) == 36
    assert all(
        r["verification_mode"] == "reference_replay"
        for r in replay_rows
    )

    from scripts.verify_b6_reference import working_tree_fingerprint

    fingerprint = working_tree_fingerprint()

    for evidence_row in integrity_rows + replay_rows:
        assert evidence_row["working_tree_diff_sha256"] == fingerprint
        assert len(evidence_row["code_revision"]) == 40
        assert evidence_row["working_tree_dirty"] in {"True", "False"}
        assert evidence_row["environment"]

    failed = [r for r in replay_rows if r["status"] == "FAIL"]

    if expected is None:
        assert failed == []
    else:
        assert len(failed) == 1
        assert failed[0]["recording_id"] == name
        assert expected in failed[0]["failed_checks"].split(";")


@pytest.mark.parametrize("control", [
    "invalid_sha",
    "duplicate_identity",
    "duplicate_hash",
    "archive_hash",
    "archive_size",
    "archive_match",
    "invalid_size",
    "missing_record",
    "wrong_path",
])
@pytest.mark.parametrize("mode", ["integrity", "replay"])
def test_invalid_reference_manifest(
    replay_corpus, control, mode
):
    root, refs, _ = replay_corpus

    if control == "invalid_sha":
        refs[0]["sha256"] = "not-a-sha256"
        refs[0]["archive_sha256"] = "not-a-sha256"

    elif control == "duplicate_identity":
        refs[1] = refs[0].copy()

    elif control == "duplicate_hash":
        refs[1]["sha256"] = refs[0]["sha256"].upper()
        refs[1]["archive_sha256"] = refs[1]["sha256"]

    elif control == "archive_hash":
        refs[0]["archive_sha256"] = "0" * 64

    elif control == "archive_size":
        refs[0]["archive_bytes"] += 8

    elif control == "archive_match":
        refs[0]["archive_match"] = "False"

    elif control == "invalid_size":
        refs[0]["bytes"] = 7
        refs[0]["archive_bytes"] = 7

    elif control == "missing_record":
        refs.pop()

    elif control == "wrong_path":
        refs[0]["source_path"] = "unexpected/source.dat"

    reference = write_replay_reference(root, refs)

    result, rows = run_replay_cli(root, reference, mode)

    assert result.returncode != 0
    assert rows == []
    assert "ValueError" in result.stderr


@pytest.mark.parametrize(
    "content,expected",
    [
        ("id,id\na,b\n", "Duplicate CSV header"),
        ("id\na\n", "Missing required CSV columns"),
        ("id,value\na\n", "Invalid CSV row length"),
        ("id,value\na,b,c\n", "Invalid CSV row length"),
        ("id,value\na,\n", "Missing required CSV value"),
        ('id,value\na,"broken\n', "Malformed CSV"),
        ("", "Missing or empty CSV header"),
    ],
)
def test_strict_csv_negative_controls(tmp_path, content, expected):
    from scripts.verify_b6_reference import read_csv_strict

    path = tmp_path / "input.csv"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=expected):
        read_csv_strict(path, {"id", "value"})


def test_strict_csv_valid_control(tmp_path):
    from scripts.verify_b6_reference import read_csv_strict

    path = tmp_path / "input.csv"
    path.write_text(
        "id,value,extra\na,b,c\n",
        encoding="utf-8",
    )

    assert read_csv_strict(path, {"id", "value"}) == [
        {"id": "a", "value": "b", "extra": "c"}
    ]


@pytest.mark.parametrize(
    "field,expected",
    [
        ("source_file", "identity"),
        ("conditioned_npz_path", "target_identity"),
    ],
)
def test_invalid_record_paths(fixture, field, expected):
    root, row, ref, source, target, iq, mask, meta = fixture

    row[field] = str(root / "unexpected" / "wrong_file")

    assert expected in check_record(root, row, ref)


@pytest.mark.parametrize("recondition", [False, True])
def test_raw_mismatch_rejected_before_loading(
    fixture, monkeypatch, recondition
):
    root, row, ref, source, target, iq, mask, meta = fixture

    (iq * 2).tofile(source)

    def forbidden(*args, **kwargs):
        pytest.fail("Raw mismatch must be rejected before loading")

    monkeypatch.setattr(
        "scripts.verify_b6_reference.np.load", forbidden
    )
    monkeypatch.setattr(
        "scripts.verify_b6_reference.condition_file", forbidden
    )

    assert check_record(
        root, row, ref, recondition=recondition
    ) == ["raw_reference"]


@pytest.mark.parametrize("index", [0, 3, 4, 7, 8, 9])
def test_chunked_exact_equality_detects_mismatch(index):
    from scripts.verify_b6_reference import arrays_equal_exact

    original = np.arange(10, dtype=np.complex64)
    changed = original.copy()

    assert arrays_equal_exact(original, changed, chunk_size=4)

    changed[index] += 1

    assert not arrays_equal_exact(
        original, changed, chunk_size=4
    )


def test_chunked_exact_equality_shape_and_dtype():
    from scripts.verify_b6_reference import arrays_equal_exact

    original = np.arange(10, dtype=np.complex64)

    assert not arrays_equal_exact(
        original, original[:-1], chunk_size=4
    )
    assert not arrays_equal_exact(
        original, original.astype(np.complex128), chunk_size=4
    )
    assert not arrays_equal_exact(
        original.reshape(2, 5),
        original.reshape(2, 5),
        chunk_size=4,
    )


def test_replay_not_skipped_on_integrity_failure(
    fixture, monkeypatch
):
    root, row, ref, source, target, iq, mask, meta = fixture

    np.savez(
        target,
        iq=iq * 2,
        mask=mask,
        meta=np.array([meta], dtype=object),
    )

    calls = []

    def known_replay(*args, **kwargs):
        calls.append(1)
        return iq.copy(), mask.copy(), meta.copy()

    monkeypatch.setattr(
        "scripts.verify_b6_reference.condition_file",
        known_replay,
    )

    failed = check_record(root, row, ref, recondition=True)

    assert calls == [1]
    assert "normalized_variance" in failed
    assert "replay_iq_exact" in failed


@pytest.mark.parametrize(
    "mode", ["integrity", "replay", "historical"]
)
def test_existing_evidence_is_preserved(tmp_path, mode):
    import subprocess
    import sys
    from pathlib import Path

    out = tmp_path / "existing_evidence.csv"
    original = b"existing evidence must remain unchanged"
    out.write_bytes(original)

    command = [
        sys.executable, "-m", "scripts.verify_b6_data",
        "--data-root", str(tmp_path),
        "--out", str(out),
    ]

    if mode == "replay":
        command.append("--recondition")
    elif mode == "historical":
        command.append("--historical-integrity-only")

    result = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode != 0
    assert "Output evidence already exists" in result.stderr
    assert out.read_bytes() == original


@pytest.mark.parametrize(
    "field,expected",
    [
        ("source_file", "identity"),
        ("conditioned_npz_path", "target_identity"),
    ],
)
def test_external_paths_rejected(
    fixture, monkeypatch, field, expected
):
    root, row, ref, source, target, iq, mask, meta = fixture

    data_root = root / "isolated_data_root"
    data_root.mkdir()

    import shutil

    local_source = data_root / source.relative_to(root)
    local_target = data_root / target.relative_to(root)

    local_source.parent.mkdir(parents=True)
    local_target.parent.mkdir(parents=True)

    shutil.copyfile(source, local_source)
    local_meta = meta.copy()
    local_meta['source_file'] = str(local_source)
    np.savez(local_target, iq=iq, mask=mask, meta=np.array([local_meta], dtype=object))

    row["source_file"] = str(local_source)
    row["conditioned_npz_path"] = str(local_target)

    assert check_record(data_root, row, ref) == []

    row[field] = str(
        source if field == "source_file" else target
    )

    def forbidden(*args, **kwargs):
        pytest.fail("External path must be rejected before loading")

    monkeypatch.setattr(
        "scripts.verify_b6_reference.np.load", forbidden
    )
    monkeypatch.setattr(
        "scripts.verify_b6_reference.condition_file", forbidden
    )

    assert expected in check_record(
        data_root, row, ref, recondition=True
    )


def test_working_tree_fingerprint():
    import hashlib
    import subprocess
    from pathlib import Path
    from scripts.verify_b6_reference import working_tree_fingerprint

    repo = Path(__file__).resolve().parents[1]

    diff = subprocess.check_output(
        ["git", "diff", "--no-ext-diff", "--binary", "HEAD", "--"],
        cwd=repo,
    )

    expected = hashlib.sha256(diff).hexdigest()

    assert working_tree_fingerprint() == expected
    assert len(expected) == 64

"""Frozen-reference checks for B6 raw identity and conditioned integrity."""
import csv
from pathlib import Path
import numpy as np
from scripts.verify_b6_provenance import digest, specs


def check_record(root, row, reference):
    source = Path(row["source_file"]).resolve()
    target = Path(row["conditioned_npz_path"]).resolve()
    expected = (root / reference["source_path"]).resolve()
    checks = {"identity": source == expected and source.stem == reference["recording_id"]
              and row["condition"] == reference["condition"]
              and row["drone_model"] == reference["drone_model"],
              "target_identity": target == (root / "conditioned_b6" / (reference["recording_id"] + "_conditioned.npz")).resolve()}
    try:
        with source.open("rb") as f:
            size, sha = digest(f)
        checks["raw_reference"] = size == int(reference["bytes"]) and size > 0 and size % 8 == 0 and sha == reference["sha256"]
        # Project NPZ metadata is an object array. Only load trusted local outputs.
        with np.load(target, allow_pickle=True) as data:
            iq, mask, meta = data["iq"], data["mask"], data["meta"].item()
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
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    root = a.data_root.resolve()
    with a.reference.open(encoding="utf-8-sig") as f:
        refs = list(csv.DictReader(f))
    expected = {name:(drone, condition, source.relative_to(root).as_posix()) for drone,condition,name,source in specs(root)}
    if len(refs)!=48 or len({r["sha256"] for r in refs})!=48 or {r["recording_id"]:(r["drone_model"],r["condition"],r["source_path"]) for r in refs}!=expected:
        raise ValueError("Invalid frozen reference set")
    refs = {r["recording_id"]:r for r in refs if r["condition"]!="clean"}
    with (root/"conditioned_b6"/"corpus_catalog.csv").open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    if len(rows)!=36 or {Path(r["source_file"]).stem for r in rows}!=set(refs):
        raise ValueError("Invalid B6 catalog set")
    results=[]
    for row in rows:
        name=Path(row["source_file"]).stem
        failed=check_record(root,row,refs[name])
        results.append(dict(recording_id=name,status="FAIL" if failed else "PASS",failed_checks=";".join(failed)))
        print(name,results[-1]["status"],results[-1]["failed_checks"],flush=True)
    with a.out.open("x",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(results[0])); w.writeheader(); w.writerows(results)
    return int(any(r["status"]=="FAIL" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())

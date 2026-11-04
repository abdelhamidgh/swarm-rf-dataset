"""Build and audit the two full Mavic recordings using project defaults.

Input format/sample rate follow src/run_all.py and Config, not an independent
verification of acquisition metadata. Each stage runs separately to release RAM.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from swarmrf.config import Config
from swarmrf.io import write_catalog


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", type=Path, required=True)
    ap.add_argument("--outdir", type=Path, default=ROOT / "out_real")
    args = ap.parse_args()
    out = args.outdir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    corpus = out / "conditioned"
    corpus.mkdir(exist_ok=True)
    cfg = Config()
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONUTF8="1")
    rows = []
    for filename, name in [("AIR_0001_00.dat", "DJI_Mavic_Air"), ("MA1_0001_00.dat", "DJI_Mavic_Pro")]:
        raw = (args.input_dir / filename).resolve()
        assert raw.is_file() and raw.stat().st_size % 8 == 0, f"Invalid IQ file: {raw}"
        conditioned = corpus / (name + ".npz")
        print(f"Conditioning full recording: {filename} ({raw.stat().st_size} bytes)", flush=True)
        subprocess.run([sys.executable, "-m", "swarmrf.cli", "condition", "--dat", str(raw),
                        "--drone", name, "--out", str(conditioned)], env=env, check=True)
        rows.append(dict(drone_model=name, condition="clean", source_file=str(raw),
                         conditioned_npz_path=str(conditioned), fs_hz=cfg.fs_hz, fc_hz=cfg.fc_hz,
                         duration_s=raw.stat().st_size / 8 / cfg.fs_hz, activity_fraction=""))
    catalog = out / "real_catalog.csv"
    write_catalog(catalog, rows)
    print("Building full real-recording pair", flush=True)
    subprocess.run([sys.executable,"-m","swarmrf.cli","build","--catalog",str(catalog),
                    "--outdir",str(out)],env=env,check=True)
    print("Auditing saved output", flush=True)
    subprocess.run([sys.executable,str(ROOT/"scripts/check_clean_dataset.py"),"--catalog",str(catalog),
                    "--outdir",str(out)],env=env,check=True)
    print("Full real-recording build and audit completed.",flush=True)


if __name__ == "__main__":
    main()

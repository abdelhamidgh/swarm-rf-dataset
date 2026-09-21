# swarm-rf-dataset

Generate a labeled, **simulated** multi-drone RF dataset from real single-drone
recordings. Real captures (DroneDetect) only ever contain one drone, so we
construct a swarm: make two recordings take strict turns on one channel (TDMA),
find the silent gaps, and insert synthetic drone-to-drone messages into them.

> ⚠️ The output is a **simulated** swarm, not a real over-the-air capture. It is
> intended for methodology and pipeline development, not for claims about real
> drone-swarm signals.

## Install

```bash
pip install -e .
```

## Quickstart (no real data needed)

```bash
swarmrf demo --outdir demo_out
```

Builds a tiny stand-in corpus and runs the full pipeline end to end, writing a
complete dataset (labels, ground-truth log, metadata, data card, validation).

## Real run

```bash
# 1. Clean each raw recording (Stage 1)
swarmrf condition --dat AIR_0001_00.dat --drone DJI_Mavic_Air --out air.npz
swarmrf condition --dat MA1_0001_00.dat --drone DJI_Mavic_Pro --out mavic.npz

# 2. Put the conditioned files in a catalog (corpus_catalog.csv) — see docs.
# 3. Build + validate the whole dataset across every pair (Stages 2,4,5,6)
swarmrf build --catalog corpus_catalog.csv --outdir dataset_final
```

You need **≥ 3 recordings** for a source-held-out generalization test (with only
2 you get one pair and no test split — the tool tells you).

## Pipeline (one module per stage)

```
conditioning  ->  overlay  ->  synthesis  ->  assembly  ->  validation
  Stage 1        Stage 2       Stage 4        Stage 5       Stage 6
```

Stage 3 is the message **protocol** (`swarmrf/protocol/`), consumed by synthesis.

See `docs/architecture.md` for the data contract between stages.

## Layout

```
src/swarmrf/        the package (config, io, one module per stage, cli)
configs/default.yaml  every parameter in one place
scripts/            make_demo_corpus.py
tests/              pytest (protocol round-trip, SNR reference, end-to-end)
notebooks/          conditioning walk-through
docs/               architecture, team plans, changelog
```

## Tests

```bash
pytest
```

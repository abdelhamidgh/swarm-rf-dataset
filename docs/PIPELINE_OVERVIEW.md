# What This Project Does — A Simple Overview

## The idea in one paragraph
Public drone radio datasets only ever record **one drone at a time**. We wanted
data that looks like **several drones sharing the air and talking to each other**
(a "swarm"). Since we cannot legally capture that, we **build it** from real
single-drone recordings: we make two recordings take strict turns on one channel,
find the silent moments between their transmissions, and insert short synthetic
"drone-to-drone" messages into those silences. The result is a labeled dataset
for training swarm-detection models. It is clearly documented as **simulated**.

## The pipeline, step by step

**Input:** two real single-drone recordings (from the public DroneDetect dataset).

1. **Conditioning** — Read each recording and mark exactly *when* the drone is
   transmitting versus silent. (Output: a clean signal + an on/off "activity mask".)

2. **TDMA overlay** — Make the two drones take **strict turns** on one shared
   channel (drone A in odd time-slots, drone B in even), then add them together.
   Because they never transmit at the same instant, the result is a clean
   two-drone stream. (Output: one combined signal + a record of who owns each slot.)

3. **Gap identification** — Find every stretch where **neither** drone is
   transmitting. These silent gaps are the only place we may add new signals.

4. **Message synthesis & injection** — Build small synthetic radio messages
   (a real message format: beacon, position, command, acknowledgement…), turn
   them into actual radio waveforms, and drop them into **some** of the gaps —
   at varying signal strengths, with realistic noise. We leave other gaps empty
   on purpose, so the dataset has both "message present" and "message absent"
   examples. Every insertion is logged as ground truth.

5. **Assembly & labeling** — Slice the whole stream into short, fixed-length
   examples. Each example is labeled: which drone(s) are active, and whether a
   hidden inter-drone message is present.

6. **Validation** — Check the dataset is trustworthy (see the validation report):
   label balance, and a baseline classifier that must be *learnable but not
   trivial*.

**Output:** a folder containing the labeled examples plus:
`labels.csv`, `insertion_log.csv` (ground truth), `metadata.json` (all settings),
`DATA_CARD.md` (what it is + limitations), `validation_report.md`.

## How to reproduce it (one command each)
```bash
pip install -e .            # install
swarmrf demo --outdir out   # build a full sample dataset end-to-end
pytest                      # run the automated tests (protocol, SNR, pipeline)
```

## Honest limitations (stated up front)
- It is a **simulated** swarm, not a real multi-drone capture.
- "Strict turns" (TDMA) is a simplification of how real drones share a channel.
- The inter-drone message format is our own research design, not a real
  manufacturer protocol.
- Activity labels are only as accurate as the Stage-1 transmit/silent detector.

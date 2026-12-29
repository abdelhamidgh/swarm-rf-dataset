<!-- Writer: Abdelhamid Ghannam (M3) · Project 2 draft 1, 29 Dec 2026. Sections of the other members are headings only (build_report.py STUBS). -->
<!-- Sources: src/swarmrf (branch phaseB, commit 958dfda), scripts/build_final.py, tests/. -->

# CHAPTER FIVE: RESEARCH IMPLEMENTATION

This chapter describes how the methodology of Chapter 3 is implemented. It covers the structure of the code, the way the layers are switched on and off, the two places where a message is changed (the message chain and the scenario channel), the code of the distance, shadowing and packet-loss layers, the one-command build of the final dataset, and the automated tests.

## 5.1 Structure of the Implementation

The pipeline is a Python package, swarmrf, with one module per stage of Figure 3.1 and one sub-package per phase. Table 5.1 lists its parts.

Table 5.1: Parts of the swarmrf package.

| Part | Files | Lines | Contents |
|---|---|---|---|
| Core stages (`swarmrf/`) | 13 | 2,702 | configuration, input/output, conditioning (Stage 1), overlay and gaps (Stage 2), synthesis and traffic (Stage 4), assembly and labels (Stage 5), validation and data card (Stage 6), command-line interface |
| Protocol (`swarmrf/protocol/`) | 2 | 424 | the five message types, framing, CRC-16 and the decoder |
| Phase A realism (`swarmrf/realism/`) | 13 | 3,297 | measurements, background, frequency shift, receiver flaws, loudness, 12-bit rounding, the message chain |
| Phase B scenario (`swarmrf/scenario/`) | 10 | 645 | geometry, path loss, shadowing, fading and echoes, extra noise, backgrounds, packet loss, presets, the scenario channel |
| Check scripts (`scripts/`) | 41 | 11,251 | one validation script per step, measurement scripts, the final build |
| Tests (`tests/`) | 36 | 9,944 | 1,259 automated tests |

The Phase B sub-package was first created as a skeleton (pull request #52) with one file per layer and per owner, the agreed function names, the new settings and label columns, and the gate-report template. Every function of a layer not yet built raised an error that named its owner. Each member then filled in their own file in parallel, without editing the files of the others.

## 5.2 Configuration: Every Layer Off by Default

All parameters live in one dataclass, `Config`, and one file, `configs/default.yaml`. Every Phase B layer is off by default (`distance_model: off`, `shadow_sigma_db: 0`, `fading: off`, `echoes: off`, `extra_noise_db: 0`, `background_condition: ""`, `loss_model: off`), so that the output is bit-for-bit identical to the Phase A pipeline until a layer is switched on. When the configuration is created, `Config` checks the values and refuses combinations that would be wrong:

- a value outside its valid range (for example a negative shadowing spread, or a delay spread given in seconds instead of nanoseconds);
- two-ray distance together with fading or echoes, because the ground reflection would be counted twice (Section 3.6.8);
- extra noise without the measurement files that hold each recording's noise floor, or with silent gaps.

A scenario preset (`configs/scenarios/<name>.yaml`) is merged over the base configuration by `apply_scenario(cfg, name)`, so a preset can only change values and never adds code.

## 5.3 The Message Chain and the Scenario Channel

Every synthetic message passes through the message chain (`realism/chain.py`, class `MessageChain`) before it is added to the background. Algorithm 5.1 gives the order; it is the order that makes the logged SNR exact (Section 3.5.6).

**Algorithm 5.1: One message through the chain.**

1. Ask the scenario channel for this message (Phase B, only when a layer is on): the extra SNR in dB from distance, shadowing and fading, the fading phase, and the echo taps.
2. Apply the sender's fixed frequency offset and a new carrier start phase (A3).
3. Apply the echo taps and the fading phase (B4, B3).
4. Apply the receiver flaws measured on recording A: I/Q imbalance and filter edge (A4).
5. Set the loudness last: SNR = msg_snr_db + Δ_distance + S_shadowing + F_fading, over recording A's measured noise floor (A2).
6. Return the samples and the values for the insertion log (power, SNR, frequency offset, start phase, distance, shadowing, fading).

The scenario channel (`scenario/channel.py`, class `ScenarioChannel`) holds the state of the Phase B layers for one recording pair. It has five separate random streams (geometry, shadowing, fading, echoes and loss), all derived from the pair's seed. Each drone's position is drawn from its own stream, keyed by the drone's number, so a drone's position never depends on which drone sent the first message; this fixed the ±9 dB bug found in the first B1 run (Section 3.6.1). Switching one layer on therefore never changes the random values of another layer. The channel also answers the traffic simulation's question "does node B decode this message from node A?" (`received(sender, receiver, msg_type, t)`, Section 3.6.7), which uses the link SNR between the two nodes and not the SNR at the ground receiver.

## 5.4 Distance, Shadowing and Packet Loss

The three layers are implemented as small, pure functions, so that each can be tested against hand-computed values:

- `scenario/geometry.py`: `draw_positions(cfg, rng, nodes)` draws each drone's position (distance 50–500 m, angle, altitude 30–120 m); the receiver stands at 1.5 m and the ground station at (20, 0, 1.5) m.
- `scenario/pathloss.py`: `free_space_db`, `two_ray_db` (with the Fresnel reflection coefficient for vertical polarisation and the ITU-R P.2040 ground), `path_loss_db` for the four models, and `snr_offset_db(d, cfg, h_tx_m)`, the change of SNR against the reference drone at 100 m and 60 m altitude (Equation 3.4).
- `scenario/shadowing.py`: `ShadowProcess` draws one log-normal value per link, with a fixed spread or the 3GPP altitude formula, and correlates it in time exactly (an Ornstein–Uhlenbeck bridge, so that the times may come in any order).
- `scenario/loss.py`: `q_func`, `ber_our_mapping`, `preamble_ok`, `voted_pair_ok`, `packet_error_rate(snr_db, msg_type)` (Equation 3.8) and `a2a_snr_db(d, cfg)` (Equation 3.7).

## 5.5 The One-Command Final Build

`scripts/build_final.py` builds and validates the final dataset with one command:

```
python scripts/build_final.py --raw <folder with the .dat files> --out <output folder>
```

**Algorithm 5.2: The final build.**

1. Find every DroneDetect file under the raw folder, keep the flying recordings of the chosen subset (clean by default), and leave out the files the team's rules exclude: clipped recordings, the recording with a receiver gain step, and byte copies of other files (found by their SHA-256 hash).
2. Condition every recording (Stage 1).
3. Collect the committed measurement and converter files of each recording; measure the recordings that have none with the committed measurement scripts.
4. For each version (base, countryside, city, open_field): estimate the disk space it needs and stop before a version that does not fit; build it with one seed and the same recording pairs (each recording in at most two pairs, setting `max_pairs_per_recording`, so that the dataset fits on a laptop); then validate it: label checks (no recording in two splits, no missing label for an example with a message), the audit replay, and the built-in check model.
5. Write `build_summary.json` with the commit, the seed, the SHA-256 and size of every raw file, and the results of every version.

The limit on pairs per recording is a configuration setting and not a change inside the build script, so that the audit, which replays the build from the saved configuration, replays exactly the same pairs. An earlier version limited the pairs inside the script, and the audit then failed on every limited build; this was found on a Bluetooth test build and fixed before the final build (Section 6.4).

## 5.6 Automated Tests and Review Workflow

The repository has 1,259 automated tests (`pytest -q`), which all pass on the final commit of the pipeline. For each of the author's layers they check:

- the formulas against hand-computed values (for example 80.19 dB free-space loss at 100 m);
- the random draws against their distributions (Kolmogorov–Smirnov tests);
- that the order of messages does not change any drone's position;
- that every layer switched off returns its input unchanged;
- that every scenario preset stays inside its validated ranges and runs end to end through the chain.

Work is done on one branch per layer and merged into the `phaseB` branch through a reviewed pull request. The pass rules of each step are committed before the step's code is run on data, and a second member reruns the check from a clean checkout before signing the gate report (Section 3.7). To finish the pipeline in time, some steps were merged before their validator's full rerun; Section 6.5 lists them.

## 5.7 Realism Steps of Phase A (A0, A1, A3, A4, A6)

## 5.8 Fading, Echoes and Extra Noise (B3–B5)

## 5.9 Wi-Fi and Bluetooth Backgrounds (B6)

## 5.10 Audit and Self-Check Runner

## 5.11 Detection Model Implementation

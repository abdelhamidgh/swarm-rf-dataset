# Member 3 Study Guide — Message Insertion + Labeling

Read in order. Each part is short. By the end you can explain the theory, the
method, and the code.

---

## 0. The big picture

We want a dataset of a drone **swarm**: drones talking to their controller AND
to each other. Nobody has recorded that, so we **build** it:

```
real drone recordings → combine 2 drones → find silent gaps → [YOU] insert messages → [YOU] cut + label
                        (they may overlap)   (neither drone on)  (messages take turns)
```

**The supervisor's rule:** the recordings stay exactly as recorded, so the two
drones can talk to their controllers at the same time (overlap). **Only the
drone-to-drone messages take turns (TDMA):** time is cut into 2 ms slots,
drone 1, drone 2, drone 1, ... A message goes in only if it is inside a silent
gap **and** inside its sender's own slot.

Your two jobs:
1. **Insert** drone-to-drone messages into the silent gaps.
2. **Label** everything, so we know exactly what is inside every piece of data.

---

## 1. The science you need (radio basics)

**Radio wave.** Drones talk by sending invisible waves through the air, at a
frequency (here ~2.4 GHz, the same band as Wi-Fi).

**IQ samples.** A receiver measures the wave many times per second. Each
measurement is **one complex number** = two numbers, I and Q. Together they say:
- how **strong** the wave is (its size), and
- where it is in its **cycle** (its angle / phase).

A recording is just a long list of these numbers. Ours: **60 million per second**
(sample rate `fs = 60 MS/s`), so 2 seconds = 120 million numbers.

**Power.** How strong the signal is = the number's size squared, `|x|²`,
averaged over time. Bigger power = louder.

**Decibels (dB).** A way to compare two powers. Every +10 dB = 10× more power.
`dB = 10 × log10(power A / power B)`.

**Signals add up.** When two radios transmit at once, the receiver hears the
**sum** of both waves. So in our code, putting a message into the stream is
literally **adding** its numbers onto the stream. This is real physics, not a trick.

**Silent gap.** A stretch of time where neither drone is transmitting. At
Level 0 (`background: zero`) it is exact silence (all zeros); with
`background: recorded` it holds the recordings' weak natural background.

**TDMA (Time-Division Multiple Access).** A way to share one channel by taking
turns: time is cut into slots, and each slot belongs to one radio. Here it is
used only for the drone-to-drone messages.

---

## 2. How a message becomes a radio wave

A message (from Member 2's protocol) goes through 5 steps.
Code: `_qpsk_shape` and `generate_packet` in `src/swarmrf/synthesis.py`.

**Step 1 — Message → bits.**
The protocol builds the message (type, sender, receiver, data, checksum), adds a
sync pattern at the start (**preamble**), and repeats the message a few times so
it survives errors. Result: ~1,250 bits of 0s and 1s.

**Step 2 — Bits → symbols (QPSK).**
QPSK takes **2 bits at a time** and picks **1 of 4 positions** for the wave:

| bits | position (I, Q) |
|---|---|
| 00 | ( +, + ) |
| 01 | ( −, + ) |
| 10 | ( −, − ) |
| 11 | ( +, − ) |

So 1,250 bits → 625 symbols. The receiver reads the position back to get the bits.

**Step 3 — Stretch it in time (upsampling).**
Each symbol gets **20 samples** of time (`sps = 20`): the code puts the symbol
in every 20th slot, with zeros in between, and step 4 fills the zeros in
smoothly. At 60 MS/s, that is 3 million symbols per second.

**Step 4 — Smooth it (RRC filter).**
Jumping between positions instantly would spread the signal over a huge range of
frequencies. A **root-raised-cosine (RRC) filter** rounds the jumps so the
signal stays in a **narrow frequency band**, like a real radio does.

**Step 5 — Normalize.**
Scale it so its average power = 1. Then we can set any loudness we want just by
multiplying.

**Result:** one short burst of ~12,500 numbers ≈ **0.2 ms** of radio signal.

---

## 3. The method: inserting messages

Code: `synthesize_and_insert` in `src/swarmrf/synthesis.py`.

For **each silent gap**:

1. **Flip a coin** (40% yes, `insert_prob = 0.4`).
   *Why not all gaps?* The dataset needs examples **with** and **without**
   messages, or a model can't learn the difference.
2. **Keep away from the edges** (0.1 ms margin on each side).
   *Why?* So the message never touches a real drone burst.
3. **Pick a random spot in the gap. Its slot decides who sends.** Slots are
   2 ms long and alternate: even slots = drone 1, odd slots = drone 2. The
   slot's owner is the sender; the other drone is the receiver.
4. **Make that drone's message** (section 2). Each drone numbers its own
   messages (sequence number 0, 1, 2, ...).
5. **Check it fits:** inside the gap **and** inside the sender's own slot.
   If not, skip it and log why (`did_not_fit` = longer than the gap,
   `outside_slot` = fits the gap but not the sender's slot).
6. **Pick a random position** inside that part of the slot.
   *Why random?* So messages don't always appear at the same position (a
   pattern a model could cheat with).
7. **Set the loudness**: multiply by `√msg_power`.
   *Why the square root?* Power = amplitude². To get power 1.0, multiply the
   wave's size by √1.0.
8. **Add it** onto the stream at that spot.
9. **Write it down** in the **insertion log**: gap, slot, slot owner, start,
   end, type, sender, receiver, sequence number, power. If a gap gets no
   message, the log says why (`not_selected`, `gap_too_short`, `did_not_fit`,
   `outside_slot`). This is the **answer key** (ground truth).

**Clean version (this week):**
- No noise is added.
- No frequency drift.
- **Every message has the same fixed power** (`msg_power = 1.0`).

Noise and random loudness come later, as a **separate last step**, on top of
this validated clean output. That way, if something looks wrong, we know
whether it's the pipeline or the noise.

---

## 4. The method: cutting and labeling

Code: `cut_and_label_pair` in `src/swarmrf/assembly.py`.

1. Cut the long stream into pieces of **5 ms** (`example_ms`).
2. For each piece, use the answer key to write its labels:

| label | meaning |
|---|---|
| `drones_active` | which drones talk to their **controller** in this piece (only if ≥ 2% of the time). Comes straight from each drone's activity mask; both can be active at once |
| `drone_a_active_frac` / `drone_b_active_frac` | how much of the piece each drone transmits |
| `interdrone_present` | is a message inside? |
| `num_packets` | how many messages |
| `interdrone_msg_types` | which ones (e.g. `BEACON;ACK`) |
| `interdrone_links` | who sent each message to whom (e.g. `Mavic_Air->Mavic_Pro`) |
| `interdrone_overlap_frac` | how much of the message is inside this piece |
| `interdrone_partial` | only a small sliver is inside (excluded from scoring) |
| `noise_type` | which noise was added to this piece (`none` = Level 0, `awgn` = white noise) |
| `noise_snr_db` | how loud: message power over noise power, in dB (empty when `noise_type` is `none`) |

**The 50% rule.** A message only counts as "present" if **at least half** of it
is inside the piece. A tiny sliver at the edge can't realistically be detected,
so calling it "present" would be a wrong label.

---

## 5. The code, line by line

### `synthesize_and_insert` (synthesis.py, line 79)

| line | code | what it does |
|---|---|---|
| 97 | `iq = combined_iq.copy()` | work on a copy, never change the input |
| 98 | `margin = int(0.1e-3 * fs)` | 0.1 ms in samples = 6,000 samples |
| 99 | `amp = np.sqrt(cfg.msg_power)` | loudness: amplitude = √power |
| 100 | `slot_len = int(cfg.slot_ms * 1e-3 * fs)` | one message slot = 2 ms = 120,000 samples |
| 101 | `seq = {1: 0, 2: 0}` | each drone counts its own messages |
| 104 | `for gi, gap in enumerate(gap_list):` | go through every silent gap |
| 106 | `a, b = s + margin, e - margin` | where a message may go in this gap |
| 109 | `if rng.random() >= cfg.insert_prob` | the 40% coin flip (if "no", log `not_selected`) |
| 111 | `elif b <= a` | no room after the margins: `gap_too_short` |
| 115–117 | `spot = ...`, `k = spot // slot_len`, `src = ...` | random spot → its slot `k` → even = drone 1, odd = drone 2 (the sender) |
| 119–120 | `lo = ...`, `hi = ...` | the part of the gap inside the sender's slot |
| 121 | `generate_packet(cfg, rng, fs, src, dst, ...)` | build the sender's radio burst (section 2) |
| 124 | `if plen > b - a` | longer than the gap: `did_not_fit` |
| 126 | `elif plen > hi - lo` | doesn't fit in the sender's slot: `outside_slot` |
| 129 | `gap_background_power(...)` | measure the gap's background (0 at Level 0) |
| 130 | `offset = lo + random` | random start inside the sender's part of the slot |
| 131 | `iq[offset:...] += amp * packet` | **the insertion**: add the message onto the stream |
| 132–137 | `rec.update({...})` | write the answer key entry |
| 138 | `seq[src] += 1` | the sender's next message gets the next number |
| 139 | `insertions.append(rec)` | keep the entry (even if nothing was inserted) |

### `generate_packet` (synthesis.py, line 51)
- Line 61: pick a random message type (BEACON, ACK, POSITION_REPORT,
  COLLISION_WARNING, TASK_ASSIGN).
- Line 62: build that message with Member 2's protocol code (sender, receiver, sequence number).
- Line 63: turn it into bits.
- Line 70: turn the bits into a radio burst (`_qpsk_shape`).

### `_qpsk_shape` (synthesis.py, line 37)
- Line 41: group bits in pairs → number 0–3.
- Line 42: the 4 QPSK positions.
- Line 45: put each symbol every 20th slot (upsampling).
- Line 46: smooth with the RRC filter.
- Line 48: normalize to power 1.

**Randomness is seeded.** `rng` starts from a fixed seed, so running the
pipeline twice gives **exactly** the same dataset.

---

## 6. Real numbers from our data (Mavic Air + Mavic Pro)

| what | value |
|---|---|
| silent gaps found (neither drone on) | 594 |
| messages inserted | 225 (120 from drone 1, 105 from drone 2) |
| sender = slot owner | always |
| message length | 0.20–0.23 ms (a slot is 2 ms) |
| message power | 1.0 (all of them) |
| background in gaps | 0 (Level 0) |
| labeled pieces | 400 (190 have both drones active at the same time) |

## 7. Questions you may be asked

**Why do the recordings overlap but the messages take turns?**
That is the supervisor's model: the real drone-controller recordings stay
exactly as recorded, so they may overlap like real drones. The drone-to-drone
messages follow a clear TDMA rule, so every message's sender and position is
checkable.

**Why insert messages only in gaps?**
In a real swarm, a radio usually waits for silence before transmitting. Also,
in gaps we know exactly what's there, so the labels are certain.

**Why only some gaps?**
A dataset needs both "message" and "no message" examples to teach a model the difference.

**Why add the numbers instead of replacing them?**
Real radio waves add up in the air. The background is still there under the message.

**Why one fixed power?**
This week we validate the clean pipeline. Random loudness is a kind of noise; it
comes later, in its own step, so each part can be checked separately.

**Why QPSK and the RRC filter?**
QPSK is a common, simple digital modulation (2 bits per symbol). The RRC filter
keeps the signal in a narrow band, like real radios must.

**Is this dataset real?**
No. It is **simulated from real parts**: the drone signals are real, but the
swarm and the drone-to-drone messages are built by us. We always say so.

**How do you know the insertion is correct?**
A test (`test_clean_insertion_adds_nothing_but_messages`) proves that:
1. nothing changes outside the messages, and
2. every message has exactly the fixed power.

---

## 8. Honest limitations (know these)

- Real drone radios may not use QPSK; the waveform is our choice.
- Messages never overlap the drones (they sit only in gaps) and follow strict
  TDMA slots. Real radios sometimes collide.
- Only 2 drones and 2 recordings for now.
- `drones_active` only covers the drone-to-controller link; a drone sending an
  inter-drone message shows up in `interdrone_links`, not in `drones_active`.
- Message power 1.0 is a reasonable choice, not a measured real value.

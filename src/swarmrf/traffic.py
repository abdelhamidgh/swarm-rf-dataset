"""Stage 4 (traffic mode) — a small inter-drone traffic simulation.

Instead of flipping a coin per gap, every node follows the traffic spec
(docs/TRAFFIC_SPEC.md): periodic timers, random events, ACK replies with a
timeout and resends, and a channel-access rule (TDMA or CSMA).

Nodes: the two drones of the pair (ids 1, 2) and, if cfg.include_gcs, the
ground control station (id 255), all on ONE shared channel (flat swarm).
Messages may only be on air inside the recording's silent gaps (with the
0.1 ms edge margin), never on a recorded drone burst, and never two at once.

ACKs are built with the protocol's make_ack(): the on-air payload names the
answered message (ref_msg_type, ref_seq_no), the result, and time_boot_ms. The
log also has ref_msg_id, ref_seq_no and ref_msg_type.

Clean (Level 0): every message has the same power (cfg.msg_power) and nothing
is added outside the messages. Packet loss (cfg.loss_prob) is a receive-side
event used only to exercise retries; a lost packet is still on air.

Returns the same (injected_iq, insertion_log) shape as synthesize_and_insert:
one log record per transmitted message (inserted=True) plus one per message
that never got on air (inserted=False, skip_reason expired/superseded).
"""
import heapq
import math

import numpy as np

from .protocol.messages import (
    MsgType, BROADCAST_ID, GCS_ID, AckResult, make_ack, make_random_message, on_air_bits,
)
from .synthesis import _qpsk_shape

# Most urgent first: a node with several ready messages sends the most urgent one.
PRIORITY = {MsgType.ACK: 0, MsgType.COLLISION_WARNING: 1, MsgType.TASK_ASSIGN: 2,
            MsgType.POSITION_REPORT: 3, MsgType.BEACON: 4}
PERIODIC = (MsgType.BEACON, MsgType.POSITION_REPORT)
GUARD_S = 0.02e-3                       # short idle time between two packets


def packet_samples(msg_type, cfg):
    """On-air length in samples (QPSK: 2 bits per symbol, cfg.sps samples per symbol)."""
    return math.ceil(on_air_bits(msg_type) / 2) * cfg.sps


def usable_intervals(gap_list, fs):
    """Gaps shrunk by the 0.1 ms edge margin: where messages may be on air."""
    margin = int(0.1e-3 * fs)
    out = []
    for g in gap_list:
        a, b = int(g["start_sample"]) + margin, int(g["end_sample"]) - margin
        if b > a:
            out.append((a, b))
    return out


class _Channel:
    """Where and when a packet of length L may start (TDMA or CSMA)."""

    def __init__(self, intervals, nodes, cfg, fs, rng):
        self.iv = intervals
        self.starts = np.array([a for a, _ in intervals], dtype=np.int64)
        self.nodes = nodes
        self.mac = cfg.mac
        self.slot = int(cfg.slot_ms * 1e-3 * fs)
        self.unit = max(1, int(cfg.csma_backoff_us * 1e-6 * fs))
        self.cw = cfg.csma_cw
        self.gap_start = cfg.gap_start   # "first" | "random": where a message blocked by a burst starts
        self.rng = rng
        self.free_at = 0                 # the channel is busy until this sample

    def slot_owner(self, k):
        return self.nodes[k % len(self.nodes)]

    def _fit_in_gaps(self, s, L, limit):
        """Earliest start >= s with [start, start+L) inside one usable interval.

        A message that cannot start at s (a recorded burst is on air, or the rest of the gap is too short)
        moves to a later gap. gap_start "first": the start of that gap, 0.1 ms after the burst ends (as
        before). "random": a uniformly random start in that gap where the packet still fits and the wait
        limit is kept, so messages do not line up with the ends of the recording's bursts (whole-dataset
        check W2b). A message that can start at s (inside a gap) is never moved."""
        i = int(np.searchsorted(self.starts, s, side="right")) - 1
        i = max(i, 0)
        while i < len(self.iv):
            a, b = self.iv[i]
            start = max(s, a)
            if start > limit:
                return None
            if start + L <= b:
                if self.gap_start == "random" and s < a:
                    hi = min(b - L, limit)
                    start = a + int(self.rng.integers(0, hi - a + 1))
                return start
            i += 1
        return None

    def earliest(self, node, L, t, limit):
        """Earliest allowed start >= t (or None if none before `limit`)."""
        s = max(t, self.free_at)
        while s is not None and s <= limit:
            s = self._fit_in_gaps(s, L, limit)
            if s is None:
                return None
            if self.mac == "tdma":
                k = s // self.slot
                if self.slot_owner(k) != node:              # not my turn: go to my next slot
                    while self.slot_owner(k) != node:
                        k += 1
                    s = k * self.slot
                    continue
                if s + L > (k + 1) * self.slot:             # would cross into the next slot
                    s = (k + 1) * self.slot
                    continue
                return s
            # CSMA: the channel is idle here; wait a random back-off, then re-check
            return s + int(self.rng.integers(0, self.cw)) * self.unit
        return None

    def can_start(self, node, L, s):
        """True if a packet may start exactly at s now."""
        if s < self.free_at or self._fit_in_gaps(s, L, s) != s:
            return False
        if self.mac == "tdma":
            k = s // self.slot
            return self.slot_owner(k) == node and s + L <= (k + 1) * self.slot
        return True


def periodic_times(rate_hz, duration_s, jitter, rng):
    """Send times of one periodic timer: random start, then RFC 5148 jitter.

    RFC 5148 subtracts a random 0..MAXJITTER from each MESSAGE_INTERVAL (never
    adds), with MAXJITTER <= MESSAGE_INTERVAL/4. Used on the nominal period
    directly, that makes the average interval (1 - jitter/2) x period, i.e. 1.14 Hz
    instead of 1 Hz at jitter 0.25. So MESSAGE_INTERVAL is set to
    period / (1 - jitter/2): each interval is still only shortened, by at most
    1/4 of MESSAGE_INTERVAL, and the AVERAGE rate equals the sourced rate (1 Hz
    beacon, 5 Hz position), as an autopilot sending at that rate would show.
    """
    if rate_hz <= 0:
        return []
    period = 1.0 / rate_hz
    interval = period / (1 - jitter / 2)            # RFC 5148 MESSAGE_INTERVAL
    out, t = [], rng.uniform(0, period)
    while t < duration_s:
        out.append(t)
        t += interval * (1 - rng.uniform(0, jitter))
    return out


def _poisson_times(rate_per_s, duration_s, rng):
    out, t = [], 0.0
    if rate_per_s <= 0:
        return out
    while True:
        t += rng.exponential(1.0 / rate_per_s)
        if t >= duration_s:
            return out
        out.append(t)


def simulate_traffic(combined_iq, gap_list, cfg, rng, fs, drones=(1, 2), chain=None):
    """Run the traffic simulation and add every transmitted message to the stream."""
    N = len(combined_iq)
    dur = N / fs
    nodes = list(drones) + ([GCS_ID] if cfg.include_gcs else [])
    chan = _Channel(usable_intervals(gap_list, fs), nodes, cfg, fs, rng)
    guard = int(GUARD_S * fs)
    max_wait = int(cfg.max_queue_delay_ms * 1e-3 * fs)
    ack_needed = {MsgType[n] for n in cfg.ack_required}

    queue = {n: [] for n in nodes}       # messages waiting to be sent, per node
    seq = {n: 0 for n in nodes}
    events = []                          # (sample, order, kind, data)
    order = [0]

    def push(t, kind, data):
        order[0] += 1
        heapq.heappush(events, (int(t), order[0], kind, data))

    def request(t_s, node, mt, dst, ref=None, retry=0, seq_no=None, msg_id=None):
        order[0] += 1
        m = {"id": msg_id if msg_id is not None else order[0], "node": node, "type": mt,
             "dst": dst, "ready": int(t_s * fs), "ref": ref, "retry": retry, "seq_no": seq_no}
        push(m["ready"], "ready", m)

    # --- periodic timers (random phase, RFC 5148 jitter) and random events ---
    rates = {MsgType.BEACON: cfg.beacon_hz, MsgType.POSITION_REPORT: cfg.position_hz}
    for node in nodes:
        for mt in PERIODIC:
            if mt is MsgType.POSITION_REPORT and node == GCS_ID:
                continue                                  # the GCS does not report a position
            # RFC 5148 jitter (each interval only shortened, so nodes don't stay in
            # sync), with the average rate kept at the sourced rate: see periodic_times
            for t in periodic_times(rates[mt], dur, cfg.timer_jitter, rng):
                request(t, node, mt, BROADCAST_ID)
    for t in _poisson_times(cfg.collision_warning_per_min / 60.0, dur, rng):
        # TCAS-style: the warning goes to the one drone at risk (unicast), so only
        # that drone ACKs and a resend goes only to it. Broadcast awareness is
        # already covered by POSITION_REPORT.
        sender = int(rng.choice(list(drones)))
        request(t, sender, MsgType.COLLISION_WARNING,
                int(rng.choice([d for d in drones if d != sender])))
    for t in _poisson_times(cfg.task_assign_per_min / 60.0, dur, rng):
        sender = int(rng.choice(nodes))                    # flat: GCS or any drone
        request(t, sender, MsgType.TASK_ASSIGN, int(rng.choice([d for d in drones if d != sender])))

    iq = combined_iq.copy()
    if chain is None:                  # Phase A message chain (all steps off by default:
        from .realism import MessageChain   # then it is exactly sqrt(msg_power) * pkt)
        chain = MessageChain(cfg, fs)
    log, sent_by_id, acked_by = [], {}, {}

    def drop(m, reason):
        log.append({"inserted": False, "skip_reason": reason, "msg_id": m["id"],
                    "msg_type": m["type"].value, "src_id": m["node"], "dst_id": m["dst"],
                    "ready_sample": m["ready"], "retry": m["retry"]})

    def pick(node, t):
        """The most urgent ready message of `node` at time t (expired ones dropped)."""
        q = queue[node]
        for m in [m for m in q if t - m["ready"] > max_wait]:
            q.remove(m)
            drop(m, "expired")
        ready = [m for m in q if m["ready"] <= t]
        return min(ready, key=lambda m: (PRIORITY[m["type"]], m["ready"])) if ready else None

    def heard(sender, receiver, m):
        """Does `receiver` decode message m? Phase B (loss_model on): drone-to-drone link (B8);
        otherwise the old fixed loss_prob draw, exactly as before."""
        if cfg.loss_model == "off" or chain.channel is None:
            return rng.random() >= cfg.loss_prob
        return chain.channel.received(sender, receiver, m["type"], m["end"] / fs)

    def transmit(m, start):
        node, mt = m["node"], m["type"]
        if m["seq_no"] is None:                            # a resend keeps its seq_no
            m["seq_no"] = seq[node] % 256
            seq[node] += 1
        if mt is MsgType.ACK:
            # the ACK payload names the answered message (type + seq_no) and
            # carries the sender's clock: ms since the start of the recording
            msg = make_ack(m["ref"]["msg"], node, m["seq_no"], AckResult.ACCEPTED,
                           time_boot_ms=int(start / fs * 1000))
        else:
            msg = make_random_message(mt, _py_rng(rng), node, m["dst"], m["seq_no"])
        m["msg"] = msg
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        pkt = _qpsk_shape(bits, cfg.sps, cfg.rrc_beta)
        end = start + len(pkt)
        add, info = chain.apply(pkt, node, dst_id=m["dst"], start=start)
        m["n_bits"] = len(bits)
        m["end"] = end
        iq[start:end] += add
        chan.free_at = end + guard
        rec = {"inserted": True, "skip_reason": "", "msg_id": m["id"], "msg_type": mt.value,
               "src_id": node, "dst_id": m["dst"], "seq_no": m["seq_no"], "retry": m["retry"],
               "pkt_start": int(start), "pkt_end": int(end), "ready_sample": m["ready"],
               "mac": cfg.mac, "payload_hex": msg.payload.hex(), **info}
        if cfg.mac == "tdma":
            k = start // chan.slot
            rec.update({"slot_index": int(k), "slot_owner": chan.slot_owner(k)})
        if mt is MsgType.ACK:
            rec.update({"ref_msg_id": m["ref"]["id"], "ref_seq_no": m["ref"]["seq_no"],
                        "ref_msg_type": m["ref"]["type"].value})
        log.append(rec)
        sent_by_id[m["id"]] = m

        # who hears it, and which of them must answer
        receivers = [n for n in nodes if n != node] if m["dst"] == BROADCAST_ID else [m["dst"]]
        if mt in ack_needed:
            m["awaiting"] = set(receivers)
            push(end + int(cfg.ack_timeout_ms * 1e-3 * fs), "timeout", m)
            for r in receivers:
                if heard(node, r, m):                       # received -> reply after a short delay
                    delay = rng.uniform(*cfg.ack_delay_ms) * 1e-3
                    request(end / fs + delay, r, MsgType.ACK, node, ref=m)
        elif mt is MsgType.ACK:
            orig = m["ref"]
            if heard(node, orig["node"], m):              # the ACK itself can be lost too
                acked_by.setdefault(orig["id"], set()).add(node)
        return end

    # --- the event loop ------------------------------------------------------
    while events:
        t, _, kind, data = heapq.heappop(events)
        if t >= N:
            continue
        if kind == "ready":
            m = data
            if m["type"] in PERIODIC:                     # a newer report replaces an older one
                for old in [o for o in queue[m["node"]] if o["type"] is m["type"]]:
                    queue[m["node"]].remove(old)
                    drop(old, "superseded")
            queue[m["node"]].append(m)
            push(t, "attempt", m["node"])
        elif kind == "attempt":
            node = data
            m = pick(node, t)
            if m is None:
                continue
            L = packet_samples(m["type"], cfg)
            limit = min(N - L, m["ready"] + max_wait)
            if chan.can_start(node, L, t):
                queue[node].remove(m)
                end = transmit(m, t)
                push(end + guard, "attempt", node)          # anything else waiting?
                continue
            s = chan.earliest(node, L, t, limit)
            if s is None:
                queue[node].remove(m)
                drop(m, "expired")
                push(t + 1, "attempt", node)
            else:
                push(max(s, t + 1), "attempt", node)        # try again then; others may go first
        elif kind == "timeout":
            m = data
            missing = m["awaiting"] - acked_by.get(m["id"], set())
            if missing and m["retry"] < cfg.max_retries:   # resend: same seq_no, retry + 1
                request(t / fs, m["node"], m["type"], m["dst"], retry=m["retry"] + 1,
                        seq_no=m["seq_no"], msg_id=m["id"])

    log.sort(key=lambda r: (r.get("pkt_start", r["ready_sample"]), r["msg_id"]))
    return iq, log


def _py_rng(rng):
    import random
    return random.Random(int(rng.integers(0, 2**31 - 1)))

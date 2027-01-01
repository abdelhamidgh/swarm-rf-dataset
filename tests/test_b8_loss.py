"""B8 packet loss (Member 3): V1 tests (docs/validation/B8_loss.md, V1a-V1c, V4b).

V1b runs the REAL decoder (Message.parse_on_air_bits) on real messages sent through our QPSK
mapping and AWGN, and compares the decoded share with the exact formula.
"""
import math
import random

import numpy as np
import pytest
from scipy import stats

from swarmrf.config import Config
from swarmrf.protocol.messages import (HEADER_BYTES, HEADER_REPEATS, REPEAT_COUNTS, Message, MsgType,
                                       body_bits, make_random_message)
from swarmrf.scenario import ScenarioChannel, loss

CONST = np.array([1 + 1j, -1 + 1j, -1 - 1j, 1 - 1j]) / np.sqrt(2)   # synthesis._qpsk_shape


def _binom_ok(k, n, prob, conf=0.999):
    lo, hi = stats.binom.interval(conf, n, prob)
    return lo <= k <= hi


# --- V1a pieces -----------------------------------------------------------------------------------
def test_v1a_p_is_q_of_sqrt_esn0():
    assert loss.symbol_error_p(10.0) == pytest.approx(stats.norm.sf(math.sqrt(10)), abs=1e-12)


def test_v1a_preamble_term_by_brute_force():
    # 26 bits = 13 symbols; enumerate the number of symbols with each outcome
    p = 0.08
    want = 0.0
    for n1 in range(14):                       # symbols with 1 wrong bit (prob p)
        for n2 in range(14 - n1):              # symbols with 2 wrong bits (prob p(1-p))
            if n1 + 2 * n2 <= 3:
                n0 = 13 - n1 - n2
                want += (math.factorial(13) / (math.factorial(n0) * math.factorial(n1) * math.factorial(n2))
                         * ((1 - p) ** 2) ** n0 * p ** n1 * (p * (1 - p)) ** n2)
    assert loss.preamble_ok(p) == pytest.approx(want, abs=1e-12)


def test_v1a_voting_term_by_simulation_of_its_definition():
    p, n = 0.2, 7
    assert loss.voted_pair_ok(0.0, n) == 1.0
    r = np.random.default_rng(4)
    i_err = r.random((200_000, n)) < p
    q_err = r.random((200_000, n)) < p
    b0_wrong, b1_wrong = q_err, i_err ^ q_err
    ok = (b0_wrong.sum(1) <= 3) & (b1_wrong.sum(1) <= 3)
    assert _binom_ok(ok.sum(), len(ok), loss.voted_pair_ok(p, n))


def test_v1a_ber_of_our_mapping_is_not_gray():
    esn0 = 10 ** (4 / 10)
    r = np.random.default_rng(1)
    n = 500_000
    bits = r.integers(0, 2, (n, 2))
    sym = CONST[bits[:, 0] * 2 + bits[:, 1]]
    y = sym + (r.standard_normal(n) + 1j * r.standard_normal(n)) * np.sqrt(1 / (2 * esn0))
    dec = np.argmin(np.abs(y[:, None] - CONST[None, :]), axis=1)
    got = np.stack([dec // 2, dec % 2], 1)
    errors = int((got != bits).sum())
    p = loss.symbol_error_p(4.0)
    assert _binom_ok(errors, 2 * n, loss.ber_our_mapping(p))
    assert not _binom_ok(errors, 2 * n, p)          # a Gray mapping would give p


# --- V1b PER vs the real decoder ----------------------------------------------------------------
def _decoded_share(mt, esn0_db, n, seed):
    r = np.random.default_rng(seed)
    py = random.Random(seed)
    sigma = math.sqrt(1 / (2 * 10 ** (esn0_db / 10)))
    ok = 0
    for k in range(n):
        msg = make_random_message(mt, py, 1, 2, k % 256)
        bits = np.array([int(b) for b in msg.build_on_air_bits()])
        if len(bits) % 2:
            bits = np.append(bits, 0)
        idx = bits.reshape(-1, 2)[:, 0] * 2 + bits.reshape(-1, 2)[:, 1]
        y = CONST[idx] + sigma * (r.standard_normal(len(idx)) + 1j * r.standard_normal(len(idx)))
        dec = np.argmin(np.abs(y[:, None] - CONST[None, :]), axis=1)
        rx = "".join(f"{d >> 1}{d & 1}" for d in dec)[:len(msg.build_on_air_bits())]
        try:
            got = Message.parse_on_air_bits(rx)
            ok += got.serialize() == msg.serialize()
        except ValueError:
            pass
    return ok


def _gray_per(esn0_db, mt):
    """What a Gray-mapping formula would say (bits independent, BER p): the wrong model."""
    p = loss.symbol_error_p(esn0_db)
    pre = stats.binom.cdf(3, 26, p)
    vote = lambda n: stats.binom.cdf((n - 1) // 2, n, p)
    return 1 - pre * vote(HEADER_REPEATS) ** (HEADER_BYTES * 8) * vote(REPEAT_COUNTS[mt]) ** body_bits(mt)


@pytest.mark.parametrize("mt", list(MsgType))
def test_v1b_per_matches_the_real_decoder(mt):
    n, gray_fails = 4000, False
    for j, esn0 in enumerate((1.0, 3.0, 5.0)):
        ok = _decoded_share(mt, esn0, n, seed=100 + j)
        assert _binom_ok(ok, n, 1 - loss.packet_error_rate(esn0, mt)), (mt, esn0, ok / n)
        gray_fails |= not _binom_ok(ok, n, 1 - _gray_per(esn0, mt))
    assert gray_fails                                # V4b: the Gray formula must fail somewhere


# --- V1c link budget ------------------------------------------------------------------------------
def test_v1c_link_budget_hand_values():
    cfg = Config()
    fs = lambda d: 20 * math.log10(4 * math.pi * d * 2.4375e9 / 299_792_458)
    noise = -174 + 10 * math.log10(60e6 / 20) + 8
    for d in (100.0, 1000.0):
        assert loss.a2a_snr_db(d, cfg) == pytest.approx(16 - fs(d) - noise, abs=0.01)
    assert loss.a2a_snr_db(100.0, cfg) == pytest.approx(37.04, abs=0.01)


def test_per_limits_and_order():
    for mt in MsgType:
        assert loss.packet_error_rate(-10, mt) > 0.99 and loss.packet_error_rate(15, mt) < 1e-9
    assert loss.packet_error_rate(3.0, MsgType.TASK_ASSIGN) > loss.packet_error_rate(3.0, MsgType.BEACON)


def test_channel_link_snr_and_gcs_on_the_ground():
    cfg = Config(loss_model="a2a_qpsk", traffic_mode="simulated")
    ch = ScenarioChannel(cfg, 60e6, np.random.default_rng(1))
    assert np.array_equal(ch.position(255), np.array([20.0, 0.0, 1.5]))
    d = np.linalg.norm(ch.position(1) - ch.position(2))
    assert ch.link_snr_db(1, 2) == pytest.approx(loss.a2a_snr_db(d, cfg))
    assert ch.received(1, 2, MsgType.BEACON)       # < 1 km in free space: heard


def test_link_shadowing_is_the_same_both_ways():
    cfg = Config(loss_model="a2a_qpsk", traffic_mode="simulated", shadow_sigma_db=4.0)
    ch = ScenarioChannel(cfg, 60e6, np.random.default_rng(1))
    assert ch.link_snr_db(1, 2) == pytest.approx(ch.link_snr_db(2, 1))


# --- V1d traffic: first-try ACKs follow the formula; V4: with B8 off this must fail ---------------
def _traffic_runs(loss_model, n_runs=40):
    from swarmrf.protocol.messages import BROADCAST_ID
    from swarmrf.realism import MessageChain
    from swarmrf.traffic import simulate_traffic
    fs, n = 2_000_000, 4_000_000                    # 2 s, all quiet (demo rate, sps 2)
    kw = dict(fs_hz=fs, sps=2, traffic_mode="simulated", loss_model=loss_model,
              a2a_tx_power_dbm=-18.0,               # forced test point: PER ~ 0.5 around 100 m
              drone_horizontal_m=(100.0, 100.0), drone_altitude_m=(60.0, 60.0),
              task_assign_per_min=300.0, collision_warning_per_min=120.0)   # many ACKed messages
    cfg_b8 = Config(**{**kw, "loss_model": "a2a_qpsk"})
    succ, prob, resends = 0, [], 0
    for run in range(n_runs):
        cfg = Config(**kw)
        ch = ScenarioChannel(cfg, fs, np.random.default_rng([run, 4]))
        chain = MessageChain(cfg, fs, rng=np.random.default_rng([run, 2]), channel=ch)
        gaps = [{"start_sample": 0, "end_sample": n}]
        _, log = simulate_traffic(np.zeros(n, np.complex64), gaps, cfg, np.random.default_rng(run), fs,
                                  chain=chain)
        ref = ScenarioChannel(cfg_b8, fs, np.random.default_rng([run, 4]))   # same positions
        nodes = [1, 2] + ([255] if cfg.include_gcs else [])
        tried = {(r["msg_id"], r["retry"]) for r in log}
        resends += sum(1 for r in log if r.get("inserted") and r["retry"] > 0)
        for r in log:
            if not r.get("inserted") or r["retry"] != 0 or r["msg_type"] not in cfg.ack_required:
                continue
            if r["pkt_end"] + cfg.ack_timeout_ms * 1e-3 * fs >= n:
                continue                            # its timeout is after the end of the recording
            a = r["src_id"]
            rx = [x for x in nodes if x != a] if r["dst_id"] == BROADCAST_ID else [r["dst_id"]]
            pr = 1.0
            for b in rx:
                pr *= (1 - loss.packet_error_rate(ref.link_snr_db(a, b), MsgType(r["msg_type"])))
                pr *= (1 - loss.packet_error_rate(ref.link_snr_db(b, a), MsgType.ACK))
            prob.append(pr)
            succ += (r["msg_id"], 1) not in tried
    prob = np.array(prob)
    mu, sd = prob.sum(), math.sqrt((prob * (1 - prob)).sum())
    return succ, mu, sd, len(prob), resends


def test_v1d_first_try_acks_follow_the_formula_and_resends_happen():
    succ, mu, sd, n, resends = _traffic_runs("a2a_qpsk")
    assert n >= 200 and 0.2 < mu / n < 0.8           # the test point is informative
    assert abs(succ - mu) <= 3.29 * sd               # 99.9% (normal approx. of the Poisson binomial)
    assert resends > 0


def test_v4_with_b8_off_the_same_check_fails():
    succ, mu, sd, n, resends = _traffic_runs("off")
    assert abs(succ - mu) > 3.29 * sd and resends == 0


# --- scenario presets (B2 literature-range rule) ----------------------------------------------------
@pytest.mark.parametrize("name", ["open_field", "countryside", "city"])
def test_presets_load_and_stay_inside_the_sources(name):
    from swarmrf.scenario.presets import apply_scenario
    from swarmrf.scenario.shadowing import sigma_db
    cfg = apply_scenario(Config(), name)
    assert cfg.scenario == name and cfg.loss_model == "a2a_qpsk"
    for h in cfg.drone_altitude_m:
        s = sigma_db(cfg, h)
        assert 1.9 <= s <= 5.5 or 2.1 <= s <= 8.0
    # B3-e: K inside 7-20 dB; B4-f: delay spread inside 10-150 ns; never K 15 dB with 100-150 ns (B4 limit)
    if cfg.fading != "off":
        assert 7.0 <= cfg.rician_k_db <= 20.0
    if cfg.echoes != "off":
        assert 10.0 <= cfg.echo_delay_spread_ns <= 150.0
        assert not (cfg.rician_k_db >= 15.0 and cfg.echo_delay_spread_ns >= 100.0)
    if cfg.distance_model == "two_ray":
        assert cfg.fading == "off" and cfg.echoes == "off"


@pytest.mark.parametrize("name", ["open_field", "countryside", "city"])
def test_presets_run_through_the_chain(name):
    """Every preset runs end to end (B1, B2, B3, B4 together); fade_db is logged when B3 is on."""
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import validate_echoes as ve
    from swarmrf.realism import MessageChain
    from swarmrf.scenario import ScenarioChannel
    from swarmrf.scenario.presets import apply_scenario
    cfg = apply_scenario(Config(msg_power=2.0), name)
    x = next(iter(ve.messages(np.random.default_rng(8)).values()))
    chain = MessageChain(cfg, 60e6, rng=np.random.default_rng(9),
                         channel=ScenarioChannel(cfg, 60e6, rng=np.random.default_rng(10)))
    for src in (1, 2, 1):
        y, info = chain.apply(x, src, dst_id=3 - src, start=0)
        assert np.isfinite(y).all() and len(y) == len(x)
        assert ("fade_db" in info) == (cfg.fading != "off")

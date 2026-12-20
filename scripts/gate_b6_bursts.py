#!/usr/bin/env python3
"""B6 measurements: does burst_statistics find other radios' bursts correctly? (Member 1;
validated by Member 4.) V1 on made-up recordings with known bursts.

Version 3 (the detector unchanged since version 2): version 2 FAILED V4b, 9 found bursts matching
no planted one in 5 s; looked at after its report, 8 of the 9 were real planted Bluetooth hops at
least half inside the unjudged 0 Hz zone (left out of the truth, still found by their part outside
it) and 1 a 3 dB fragment beside a strong Wi-Fi burst. V4b and V1e now count every planted burst
as real; the accuracy checks still leave out those at least half inside the zone. New seeds.

Version 2: after the CLEAN
baseline (20 Dec) showed the receiver's DC offset wandering at 0 Hz and the drones' own bands
counted as bursts, the detector no longer judges +-0.5 MHz around 0 Hz and labels bursts inside
the recording's own bands (find_band's band times); version 1's report stays as it was.

Made-up recordings (realism.testsignals.planted_bursts): receiver-like noise with Wi-Fi-like
bursts (16.6 MHz, 28 us - 2 ms, on 2.4 GHz channels) and Bluetooth-like hops (1 MHz, 80 - 400 us,
anywhere), 3 - 30 dB over the noise, at known times, plus the DC offset wandering (6 dB, 0.5 MHz,
on half the time); some with a drone's activity mask, some with a switching band of their own.
Bursts at least half inside +-0.5 MHz of 0 Hz are not expected; those within 1.5 MHz of 0 Hz are
judged for being found only.

  V1a found: >= 95% of the bursts >= 6 dB, each kind
  V1b time: start and end within 5 us for >= 95% of those >= 10 dB, within 15 us for >= 90% of
       those 6-10 dB (a weak narrow burst's power per 4 us piece is close to the noise's)
  V1c frequency: centre within 0.25 MHz, bandwidth within max(0.3 MHz, 5%) for >= 95%
  V1d level: median error within +-1 dB and >= 95% within +-2 dB, each kind
  V1e rate and duty cycle: within 10% of the truth
  V4a pure noise: at most 1 false burst per second of quiet time
  V4b with bursts: at most 1 found burst per second matching none
  V4c kinds told apart: Wi-Fi only -> >= 90% wide; Bluetooth only -> >= 90% narrow
  V4d drone activity: no burst reported inside it; quiet time as the mask says (within 1%)
  V4e own bands: bursts inside the recording's own band labelled in_known_band (>= 95%); planted
       bursts away from it labelled not (>= 95%)
V2, V3, V5 belong to the B6 gate on real BLUE / WIFI / BOTH recordings (Member 4).

Made-up recordings seen before these rules: seeds 100-105, 500, 600-615, 700-701 and 900-917 (tuning),
version 2's seeds (the diagnosis above) (and
pure noise with seed 20261321, an earlier choice of this gate's seed, which was then changed); this
gate uses seeds from SEED on, which the tuning never saw.

Two steps, so the rules are fixed before the run (from src):
  python ../scripts/gate_b6_bursts.py --write-rules      rules only: commit the file
  python ../scripts/gate_b6_bursts.py                    the run and the report (a few minutes)
"""
import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from swarmrf.realism import gates, testsignals                          # noqa: E402
from swarmrf.realism.measure import burst_statistics, json_ready        # noqa: E402

STEP = "B6_burst_statistics_v3"
TITLE = "B6 measurements: burst statistics, known truth (Member 1)"
FS = 60e6
DUR_S = 0.5
N_MIXED, N_NOISE, N_KIND, N_MASKED, N_BAND = 10, 10, 3, 3, 3
DC_DB = 6.0               # every made-up recording also holds the receiver's DC offset wandering
DC_ZONE_MHZ = 0.5         # = BURST_DC_MHZ: not judged; a burst at least half inside is not expected
NEAR_DC_MHZ = 1.5         # a burst within this of 0 Hz is judged for being found only (edges and
#                           level are filled in across the unjudged zone)
BAND = (24.6, 26.0)       # V4e: a switching band of the recording itself, with its band times
SEED = 20261224
MIN_DB = 6.0
STRONG_DB = 10.0
TOL = {"found": 0.95, "time_us": 5.0, "time_weak_us": 15.0, "weak_share": 0.90, "centre_mhz": 0.25, "bw_mhz": 0.3, "bw_rel": 0.05, "share": 0.95,
       "level_median_db": 1.0, "level_db": 2.0, "rate_rel": 0.10, "false_per_s": 1.0, "kind_share": 0.90,
       "quiet_rel": 0.01}

RULES = [
    {"check": "V1a found", "metric": f"share of planted bursts >= {MIN_DB:g} dB found (a found burst overlapping it in "
     "time with its centre within max(1 MHz, half its width)), per kind, mixed recordings",
     "rule": f">= {TOL['found']:.0%} for Wi-Fi-like and for Bluetooth-like"},
    {"check": "V1b time", "metric": "the larger of |start error| and |end error| of the found ones (not touching "
     "drone activity)", "rule": f"bursts >= {STRONG_DB:g} dB: <= {TOL['time_us']:g} us for >= {TOL['share']:.0%}; "
     f"{MIN_DB:g}-{STRONG_DB:g} dB: <= {TOL['time_weak_us']:g} us for >= {TOL['weak_share']:.0%}; each kind"},
    {"check": "V1c frequency", "metric": "|centre error|; |bandwidth error|",
     "rule": f"centre <= {TOL['centre_mhz']:g} MHz and bandwidth <= max({TOL['bw_mhz']:g} MHz, "
             f"{TOL['bw_rel']:.0%}) for >= {TOL['share']:.0%}, each kind"},
    {"check": "V1d level", "metric": "level_db error (power per Hz over the noise's)",
     "rule": f"median within +-{TOL['level_median_db']:g} dB and >= {TOL['share']:.0%} within "
             f"+-{TOL['level_db']:g} dB, each kind"},
    {"check": "V1e rate and duty cycle", "metric": "summary rate_per_s and duty_cycle vs all planted bursts "
     "(all levels, the 0 Hz zone included), mixed recordings pooled", "rule": f"each within {TOL['rate_rel']:.0%} of the truth"},
    {"check": "V4a pure noise", "metric": "bursts found in recordings without any", "rule":
     f"<= {TOL['false_per_s']:g} per second of quiet time"},
    {"check": "V4b no made-up bursts", "metric": "found bursts matching no planted burst at all (those in the 0 Hz "
     "zone included: they are real bursts, only not judged for accuracy), mixed recordings",
     "rule": f"<= {TOL['false_per_s']:g} per second of quiet time"},
    {"check": "V4c kinds told apart", "metric": "share_wide of Wi-Fi-only recordings; share_narrow of "
     "Bluetooth-only recordings", "rule": f">= {TOL['kind_share']:.0%} each"},
    {"check": "V4d drone activity", "metric": "with a drone's activity mask: bursts reported inside it; "
     "quiet_s vs the mask's quiet time", "rule": f"none inside; quiet_s within {TOL['quiet_rel']:.0%}"},
    {"check": "V4e own bands", "metric": f"with a switching band of the recording itself at {BAND[0]:g}-{BAND[1]:g} "
     "MHz and its band times: share of found bursts centred in it labelled in_known_band True; share of the "
     "planted bursts found labelled False", "rule": f">= {TOL['share']:.0%} each"},
    {"check": "Scope", "metric": f"made-up recordings all hold the DC offset wandering ({DC_DB:g} dB); planted bursts "
     f"at least half inside +-{DC_ZONE_MHZ:g} MHz are not expected, those within {NEAR_DC_MHZ:g} MHz of 0 Hz are "
     "judged in V1a only", "rule": "applies to every check above"},
]


def match(truth, table):
    """Pairs (truth, found or None) and the found ones matching nothing (greedy, longest overlap)."""
    used, pairs = set(), []
    for t in truth:
        best = None
        for k, b in enumerate(table):
            if k in used or not (b["start_s"] < t["end_s"] and b["end_s"] > t["start_s"]):
                continue
            if abs(b["centre_mhz"] - t["centre_mhz"]) > max(1.0, t["bandwidth_mhz"] / 2):
                continue
            ov = min(b["end_s"], t["end_s"]) - max(b["start_s"], t["start_s"])
            if best is None or ov > best[1]:
                best = (k, ov)
        if best is not None:
            used.add(best[0])
        pairs.append((t, table[best[0]] if best is not None else None))
    return pairs, [b for k, b in enumerate(table) if k not in used]


def _union(intervals):
    tot, end = 0.0, -np.inf
    for s, e in sorted(intervals):
        if e > end:
            tot += e - max(s, end)
            end = e
    return tot


def _dc_share(t):
    """Share of a planted burst's band inside the unjudged zone around 0 Hz."""
    lo, hi = t["centre_mhz"] - t["bandwidth_mhz"] / 2, t["centre_mhz"] + t["bandwidth_mhz"] / 2
    return max(0.0, min(hi, DC_ZONE_MHZ) - max(lo, -DC_ZONE_MHZ)) / t["bandwidth_mhz"]


def _near_dc(t):
    lo, hi = t["centre_mhz"] - t["bandwidth_mhz"] / 2, t["centre_mhz"] + t["bandwidth_mhz"] / 2
    return lo < NEAR_DC_MHZ and hi > -NEAR_DC_MHZ and t["bandwidth_mhz"] < 2 * NEAR_DC_MHZ


def recording(seed, kinds=("wifi", "bt"), mask=False, bursts=True):
    rng = np.random.default_rng(seed)
    n = int(DUR_S * FS)
    if bursts:
        x, truth = testsignals.planted_bursts(n, FS, rng, kinds=kinds, dc_db=DC_DB)
    else:
        x, truth = testsignals.receiver_noise(n, FS, rng), []
        x = x + testsignals.dc_wobble(n, FS, rng, level_db=DC_DB, noise_density=float(np.mean(np.abs(x) ** 2)) / FS)
    m = testsignals.burst_mask(n, FS, burst_ms=1.0, gap_ms=6.0, rng=rng) if mask else np.zeros(n, bool)
    if mask:                                         # the drone's own bursts replace the samples there
        x = x.copy()
        x[m] = (testsignals.receiver_noise(int(m.sum()), FS, rng) * 30).astype(np.complex64)
        truth = [t for t in truth if not m[int(t["start_s"] * FS):int(t["end_s"] * FS)].any()]
    judged = [t for t in truth if _dc_share(t) < 0.5]
    return x, m, judged, truth                       # judged for accuracy; all planted are real bursts


def run_checks(seed=SEED, log=print):
    ev = {"seed": seed, "recordings": []}
    pairs, unmatched, quiet, rate_true, rate_found, duty_true, duty_found = [], 0, 0.0, 0, 0, 0.0, 0.0
    for i in range(N_MIXED):
        x, m, truth, planted = recording(seed + i)
        table, summ = burst_statistics(x, m, FS)
        p, _ = match(truth, table)
        _, extra = match(planted, table)                 # a burst in the 0 Hz zone is still a real one
        pairs += p
        unmatched += len(extra)
        quiet += summ["quiet_s"]
        rate_true += len(planted)
        rate_found += summ["n_bursts"]
        duty_true += _union([(t["start_s"], t["end_s"]) for t in planted])
        duty_found += summ["duty_cycle"] * summ["quiet_s"]
        ev["recordings"].append({"set": "mixed", "seed": seed + i, "planted": len(truth), "found": len(table),
                                 "unmatched": len(extra), "summary": summ})
        log(f"  mixed {i + 1}/{N_MIXED}: {len(truth)} planted, {len(table)} found")
    noise_false, noise_quiet = 0, 0.0
    for i in range(N_NOISE):
        x, m, _, _ = recording(seed + 100 + i, bursts=False)
        table, summ = burst_statistics(x, m, FS)
        noise_false += len(table)
        noise_quiet += summ["quiet_s"]
    kinds = {}
    for kind, key in (("wifi", "share_wide"), ("bt", "share_narrow")):
        v = []
        for i in range(N_KIND):
            x, m, _, _ = recording(seed + 200 + 10 * len(kinds) + i, kinds=(kind,))
            v.append(burst_statistics(x, m, FS)[1][key] or 0.0)
        kinds[kind] = float(np.mean(v))
    inside, quiet_err = 0, 0.0
    for i in range(N_MASKED):
        x, m, truth, _ = recording(seed + 300 + i, mask=True)
        table, summ = burst_statistics(x, m, FS)
        for b in table:
            s0, s1 = int(b["start_s"] * FS), int(b["end_s"] * FS)
            inside += int(m[s0:s1].mean() > 0.5)
        quiet_err = max(quiet_err, abs(summ["quiet_s"] - (~m).sum() / FS) / ((~m).sum() / FS))
    band_in, band_in_ok, band_out, band_out_ok = 0, 0, 0, 0
    for i in range(N_BAND):
        x, m, truth, _ = recording(seed + 400 + i)
        rng = np.random.default_rng(seed + 450 + i)
        dens = float(np.mean(np.abs(x) ** 2)) / FS
        x, on = testsignals.add_band(x, FS, BAND[0], BAND[1], 10.0, 0.3, rng, noise_density=dens)
        bands = testsignals.band_times_of(on, FS, *BAND)
        table, _ = burst_statistics(x, m, FS, bands=bands)
        for b in table:
            if BAND[0] <= b["centre_mhz"] <= BAND[1]:
                band_in += 1
                band_in_ok += b["in_known_band"] is True
        for t, b in match(truth, table)[0]:
            if b is not None:
                band_out += 1
                band_out_ok += b["in_known_band"] is False
    rows = []
    for kind, name in (("wifi", "Wi-Fi-like"), ("bt", "Bluetooth-like")):
        strong = [(t, b) for t, b in pairs if t["kind"] == kind and t["level_db"] >= MIN_DB]
        share = sum(b is not None for t, b in strong) / max(len(strong), 1)
        n_found_all = sum(b is not None for t, b in strong)
        found = [(t, b) for t, b in strong if b is not None and not _near_dc(t)]     # edges and level
        timed = [(t, b) for t, b in found if not b["touches_activity"]]
        te = np.array([max(abs(b["start_s"] - t["start_s"]), abs(b["end_s"] - t["end_s"])) * 1e6 for t, b in timed
                       if t["level_db"] >= STRONG_DB])
        tw = np.array([max(abs(b["start_s"] - t["start_s"]), abs(b["end_s"] - t["end_s"])) * 1e6 for t, b in timed
                       if t["level_db"] < STRONG_DB])
        ce = np.array([abs(b["centre_mhz"] - t["centre_mhz"]) for t, b in found])
        bw_ok = np.array([abs(b["bandwidth_mhz"] - t["bandwidth_mhz"]) <= max(TOL["bw_mhz"], TOL["bw_rel"] * t["bandwidth_mhz"])
                          for t, b in found])
        le = np.array([b["level_db"] - t["level_db"] for t, b in found])
        t_share = float(np.mean(te <= TOL["time_us"])) if te.size else 0.0
        w_share = float(np.mean(tw <= TOL["time_weak_us"])) if tw.size else 1.0
        f_share = float(np.mean((ce <= TOL["centre_mhz"]) & bw_ok)) if ce.size else 0.0
        l_med = float(np.median(le)) if le.size else float("nan")
        l_share = float(np.mean(np.abs(le) <= TOL["level_db"])) if le.size else 0.0
        rows += [
            {"check": "V1a found", "recording": name, "value": share, "margin": f">= {TOL['found']:.0%}",
             "result": "PASS" if share >= TOL["found"] else "FAIL",
             "note": f"{n_found_all} of {len(strong)} (>= {MIN_DB:g} dB); {len(strong) - len([1 for t, b in strong if not _near_dc(t)])} "
                     f"within {NEAR_DC_MHZ:g} MHz of 0 Hz"},
            {"check": "V1b time", "recording": name, "value": t_share,
             "margin": f">= {TOL['share']:.0%} within {TOL['time_us']:g} us (>= {STRONG_DB:g} dB); >= {TOL['weak_share']:.0%} "
                       f"within {TOL['time_weak_us']:g} us (weaker)",
             "result": "PASS" if t_share >= TOL["share"] and w_share >= TOL["weak_share"] else "FAIL",
             "note": (f"strong: 95th percentile {np.percentile(te, 95):.1f} us; weaker: {w_share:.1%} within "
                      f"{TOL['time_weak_us']:g} us ({tw.size})") if te.size else "-"},
            {"check": "V1c frequency", "recording": name, "value": f_share, "margin": f">= {TOL['share']:.0%}",
             "result": "PASS" if f_share >= TOL["share"] else "FAIL",
             "note": f"centre 95th pct {np.percentile(ce, 95):.3f} MHz" if ce.size else "-"},
            {"check": "V1d level", "recording": name, "value": l_med, "margin": f"median +-{TOL['level_median_db']:g} dB, "
             f">= {TOL['share']:.0%} within +-{TOL['level_db']:g} dB",
             "result": "PASS" if abs(l_med) <= TOL["level_median_db"] and l_share >= TOL["share"] else "FAIL",
             "note": f"{l_share:.1%} within +-{TOL['level_db']:g} dB"}]
    r_err = abs(rate_found - rate_true) / max(rate_true, 1)
    d_err = abs(duty_found - duty_true) / max(duty_true, 1e-12)
    rows += [
        {"check": "V1e rate and duty cycle", "recording": "mixed", "value": max(r_err, d_err), "margin": f"<= {TOL['rate_rel']:.0%}",
         "result": "PASS" if max(r_err, d_err) <= TOL["rate_rel"] else "FAIL",
         "note": f"rate {rate_found / quiet:.1f} vs {rate_true / quiet:.1f} per s; duty {duty_found / quiet:.3f} vs {duty_true / quiet:.3f}"},
        {"check": "V4a pure noise", "recording": "noise only", "value": noise_false / noise_quiet,
         "margin": f"<= {TOL['false_per_s']:g} per s", "result": "PASS" if noise_false / noise_quiet <= TOL["false_per_s"] else "FAIL",
         "note": f"{noise_false} in {noise_quiet:.1f} s"},
        {"check": "V4b no made-up bursts", "recording": "mixed", "value": unmatched / quiet,
         "margin": f"<= {TOL['false_per_s']:g} per s", "result": "PASS" if unmatched / quiet <= TOL["false_per_s"] else "FAIL",
         "note": f"{unmatched} in {quiet:.1f} s"},
        {"check": "V4c kinds told apart", "recording": "Wi-Fi only / Bluetooth only", "value": min(kinds.values()),
         "margin": f">= {TOL['kind_share']:.0%}", "result": "PASS" if min(kinds.values()) >= TOL["kind_share"] else "FAIL",
         "note": f"share wide {kinds['wifi']:.2f}; share narrow {kinds['bt']:.2f}"},
        {"check": "V4d drone activity", "recording": "with an activity mask", "value": inside, "margin": "0 inside; quiet within 1%",
         "result": "PASS" if inside == 0 and quiet_err <= TOL["quiet_rel"] else "FAIL", "note": f"quiet_s off by {quiet_err:.2%}"},
        {"check": "V4e own bands", "recording": "with a band of their own",
         "value": min(band_in_ok / max(band_in, 1), band_out_ok / max(band_out, 1)), "margin": f">= {TOL['share']:.0%} each",
         "result": "PASS" if band_in and band_in_ok / band_in >= TOL["share"] and band_out_ok / max(band_out, 1) >= TOL["share"]
         else "FAIL", "note": f"in the band: {band_in_ok} of {band_in} labelled; planted elsewhere: {band_out_ok} of {band_out} "
                              "labelled not"}]
    ev.update({"band_in": band_in, "band_in_ok": band_in_ok, "band_out": band_out, "band_out_ok": band_out_ok,
               "kinds": kinds, "noise_false": noise_false, "noise_quiet_s": noise_quiet, "unmatched": unmatched,
               "quiet_s": quiet, "rate_true": rate_true, "rate_found": rate_found, "masked_inside": inside,
               "quiet_err": quiet_err})
    return rows, ev


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-rules", action="store_true", help="step 1: write the rules only")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=None, help="report file (default docs/validation/<step>.md)")
    a = ap.parse_args(argv)
    if a.write_rules:
        p = gates.write_pass_rules(STEP, RULES, a.out, owner="Member 1 (Mohammad Maali)", title=TITLE)
        print(f"Rules written: {os.path.basename(p)}. Commit this file, then run this script again "
              "without --write-rules.")
        return None
    rows, ev = run_checks(a.seed)
    data = (f"Made-up recordings of {DUR_S:g} s at {FS / 1e6:g} MS/s (realism.testsignals.planted_bursts), new seeds "
            f"from {a.seed}: {N_MIXED} with Wi-Fi-like and Bluetooth-like bursts, {N_NOISE} of noise only, "
            f"{N_KIND} + {N_KIND} with one kind, {N_MASKED} with a drone's activity mask, {N_BAND} with a switching band "
            f"of their own; all with the DC offset wandering ({DC_DB:g} dB).")
    res = gates.write_gate_report(STEP, {
        "title": TITLE, "rules": RULES, "rows": rows, "data": data, "seed": a.seed,
        "effect_sizes": f"{ev['rate_found']} bursts found of {ev['rate_true']} planted (all levels); "
                        f"{ev['unmatched']} matching none; {ev['noise_false']} in pure noise.",
        "measured": ["nothing real: known truth only"],
        "assumed": ["Wi-Fi and Bluetooth bursts look like flat noise over their band at this resolution (OFDM and "
                    "narrow FSK); real recordings are judged by the B6 gate (Member 4)"],
        "notes": ("Version 3: version 2 failed V4b because bursts half inside the 0 Hz zone were left out of the truth "
                  "but still found (8 of its 9; found by looking after its report); V4b and V1e now count every planted "
                  "burst, the detector is unchanged. Version 2 (after seeing the CLEAN baseline of 20 Dec: the DC offset and the drones' own bands): "
                  "+-0.5 MHz around 0 Hz not judged, bursts in known bands labelled. The detector's constants were "
                  "tuned on made-up recordings with seeds 100-105, 500, 600-615, 700-701 and 900-917, and version 2's seeds were looked at "
                  "(the diagnosis), before these rules; this "
                  "run uses other seeds. Known: 1 MHz bursts read about 0.1 MHz wide "
                  "and 0.5 dB low (the analysis window's spread); bursts under about 6 dB are found less often."),
        "fix": "find which part failed (detection, edges or the noise level) before changing anything"}, a.out)
    ev_path = os.path.join(os.path.dirname(os.path.abspath(res["path"])), f"{STEP}_evidence.json")
    with open(ev_path, "w", encoding="utf-8") as fh:
        json.dump(json_ready(ev), fh, indent=1)
        fh.write("\n")
    print(f"{STEP}: {res['verdict']} ({len(rows)} rows). Written: {os.path.basename(res['path'])}, "
          f"{os.path.basename(ev_path)}")
    return res


if __name__ == "__main__":
    main()

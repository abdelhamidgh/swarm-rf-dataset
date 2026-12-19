"""The validation toolkit  (owner: Member 1, Mohammad Maali).

Every step is judged with these functions (protocol V1-V5 in docs/validation/README.md).
The toolkit is itself calibrated (calibrate): real-vs-real must PASS, AWGN must FAIL, a
known-shifted copy must FAIL.

Statistics rules: one recording = one unit; block bootstrap for 95% intervals;
effect sizes; "matches real data" = equivalence inside the real-vs-real margin.

How a step uses it:
  1. write_pass_rules(step, rules): the rules, BEFORE running (commit the file).
  2. margin = real_vs_real_margin(metric, recordings): "close enough", from the data (V3).
  3. leave_one_out(build, metric, recordings) or held_out_check(metric, ours, real): V2.
  4. equivalent(result, margin): PASS only if the whole 95% interval of the difference lies
     inside +-margin; with the difference as a share of the margin (the effect size).
  5. write_gate_report(step, results): refuses if the rules differ from step 1's file.

A metric is a function of a recording: metric(*args) -> one number, or an array of values
over time (e.g. one per window: then the bootstrap gives an interval; its mean is the value).
A recording is passed as its arguments (a tuple, e.g. (iq, mask)), or as a function with no
arguments that returns them (so recordings are loaded one at a time, not all at once).
"""
import datetime
import hashlib
import json
import os
import subprocess

import numpy as np

Z95 = 1.959963984540054          # the two-sided 95% point of the normal distribution
MIN_BLOCKS = 10                  # fewer blocks than this: no interval (it would be made up)
BOOT_CHUNK = 64                  # bootstrap rounds per batch (memory)
ACF_LIMIT = 0.05                 # suggest_block: values this little related count as unrelated
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
REPORT_DIR = os.path.join(REPO, "docs", "validation")


# ---------------------------------------------------------------------------
# block bootstrap
# ---------------------------------------------------------------------------
def _as_series(values):
    v = np.asarray(values, dtype=np.float64).ravel()
    if not np.all(np.isfinite(v)):
        raise ValueError("values must be finite (leave out NaN / inf first)")
    return v


def suggest_block(values, max_share=0.1):
    """A block length for block_bootstrap: twice the lag at which the values stop being related
    (their autocorrelation first falls below 0.05, or below the noise level 2/sqrt(n) of a
    series this long), at most max_share of the series. 1 for unrelated values."""
    v = _as_series(values)
    n = len(v)
    if n < 4:
        return 1
    x = v - v.mean()
    var = float(np.dot(x, x))
    if var == 0:
        return 1
    m = 1 << int(np.ceil(np.log2(2 * n)))
    acf = np.fft.irfft(np.abs(np.fft.rfft(x, m)) ** 2, m)[:n] / var
    limit = max(ACF_LIMIT, 2 / np.sqrt(n))
    below = np.flatnonzero(acf[1:] < limit)
    lag = int(below[0]) + 1 if len(below) else n
    if lag <= 1:
        return 1
    return int(max(1, min(2 * (lag - 1), int(max_share * n))))


def _boot_draws(v, block, n_boot, rng, stat):
    """The statistic over n_boot moving-block resamples (circular: blocks may wrap round)."""
    n = len(v)
    k = int(np.ceil(n / block))
    out = np.empty(n_boot)
    step = np.arange(block)
    for i in range(0, n_boot, BOOT_CHUNK):
        b = min(BOOT_CHUNK, n_boot - i)
        starts = rng.integers(0, n, (b, k))
        idx = ((starts[:, :, None] + step[None, None, :]) % n).reshape(b, -1)[:, :n]
        out[i:i + b] = stat(v[idx], axis=1)
    return out


def block_bootstrap(values, block, n_boot=1000, rng=None, stat=np.mean):
    """95% interval of the mean of a time series, resampling blocks of `block`
    consecutive values (samples close in time are not independent).

    block: a number of values, or None for suggest_block. stat: any function f(x, axis=1)
    (default the mean). Returns {"estimate", "low", "high", "block", "n_blocks", "reason"}:
    low / high are None (with the reason) when the series holds fewer than 10 blocks.
    Checked (tests/test_gates.py) on series whose neighbours are related: the interval holds
    the true mean in 93-95% of repeats, about 90% when neighbours are very strongly related
    (0.9); resampling single values instead holds it in only 38-75% there."""
    v = _as_series(values)
    if len(v) == 0:
        raise ValueError("no values")
    block = suggest_block(v) if block is None else int(block)
    if block < 1:
        raise ValueError("block must be >= 1")
    rng = rng if rng is not None else np.random.default_rng(0)
    n_blocks = len(v) // block
    out = {"estimate": float(stat(v[None, :], axis=1)[0]), "low": None, "high": None,
           "block": block, "n_blocks": int(n_blocks), "reason": None}
    if n_blocks < MIN_BLOCKS:
        out["reason"] = f"only {n_blocks} blocks of {block} values (need {MIN_BLOCKS})"
        return out
    lo, hi = np.percentile(_boot_draws(v, block, n_boot, rng, stat), [2.5, 97.5])
    out.update(low=float(lo), high=float(hi))
    return out


# ---------------------------------------------------------------------------
# recordings and metrics
# ---------------------------------------------------------------------------
def _args(item):
    a = item() if callable(item) else item
    return a if isinstance(a, tuple) else (a,)


def _metric_values(metric, item):
    """The metric's values on one recording (array), or None when it gives no number."""
    v = metric(*_args(item))
    if v is None:
        return None
    v = np.asarray(v, dtype=np.float64).ravel()
    v = v[np.isfinite(v)]
    return v if len(v) else None


# ---------------------------------------------------------------------------
# V3: real-vs-real margin
# ---------------------------------------------------------------------------
def real_vs_real_margin(metric, recordings, z=Z95):
    """V3: the natural spread of `metric` between real recordings of the same drone and
    flight mode. `metric(iq, mask) -> float` (or any arguments: see the module notes).
    Returns {"low", "high", "values"} (95%).

    recordings: {group: [recording, recording, ...]}, a group = one drone and flight mode.
    Within each group, the differences between every two recordings; their RMS (each group
    weighted equally) is the spread of "one real run minus another". Something that behaves
    like another real run differs from a real run by the same amount, so 95% of the time by
    less than z x RMS: that is the margin. It uses every difference, so it works with few
    groups (with 6 differences, reading off a 95% point would mean taking the largest one);
    largest_difference is reported next to it. Recordings whose metric gives no number are
    left out (listed in "skipped"); groups with fewer than two recordings then add nothing.
    Also returns margin, differences, n_groups, n_differences, largest_difference, method."""
    values, diffs, skipped = {}, {}, []
    for group, items in recordings.items():
        vals = []
        for i, item in enumerate(items):
            v = _metric_values(metric, item)
            if v is None:
                skipped.append(f"{group}[{i}]")
            else:
                vals.append(float(v.mean()))
        values[group] = vals
        if len(vals) >= 2:
            diffs[group] = [vals[b] - vals[a] for a in range(len(vals)) for b in range(a + 1, len(vals))]
    if not diffs:
        raise ValueError("no group with two recordings that give a value: no margin")
    ms = [float(np.mean(np.square(d))) for d in diffs.values()]
    rms = float(np.sqrt(np.mean(ms)))
    margin = z * rms
    return {"low": -margin, "high": margin, "margin": margin, "values": values,
            "differences": diffs, "n_groups": len(diffs),
            "n_differences": int(sum(len(d) for d in diffs.values())),
            "largest_difference": float(max(abs(x) for d in diffs.values() for x in d)),
            "skipped": skipped,
            "method": f"{z:.2f} x RMS of the differences between recordings of the same group "
                      f"({len(diffs)} groups)"}


# ---------------------------------------------------------------------------
# V2: held-out comparison
# ---------------------------------------------------------------------------
def held_out_check(metric, ours, real, block=None, n_boot=1000, rng=None):
    """V2: compare `metric` on our result vs a held-out real recording.
    Returns {"ours", "real", "difference", "interval"}.

    difference = ours - real (the means of the metric's values). interval: its 95% interval,
    from block bootstraps of the two (independent) series; None when the metric gives one
    number or a series is too short (reason given). block: per series, or None
    (suggest_block). Also returns block_ours, block_real, reason."""
    rng = rng if rng is not None else np.random.default_rng(0)
    vo, vr = _metric_values(metric, ours), _metric_values(metric, real)
    if vo is None or vr is None:
        raise ValueError("the metric gives no number on " + ("ours" if vo is None else "the real recording"))
    out = {"ours": float(vo.mean()), "real": float(vr.mean()),
           "difference": float(vo.mean() - vr.mean()), "interval": None,
           "block_ours": None, "block_real": None, "reason": None}
    if len(vo) == 1 or len(vr) == 1:
        out["reason"] = "the metric gives one number: no interval"
        return out
    bo = suggest_block(vo) if block is None else int(block)
    br = suggest_block(vr) if block is None else int(block)
    out.update(block_ours=bo, block_real=br)
    short = [name for name, v, b in (("ours", vo, bo), ("real", vr, br)) if len(v) // b < MIN_BLOCKS]
    if short:
        out["reason"] = f"too few blocks in {', '.join(short)} (need {MIN_BLOCKS})"
        return out
    d = _boot_draws(vo, bo, n_boot, rng, np.mean) - _boot_draws(vr, br, n_boot, rng, np.mean)
    lo, hi = np.percentile(d, [2.5, 97.5])
    out["interval"] = [float(lo), float(hi)]
    return out


def ratio_bootstrap(num, den, n_boot=1000, rng=None):
    """A ratio of sums, sum(num) / sum(den), with its uncertainty, resampling whole groups
    (e.g. one group = one message or one burst: the pieces of one message are not independent).
    num, den: one value per group (num may be complex, e.g. a mirror ratio's numerator).
    Returns {"estimate", "rms_spread" (RMS distance of the bootstrap ratios from the estimate,
    for a complex ratio the distance in the complex plane), "draws", "n_groups"}. Fewer than 10
    groups: no spread (None)."""
    num = np.asarray(num).ravel()
    den = np.asarray(den, dtype=np.float64).ravel()
    if num.shape != den.shape or len(num) == 0:
        raise ValueError("num and den need one value per group, the same number of each")
    est = num.sum() / den.sum()
    out = {"estimate": est, "rms_spread": None, "draws": None, "n_groups": int(len(num))}
    if len(num) < MIN_BLOCKS:
        return out
    rng = rng if rng is not None else np.random.default_rng(0)
    g = len(num)
    draws = np.empty(n_boot, dtype=np.result_type(num.dtype, np.float64))
    for i in range(0, n_boot, BOOT_CHUNK):
        b = min(BOOT_CHUNK, n_boot - i)
        w = np.stack([np.bincount(rng.integers(0, g, g), minlength=g) for _ in range(b)]).astype(float)
        draws[i:i + b] = (w @ num) / (w @ den)
    out.update(rms_spread=float(np.sqrt(np.mean(np.abs(draws - est) ** 2))), draws=draws)
    return out


def leave_one_out(build, metric, recordings, **kw):
    """V2 for every recording: build(training, held_out) makes OUR result for recording
    `held_out` from the measurements of `training` only (every other recording), and it is
    compared with the real `held_out` (held_out_check). recordings: {name: recording}.
    Returns {name: held_out_check result + "trained_on"}."""
    out = {}
    names = list(recordings)
    for name in names:
        training = [n for n in names if n != name]
        res = held_out_check(metric, build(training, name), recordings[name], **kw)
        res["trained_on"] = training
        out[name] = res
    return out


# ---------------------------------------------------------------------------
# equivalence and effect size
# ---------------------------------------------------------------------------
def equivalent(result, margin):
    """'Matches real data': the whole 95% interval of the difference lies inside +-margin
    (strictly). result: a held_out_check result (or {"difference", "interval"}); margin: a
    number or a real_vs_real_margin result. Without an interval only the difference itself is
    judged (basis "point only", weaker: say so in the report).
    Returns {"pass", "share_of_margin" (|difference| / margin: the effect size), "basis"}."""
    m = float(margin["margin"] if isinstance(margin, dict) else margin)
    if not m > 0:
        raise ValueError("margin must be > 0")
    diff = float(result["difference"])
    iv = result.get("interval")
    share = abs(diff) / m
    if iv is None:
        return {"pass": bool(abs(diff) < m), "share_of_margin": share, "basis": "point only"}
    lo, hi = float(iv[0]), float(iv[1])
    return {"pass": bool(lo > -m and hi < m), "share_of_margin": share,
            "basis": "95% interval inside the margin"}


# ---------------------------------------------------------------------------
# the toolkit's own calibration
# ---------------------------------------------------------------------------
def awgn_like(iq, rng):
    """Plain white Gaussian noise with the power of `iq` (the negative control)."""
    p = float(np.mean(np.abs(np.asarray(iq, dtype=np.complex128)) ** 2))
    n = len(iq)
    return ((rng.standard_normal(n) + 1j * rng.standard_normal(n)) * np.sqrt(p / 2)).astype(np.complex64)


def calibrate(metric, recordings, shift, margin=None, rng=None, **kw):
    """The toolkit's own check, on pairs of real recordings of the same group (recordings as
    for real_vs_real_margin, each recording's arguments starting with iq):
      real vs real                       expected PASS
      AWGN of the same power vs real     expected FAIL (awgn_like replaces iq)
      shift(iq) vs real                  expected FAIL (a known-shifted copy; the step owner
                                         chooses the shift, it depends on the metric)
    The margin a group is judged with comes from the OTHER groups only (leave one group out):
    a margin built from the very pair it then judges would let that pair pass partly by
    construction. Needs at least two groups with two recordings. margin: a fixed margin
    instead (a number or a real_vs_real_margin result), used for every group.
    Returns {"margins" ({group: the margin used}), "rows" (one per pair and case: group, case,
    expected, result, share_of_margin, margin), "calibrated" (every row as expected),
    "as_expected" (share of rows)}."""
    rng = rng if rng is not None else np.random.default_rng(0)
    pairs = {g: items for g, items in recordings.items() if len(items) >= 2}
    if margin is None:
        # the metric once per recording; each group's margin from the others' values
        means = {g: [(None if (v := _metric_values(metric, it)) is None else float(v.mean()),)
                     for it in items] for g, items in pairs.items()}
        margins = {}
        for g in pairs:
            others = {h: v for h, v in means.items() if h != g}
            if not others:
                raise ValueError("calibrate needs at least two groups with two recordings "
                                 "(each group is judged with the others' margin)")
            margins[g] = real_vs_real_margin(lambda x: x, others)["margin"]
    else:
        m = float(margin["margin"] if isinstance(margin, dict) else margin)
        margins = {g: m for g in pairs}
    rows = []
    for group, items in pairs.items():
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                ra, rb = _args(items[a]), _args(items[b])
                cases = (("real vs real", ra, "PASS"),
                         ("AWGN vs real", (awgn_like(ra[0], rng),) + ra[1:], "FAIL"),
                         ("shifted vs real", (shift(ra[0]),) + ra[1:], "FAIL"))
                for case, ours, expected in cases:
                    eq = equivalent(held_out_check(metric, ours, rb, rng=rng, **kw), margins[group])
                    rows.append({"group": group, "case": case, "expected": expected,
                                 "result": "PASS" if eq["pass"] else "FAIL",
                                 "share_of_margin": eq["share_of_margin"], "margin": margins[group]})
    ok = [r["result"] == r["expected"] for r in rows]
    return {"margins": margins, "rows": rows, "calibrated": bool(ok) and all(ok),
            "as_expected": float(np.mean(ok)) if ok else 0.0}


# ---------------------------------------------------------------------------
# gate reports: the rules first
# ---------------------------------------------------------------------------
RULE_FIELDS = ("check", "metric", "rule")


def rules_fingerprint(rules):
    """A fingerprint of the pass rules: any change to them changes it."""
    canon = json.dumps([{k: str(r.get(k, "")) for k in RULE_FIELDS} for r in rules],
                       sort_keys=True, ensure_ascii=True)
    return "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _commit():
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True,
                           text=True, timeout=20)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return f"{v:.4g}"
    if isinstance(v, (list, tuple)):
        return " to ".join(_cell(x) for x in v)
    return str(v).replace("|", "/").replace("\n", " ")


def _rules_table(rules):
    lines = ["| Check | Metric | Pass rule |", "|---|---|---|"]
    lines += [f"| {_cell(r.get('check'))} | {_cell(r.get('metric'))} | {_cell(r.get('rule'))} |" for r in rules]
    return lines


def _report_path(step, path):
    return path if path else os.path.join(REPORT_DIR, f"{step}.md")


def write_pass_rules(step, rules, path=None, owner="", title=None):
    """Write the pass rules of a step BEFORE running it: docs/validation/<step>.md with section 1
    only, the rules' fingerprint, the date and the commit. Commit this file before the run:
    write_gate_report later refuses rules that differ. rules: [{"check", "metric", "rule"}]."""
    if not rules:
        raise ValueError("no rules")
    path = _report_path(step, path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    lines = [f"# Gate report: {title or step}", "",
             f"Owner: {owner} · Rules written: {datetime.date.today().isoformat()} · "
             f"Commit: {_commit() or 'unknown'}", "",
             "## 1. Pass rules (written BEFORE running)", ""] + _rules_table(rules) + [
             "", f"Rules fingerprint: {rules_fingerprint(rules)}", "",
             "(Sections 2-5 are written by write_gate_report after the run.)", ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return path


def _read_rules_file(path):
    """(fingerprint, the 'Owner: ... Rules written' header line) of a rules file, or (None, None)."""
    if not os.path.isfile(path):
        return None, None
    fp, head = None, None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if line.startswith("Rules fingerprint: ") and fp is None:
                fp = line[len("Rules fingerprint: "):].strip()
            elif line.startswith("Owner: ") and head is None:
                head = line
    return fp, head


def row_ok(row):
    """A result row is as required: its result equals what is expected (PASS by default; a
    negative control, V4, expects FAIL)."""
    return row.get("result") == row.get("expected", "PASS")


def write_gate_report(step, results, path=None):
    """Write docs/validation/<step>.md from `results` (format: docs/validation/TEMPLATE.md):
    pass rules (written first), recordings used, V1-V5 numbers, PASS / FAIL.

    results: {"rules": the same list given to write_pass_rules (refused if it differs from the
    file, or if there is no rules file), "rows": [{"check", "recording", "value", "interval",
    "margin", "result" ("PASS" / "FAIL"), "expected" (default "PASS"; "FAIL" for a negative
    control), "note"}], and optionally "title", "config", "seed", "data", "effect_sizes",
    "measured", "assumed", "notes", "fix" (what changes before the next run if it fails)}.
    The verdict is PASS only when there are rows and every row is as expected. Returns
    {"path", "verdict"}."""
    path = _report_path(step, path)
    rules = results.get("rules")
    if not rules:
        raise ValueError("results['rules'] is missing: give the rules written before the run")
    fp_file, head = _read_rules_file(path)
    if fp_file is None:
        raise ValueError(f"no rules file for {step}: write_pass_rules first (and commit it) "
                         "before running")
    if fp_file != rules_fingerprint(rules):
        raise ValueError(f"the pass rules differ from the ones written before the run "
                         f"({fp_file}); rules cannot change after a run")
    rows = results.get("rows") or []
    verdict = "PASS" if rows and all(row_ok(r) for r in rows) else "FAIL"
    lines = [f"# Gate report: {results.get('title') or step}", "", head or "", "",
             f"Report written: {datetime.date.today().isoformat()} · Commit: {_commit() or 'unknown'} · "
             f"Config: {results.get('config') or '-'} · Seed: {_cell(results.get('seed')) or '-'}", "",
             "## 1. Pass rules (written BEFORE running)", ""] + _rules_table(rules) + [
             "", f"Rules fingerprint: {fp_file}", "",
             "## 2. Data", "", results.get("data") or "-", "",
             "## 3. Results", "",
             "| Check | Recording | Value | 95% interval | Margin / tolerance | Result | Note |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        res = r.get("result", "")
        if r.get("expected", "PASS") == "FAIL":
            res = f"{res} ({'as required' if res == 'FAIL' else 'should FAIL'})"
        lines.append("| " + " | ".join(_cell(r.get(k)) for k in ("check", "recording", "value",
                                                                  "interval", "margin"))
                     + f" | {res} | {_cell(r.get('note'))} |")
    lines += ["", "Effect sizes:", "", results.get("effect_sizes") or "-", "",
              "## 4. Verdict", "", f"**{verdict}**"
              + (f" ({sum(not row_ok(r) for r in rows)} of {len(rows)} rows not as required)"
                 if verdict == "FAIL" and rows else ""), ""]
    if verdict == "FAIL":
        lines += [f"What changes before the next run: {results.get('fix') or '-'}", ""]
    lines += ["## 5. Measured vs assumed", "",
              "- Measured from the data: " + ("; ".join(results.get("measured") or []) or "-"),
              "- Assumed (with source or range): " + ("; ".join(results.get("assumed") or []) or "-"), ""]
    if results.get("notes"):
        lines += ["## Notes", "", results["notes"], ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return {"path": path, "verdict": verdict}

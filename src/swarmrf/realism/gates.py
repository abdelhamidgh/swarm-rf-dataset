"""The validation toolkit  (owner: Member 1, Mohammad Maali).

Every step is judged with these functions (protocol V1-V5 in docs/validation/README.md).
The toolkit is itself calibrated: real-vs-real must PASS, AWGN must FAIL, a
known-shifted copy must FAIL.

Statistics rules: one recording = one unit; block bootstrap for 95% intervals;
effect sizes; "matches real data" = equivalence inside the real-vs-real margin.
"""
from ._todo import not_built


def real_vs_real_margin(metric, recordings):
    """V3: the natural spread of `metric` between real recordings of the same drone and
    flight mode. `metric(iq, mask) -> float`. Returns {"low", "high", "values"} (95%)."""
    not_built("real_vs_real_margin", "Member 1")


def held_out_check(metric, ours, real):
    """V2: compare `metric` on our result vs a held-out real recording.
    Returns {"ours", "real", "difference", "interval"}."""
    not_built("held_out_check", "Member 1")


def block_bootstrap(values, block, n_boot=1000, rng=None):
    """95% interval of the mean of a time series, resampling blocks of `block`
    consecutive values (samples close in time are not independent)."""
    not_built("block_bootstrap", "Member 1")


def write_gate_report(step, results, path=None):
    """Write docs/validation/<step>.md from `results` (format: docs/validation/TEMPLATE.md):
    pass rules (written first), recordings used, V1-V5 numbers, PASS / FAIL."""
    not_built("write_gate_report", "Member 1")

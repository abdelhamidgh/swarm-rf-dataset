"""Shadowing  (owner: Member 3, Abdelhamid). Layer B2.

A log-normal gain S (dB) per link, added to the message's SNR after B1:  S ~ Normal(0, sigma^2).
  sigma: cfg.shadow_model "fixed" -> cfg.shadow_sigma_db;
         "tr36777_rma" / "tr36777_uma" -> from the drone's altitude h (3GPP TR 36.777 Table B-3, LOS):
             RMa-AV 4.2 exp(-0.0046 h),  UMa-AV 4.64 exp(-0.0066 h)
  The layer is on when cfg.shadow_sigma_db > 0.
  Over time: R(dt) = exp(-|dt| / tau), tau = cfg.shadow_decorr_s (Gudmundson 1991; 3GPP TR 38.901
  eq. 7.4-5 with dx = v dt). tau = 0 (default): one value per link per pair (B1 holds each drone in
  one place per pair). Values are drawn exactly for any order of the times (Ornstein-Uhlenbeck
  process conditioned on the nearest earlier and later values of the same link).
Each link has its own random stream, so the order of the messages and of the links does not matter.

Validation: docs/validation/B2_shadowing.md.
"""
import bisect
import zlib

import numpy as np

SHADOW_MODELS = ("fixed", "tr36777_rma", "tr36777_uma")


def sigma_db(cfg, h_m=None):
    """Shadowing standard deviation for a drone at altitude h_m."""
    if cfg.shadow_model == "fixed":
        return float(cfg.shadow_sigma_db)
    if h_m is None:
        raise ValueError(f"shadow_model {cfg.shadow_model!r} needs the drone's altitude")
    if cfg.shadow_model == "tr36777_rma":
        return float(4.2 * np.exp(-0.0046 * h_m))
    return float(4.64 * np.exp(-0.0066 * h_m))


def _link_key(link):
    return zlib.crc32(repr(link).encode("utf-8"))


class ShadowProcess:
    """One shadowing value per (link, time); 0 dB when shadow_sigma_db is 0."""

    def __init__(self, cfg, rng):
        self.cfg = cfg
        self._key = int(rng.integers(2 ** 63)) if rng is not None else 0
        self._links = {}            # link -> (rng, sigma, sorted times, values)

    def shadow_db(self, link, t_s, h_m=None):
        if self.cfg.shadow_sigma_db == 0:
            return 0.0
        if link not in self._links:
            rng = np.random.default_rng([self._key, 1, _link_key(link)])
            self._links[link] = (rng, sigma_db(self.cfg, h_m), [], [])
        rng, sig, ts, xs = self._links[link]
        tau = float(self.cfg.shadow_decorr_s)
        if tau <= 0:                                   # one value per link per pair
            if not xs:
                ts.append(0.0)
                xs.append(float(sig * rng.standard_normal()))
            return xs[0]
        t = float(t_s)
        i = bisect.bisect_left(ts, t)
        if i < len(ts) and ts[i] == t:
            return xs[i]
        mean, var = 0.0, sig ** 2
        a = (ts[i - 1], xs[i - 1]) if i > 0 else None
        b = (ts[i], xs[i]) if i < len(ts) else None
        if a and b:                                    # between two known values (OU bridge)
            ra, rb = np.exp(-(t - a[0]) / tau), np.exp(-(b[0] - t) / tau)
            rab = ra * rb
            den = 1 - rab ** 2
            mean = ((ra - rb * rab) * a[1] + (rb - ra * rab) * b[1]) / den
            var = sig ** 2 * (1 - (ra ** 2 + rb ** 2 - 2 * ra * rb * rab) / den)
        elif a or b:
            t0, x0 = a or b
            r = np.exp(-abs(t - t0) / tau)
            mean, var = r * x0, sig ** 2 * (1 - r ** 2)
        x = float(mean + np.sqrt(max(var, 0.0)) * rng.standard_normal())
        ts.insert(i, t)
        xs.insert(i, x)
        return x

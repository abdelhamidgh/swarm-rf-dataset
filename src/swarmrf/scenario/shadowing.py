"""Shadowing + antenna  (owner: Member 3, Abdelhamid). Layer B2.

A slowly changing log-normal gain per link (sender -> ground receiver): standard deviation
cfg.shadow_sigma_db (4 dB clear view, 6-8 dB blocked; 3GPP TR 38.901), correlated over
cfg.shadow_decorr_s seconds.

Validation: docs/validation/B2_shadowing.md (V1 the spread and correlation come back as set;
inside the 3GPP / AERPAW range; "off" must fail).
"""
from ..realism._todo import not_built


class ShadowProcess:
    """One shadowing value per (link, time); 0 dB when shadow_sigma_db is 0."""

    def __init__(self, cfg, rng):
        self.cfg, self.rng = cfg, rng

    def shadow_db(self, link, t_s):
        if self.cfg.shadow_sigma_db == 0:
            return 0.0
        not_built("ShadowProcess.shadow_db", "Member 3")

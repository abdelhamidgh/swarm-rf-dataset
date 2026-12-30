"""Phase B: environment layers and scenarios (docs/PHASE_B_PLAN.md).

One file per layer and owner. Every layer is OFF by default, so the pipeline output stays
exactly as before. A layer that is switched on but not built yet stops with
NotImplementedError naming its owner.

Chain for one message (realism.chain.MessageChain, with a ScenarioChannel):
    frequency shift -> fading phase + echoes (B3, B4) -> receiver flaws
    -> loudness last: msg_snr_db + distance (B1) + shadowing (B2) + fading power (B3)
The whole signal: background subset (B6) -> extra noise (B5) -> 12-bit rounding.
Labels: packet loss (B8) decides who hears a message (ACKs, resends).

Validation: docs/validation/README.md (V1-V5) + the validation ring of the plan.
"""
from .channel import ScenarioChannel  # noqa: F401

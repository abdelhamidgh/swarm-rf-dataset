"""Phase A realism: make our messages look recorded by the same receiver.

One file per member (see docs/PHASE_A_PLAN.md). Every step is OFF by default, so
the pipeline output stays exactly as before until a step is switched on in the
config. A step that is switched on but not built yet stops with
NotImplementedError naming its owner, so nothing is skipped silently.

Order for one message (realism.chain.MessageChain):
    frequency shift -> loudness (fixed or vs the noise floor) -> receiver flaws
then the message is added in a real gap, and the total is rounded once (adc_bits).

Every step is validated with the protocol in docs/validation/README.md (V1-V5).
"""
from .chain import MessageChain  # noqa: F401

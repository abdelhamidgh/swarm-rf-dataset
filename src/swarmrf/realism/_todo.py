"""Helper for steps that are not built yet."""


def not_built(step, owner):
    raise NotImplementedError(
        f"{step} is not built yet (owner: {owner}). It is switched on in the config; "
        f"switch it off or wait for the owner's PR. See docs/PHASE_A_PLAN.md.")

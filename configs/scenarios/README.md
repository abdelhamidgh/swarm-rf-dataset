# Scenario presets (Phase B)

One YAML file per scenario, merged over the base config (`swarmrf.scenario.presets.apply_scenario`).
A scenario may only use values **inside the validated ranges** of each layer (see
`docs/validation/PHASE_B_STATUS.md` once the layers pass). A preset outside them is named `stress_*` and is
never called realistic.

Planned (values filled in after validation, Member 3): `countryside`, `city`, `far`, `stress_heavy`.
`example.yaml` shows the format with every layer off.

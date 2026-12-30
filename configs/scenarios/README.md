# Scenario presets (Phase B)

One YAML file per scenario, merged over the base config (`swarmrf.scenario.presets.apply_scenario`).
A scenario may only use values **inside the validated ranges** of each layer (see
`docs/validation/PHASE_B_STATUS.md` once the layers pass). A preset outside them is named `stress_*` and is
never called realistic.

Built (Member 3; B1, B2, B8 only until the other layers pass):
- `open_field`: two-ray ground, shadowing 2.8 dB, packet loss.
- `countryside`: 3GPP TR 36.777 RMa-AV path loss and shadowing (from altitude), packet loss.
- `city`: 3GPP TR 36.777 UMa-AV path loss and shadowing (LOS only: optimistic below 100 m), packet loss.
Planned: `far`, `stress_heavy`.
`example.yaml` shows the format with every layer off.

"""Single source of truth for every pipeline parameter.

All stages read their settings from a Config object. Defaults live here;
configs/default.yaml documents them and can override them.
"""
from dataclasses import dataclass, asdict, field


@dataclass
class Config:
    # --- radio / capture ---
    fs_hz: int = 60_000_000          # sample rate of the source recordings
    fc_hz: float = 2.4375e9          # center frequency

    # --- conditioning (Stage 1) ---
    activity_win_ms: float = 0.2     # sliding window for the power envelope
    activity_k: float = 5.0          # threshold = k * median(envelope)

    # --- combining the drones (Stage 2) ---
    min_gap_ms: float = 0.5          # ignore silent gaps shorter than this
    background: str = "zero"         # "zero" = Level 0: exact silence between bursts
                                     # "recorded" = keep the recordings' natural background

    # --- synthesis + injection (Stage 4) ---
    slot_ms: float = 2.0             # TDMA slots for inter-drone MESSAGES: D1, D2, D1, ... from sample 0
    insert_prob: float = 0.4         # fraction of silent gaps that get a packet
    sps: int = 20                    # samples per QPSK symbol
    rrc_beta: float = 0.35           # root-raised-cosine roll-off
    use_real_messages: bool = True   # True: real protocol msgs; False: random bits
    msg_power: float = 1.0           # fixed message power; recordings are normalized to average power 1.0

    # --- assembly + labeling (Stage 5) ---
    example_ms: float = 5.0          # length of each labeled example
    split_fracs: tuple = (0.6, 0.2, 0.2)   # train / val / test, by RECORDING
    min_packet_overlap: float = 0.5  # packet counts only if >= this fraction is inside the example
    min_active_frac: float = 0.02    # drone counts as active if it transmits >= this fraction of the example

    # --- reproducibility ---
    seed: int = 7

    @classmethod
    def from_yaml(cls, path):
        import yaml
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        return cls(**data)

    def to_dict(self):
        return asdict(self)

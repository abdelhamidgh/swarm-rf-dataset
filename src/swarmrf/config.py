"""Single source of truth for every pipeline parameter.

All stages read their settings from a Config object. Defaults live here;
configs/default.yaml documents them and can override them.
"""
from dataclasses import dataclass, asdict, field

from .noise import NOISE_TYPES

BACKGROUND_MODES = ("zero", "both_real", "one_real")
SNR_MODES = ("fixed", "floor")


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

    # --- traffic (Stage 4): how messages are chosen; see docs/TRAFFIC_SPEC.md ---
    traffic_mode: str = "per_gap"    # "per_gap": one message in some gaps (coin flip)
                                     # "simulated": timers, events, ACKs, MAC (traffic spec)
    mac: str = "tdma"                # channel access: "tdma" (slots) | "csma" (listen, back off)
    gap_start: str = "first"         # a message blocked by a recorded burst waits for a later gap and starts:
                                     # "first" = at its start, 0.1 ms after the burst (as before) | "random" =
                                     # anywhere in it where it fits (W2b fix, docs/validation/whole_dataset_w2b_*)
    include_gcs: bool = True         # the GCS (id 255) shares the channel with the drones
    beacon_hz: float = 1.0           # MAVLink heartbeat practice (sourced)
    position_hz: float = 5.0         # PX4 GLOBAL_POSITION_INT, 5 Hz, NORMAL mode (sourced)
    collision_warning_per_min: float = 4.0   # placeholder, "busy mission" scenario
    task_assign_per_min: float = 12.0        # placeholder, "busy mission" scenario
    timer_jitter: float = 0.25       # RFC 5148: each interval shortened by 0..25% (max 1/4);
                                     # the base interval is set so the AVERAGE rate stays at the sourced rate
    ack_required: tuple = ("TASK_ASSIGN", "COLLISION_WARNING")
    ack_delay_ms: tuple = (1.0, 5.0) # receiver's processing time before its ACK (placeholder)
    ack_timeout_ms: float = 250.0    # no ACK by then -> resend (placeholder)
    max_retries: int = 3             # resends per message (same seq_no)
    loss_prob: float = 0.0           # receive-side loss, only to exercise resends (0 = Level 0)
    csma_backoff_us: float = 20.0    # CSMA back-off unit (placeholder, 802.11-like)
    csma_cw: int = 16                # CSMA back-off window: 0..cw-1 units
    max_queue_delay_ms: float = 1000.0   # a message waiting longer is dropped as expired

    # --- noise (Level 1), see noise.py ---
    noise_type: str = "none"        # "none" = Level 0: no added noise (default)
                                     # "awgn" = white Gaussian noise on every sample
                                     # "fitted" = noise copied from our recordings' quiet parts
    noise_snr_db: float = 10.0       # message power (msg_power) over the added noise power, in dB
    noise_model_path: str = ""       # "fitted" only: the folder made by scripts/fit_noise_model.py (each pair
                                     # uses its two recordings' models) or one model file (e.g. pooled.json).
                                     # A relative path counts from the folder you RUN from: fit and build
                                     # from the same folder (e.g. src), or give the full path.

    # --- Phase A realism (see docs/PHASE_A_PLAN.md, src/swarmrf/realism/) ---
    # Every default below is OFF, so the output stays exactly as before.
    background_mode: str = "zero"    # "zero" = gaps exact zero (Level 0) | "both_real" = both
                                     # recordings' real background (same as background: recorded)
                                     # | "one_real" = ONE real noise at ONE level: B scaled to A's floor,
                                     #   A kept everywhere, B's samples where only B transmits (Member 4)
    snr_mode: str = "fixed"          # "fixed" = every message at msg_power | "floor" = message power
                                     # set from the recording's noise floor and msg_snr_db (Member 3)
    msg_snr_db: float = 20.0         # target message SNR vs the noise floor (snr_mode: floor only)
    freq_shift_ppm: float = 0.0      # transmitter frequency offset per drone, +-ppm (0 = off, Member 2)
    receiver_flaws_dir: str = ""     # folder of per-recording measurement JSON files ("" = off);
                                     # used for floor_power and receiver flaws (Members 1 + 2)
    apply_receiver_flaws: bool = False   # apply the measured I/Q imbalance + filter edge to messages
    adc_bits: int = 0                # 0 = no rounding | 12 = round our messages the way recording A's
                                     # 12-bit receiver rounds (Member 2, docs/validation/A6_rounding.md)
    adc_converter_dir: str = ""      # folder of per-recording converter files (adc_bits > 0), made by
                                     # scripts/measure_converter.py
    adc_full_scale: float = 1.0      # not used: each recording's limits are in its converter file
                                     # (kept so older config files still load)

    # --- Phase B scenarios (docs/PHASE_B_PLAN.md, src/swarmrf/scenario/) ---
    # Every default below is OFF, so the output stays exactly as before.
    scenario: str = ""               # scenario name (configs/scenarios/<name>.yaml), label only
    background_condition: str = ""   # B6 (Member 4): "" = every recording | clean | blue | wifi | both
    distance_model: str = "off"      # B1 (Member 3): off | free_space | two_ray | tr36777_rma | tr36777_uma
    ref_distance_m: float = 100.0    # B1: msg_snr_db is the SNR of a drone at this 3-D distance ...
    ref_altitude_m: float = 60.0     # B1: ... and this altitude (the reference drone)
    drone_altitude_m: tuple = (30.0, 120.0)     # B1: altitude range of the drones
    drone_horizontal_m: tuple = (50.0, 500.0)   # B1: horizontal distance range to the receiver
    rx_height_m: float = 1.5         # B1: ground receiver antenna height
    shadow_sigma_db: float = 0.0     # B2 (Member 3): 0 = off; else on (and the value for "fixed")
    shadow_model: str = "fixed"      # B2: fixed | tr36777_rma | tr36777_uma (sigma from altitude)
    shadow_decorr_s: float = 0.0     # B2: correlation time; 0 = one value per link per pair
    fading: str = "off"              # B3 (Member 2): off | rician
    rician_k_db: float = 10.0        # B3: Rician K factor
    echoes: str = "off"              # B4 (Member 2): off | two_ray | taps
    echo_delay_spread_ns: float = 30.0   # B4: RMS delay spread of all paths, direct one included (3GPP)
    extra_noise_db: float = 0.0      # B5 (Member 2): floor rise of the whole signal (0 = off)
    extra_noise_type: str = "fitted" # B5: fitted (recording A's own noise shape) | awgn (flat)
    loss_model: str = "off"          # B8 (Member 3): off | a2a_qpsk (drone-to-drone packet loss)
    a2a_tx_power_dbm: float = 16.0   # B8: e.i.r.p. (ETSI EN 300 328: 20 dBm, 10 dBm/MHz x 4.05 MHz)
    a2a_noise_figure_db: float = 8.0 # B8: receiver noise figure (USRP B210 < 8 dB; AD9361 3 dB)
    a2a_ple: float = 2.0             # B8: air-to-air path-loss exponent (2 = free space)
    gcs_position_m: tuple = (20.0, 0.0, 1.5)    # B8: where the GCS (id 255) stands on the ground

    # --- assembly + labeling (Stage 5) ---
    example_ms: float = 5.0          # length of each labeled example (swarm patterns need
                                     # hundreds of ms; team decision pending, see TRAFFIC_SPEC)
    split_fracs: tuple = (0.6, 0.2, 0.2)   # train / val / test, by RECORDING
    allow_same_drone_pairs: bool = False   # False (default, supervisor's preference): a pair is
                                           # two DIFFERENT drone models. True: same-model pairs allowed
    max_pairs_per_recording: int = 0  # 0 = every pair; n = each recording in at most n pairs (disk)
    all_recordings_split: str = ""   # "" = split by split_fracs; "test" (or train / val) = every
                                     # recording in that one split (an extra test set of new recordings)
    min_packet_overlap: float = 0.5  # packet counts only if >= this fraction is inside the example
    min_active_frac: float = 0.02    # drone counts as active if it transmits >= this fraction of the example

    # --- reproducibility ---
    seed: int = 7

    def __post_init__(self):
        self._check_phase_b()
        if self.gap_start not in ("first", "random"):
            raise ValueError(f"gap_start must be 'first' or 'random', got {self.gap_start!r}")
        if self.all_recordings_split not in ("", "train", "val", "test"):
            raise ValueError("all_recordings_split must be '' (split by split_fracs), 'train', 'val' or "
                             f"'test', got {self.all_recordings_split!r}")
        if self.background_mode not in BACKGROUND_MODES:
            raise ValueError(f"background_mode must be one of {BACKGROUND_MODES}, "
                             f"got {self.background_mode!r}")
        if self.snr_mode not in SNR_MODES:
            raise ValueError(f"snr_mode must be one of {SNR_MODES}, got {self.snr_mode!r}")
        if not 0 <= self.freq_shift_ppm <= 100:      # real radios: about 20; catches a value in Hz
            raise ValueError("freq_shift_ppm is in parts per million (0 = off, 20 = typical, "
                             f"at most 100), got {self.freq_shift_ppm!r}")
        if self.adc_bits < 0:
            raise ValueError("adc_bits must be 0 (off) or the number of ADC bits, e.g. 12")
        if self.adc_bits and not self.adc_converter_dir:
            raise ValueError("adc_bits > 0 needs adc_converter_dir (the converter files made by "
                             "scripts/measure_converter.py)")
        if self.snr_mode == "floor" and not self.receiver_flaws_dir:
            raise ValueError("snr_mode 'floor' needs receiver_flaws_dir (the measurement files "
                             "that hold each recording's floor_power)")
        if self.apply_receiver_flaws and not self.receiver_flaws_dir:
            raise ValueError("apply_receiver_flaws needs receiver_flaws_dir (the measurement files "
                             "that hold each recording's flaws); without it no flaws would be applied")
        if self.noise_type not in NOISE_TYPES:
            raise ValueError(f"noise_type must be one of {NOISE_TYPES}, got {self.noise_type!r}")
        if self.adc_bits and self.noise_type != "none":
            raise ValueError("adc_bits > 0 with added noise (noise_type) is not supported yet: the "
                             "noise is added after the rounding, so the examples would not be on "
                             "the receiver's codes (the fitted-noise version needs its own wiring)")
        if self.noise_type == "fitted" and not self.noise_model_path:
            raise ValueError("noise_type 'fitted' needs noise_model_path (make it with "
                             "scripts/fit_noise_model.py)")

    def _check_phase_b(self):
        from .scenario.background import CONDITIONS
        from .scenario.extra_noise import EXTRA_NOISE_TYPES
        from .scenario.fading import ECHO_MODELS, FADING_MODELS
        from .scenario.loss import LOSS_MODELS
        from .scenario.pathloss import PATHLOSS_MODELS
        from .scenario.shadowing import SHADOW_MODELS
        for name, value, allowed in (("background_condition", self.background_condition, CONDITIONS),
                                     ("distance_model", self.distance_model, PATHLOSS_MODELS),
                                     ("shadow_model", self.shadow_model, SHADOW_MODELS),
                                     ("fading", self.fading, FADING_MODELS),
                                     ("echoes", self.echoes, ECHO_MODELS),
                                     ("extra_noise_type", self.extra_noise_type, EXTRA_NOISE_TYPES),
                                     ("loss_model", self.loss_model, LOSS_MODELS)):
            if value not in allowed:
                raise ValueError(f"{name} must be one of {allowed}, got {value!r}")
        if self.shadow_sigma_db < 0 or self.extra_noise_db < 0 or self.shadow_decorr_s < 0:
            raise ValueError("shadow_sigma_db, shadow_decorr_s and extra_noise_db must be >= 0")
        if self.ref_distance_m <= 0 or self.rx_height_m < 0:
            raise ValueError("ref_distance_m must be > 0 and rx_height_m >= 0")
        if self.extra_noise_db > 0 and not self.receiver_flaws_dir:
            raise ValueError("extra_noise_db needs receiver_flaws_dir (the measurement files that hold "
                             "each recording's floor_power and noise shape)")
        if self.extra_noise_db > 0 and self.background != "recorded" and self.background_mode == "zero":
            raise ValueError("extra_noise_db raises a real noise floor: it needs background_mode "
                             "one_real or both_real (zero has silent gaps)")
        for name in ("drone_altitude_m", "drone_horizontal_m"):
            lo, hi = getattr(self, name)
            if not 0 <= lo <= hi:
                raise ValueError(f"{name} must be (low, high) with 0 <= low <= high")
        if self.drone_altitude_m[0] <= self.rx_height_m:
            raise ValueError("drone_altitude_m must be above rx_height_m")
        if self.ref_distance_m < abs(self.ref_altitude_m - self.rx_height_m):
            raise ValueError("ref_distance_m is shorter than the reference drone's height above "
                             "the receiver")
        if self.distance_model == "two_ray" and (self.fading != "off" or self.echoes != "off"):
            raise ValueError("distance_model two_ray already holds the ground reflection; with "
                             "fading or echoes on it would be counted twice")
        if not 0 < self.echo_delay_spread_ns <= 1000:      # catches a value in seconds or samples
            raise ValueError("echo_delay_spread_ns is in nanoseconds (0 < value <= 1000), got "
                             f"{self.echo_delay_spread_ns!r}")
        if self.a2a_ple <= 0 or self.a2a_noise_figure_db < 0:
            raise ValueError("a2a_ple must be > 0 and a2a_noise_figure_db >= 0")
        if self.loss_model != "off" and self.traffic_mode != "simulated":
            raise ValueError("loss_model needs traffic_mode: simulated (per_gap has no ACKs)")

    @classmethod
    def from_yaml(cls, path):
        import yaml
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        return cls(**data)

    def to_dict(self):
        return asdict(self)

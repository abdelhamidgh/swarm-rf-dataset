"""The measurement file: one JSON per recording  (format owner: Member 3, written by Member 1).

File name: the recording's .dat name, as for the noise models
(noise_model.recording_model_names + model_file_name), e.g. MA1_0010_01.json, in the
folder cfg.receiver_flaws_dir. A file named default.json is used for any recording
without its own file (the dummy folder configs/realism/dummy/ has only default.json,
so everyone can build before the real measurements exist).
"""
import json
import os

from ..noise_model import model_file_name

MEASUREMENT_KEYS = (
    "floor_power",         # receiver noise power, measured only when the band is off
    "band_low_mhz",        # switching band signal (e.g. video link), offset from centre; null = none
    "band_high_mhz",
    "band_on_frac",        # share of quiet time the band is on (0..1)
    "q_gain",              # I/Q imbalance: Q amplitude / I amplitude
    "iq_phase_deg",        # I/Q imbalance: phase error
    "image_rejection_db",  # how much weaker the mirror image is than the signal
    "filter_edge_db",      # drop of the receiver filter at the band edge vs the centre
)


def check_measurements(m, where="measurement file"):
    missing = [k for k in MEASUREMENT_KEYS if k not in m]
    if missing:
        raise ValueError(f"{where} is missing {missing} (format: swarmrf.realism.params)")
    if m["floor_power"] is not None and not m["floor_power"] > 0:
        raise ValueError(f"{where}: floor_power must be > 0")
    return m


def load_measurements(folder, recording_name):
    """The measurement dict for one recording (its own file, else default.json)."""
    for fname in (model_file_name(recording_name), "default.json"):
        path = os.path.join(folder, fname)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                return check_measurements(json.load(f), where=path)
    raise FileNotFoundError(f"no measurement file for {recording_name!r} in {folder} "
                            f"(and no default.json)")


def pair_floor_power(mode, meas_a, meas_b):
    """The noise floor the messages sit on, for each background mode:
    one_real -> A's floor (B is scaled to A's level); both_real -> A + B (two noises add up);
    zero -> A's floor as the reference level (the gaps themselves are zero)."""
    if meas_a is None:
        return None
    if mode == "both_real" and meas_b is not None:
        return meas_a["floor_power"] + meas_b["floor_power"]
    return meas_a["floor_power"]

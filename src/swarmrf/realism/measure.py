"""Measuring the recordings  (owner: Member 1, Mohammad Maali).

Output: one measurement JSON per recording (format: realism.params). Read by the
loudness step (floor_power) and the receiver-flaws step.

Validation (docs/validation/README.md):
  V1  inject a synthetic band / known flaws into real noise and recover them
      (floor error <= 0.2 dB); the two I/Q methods (burst mirror vs noise) must agree.
  V2/V3  floors and flaws of two runs of the same drone compared (real-vs-real margin).
"""
from ._todo import not_built


def find_band(iq, mask, fs):
    """Find a switching band signal (e.g. a video link) in the quiet gaps.

    Returns {"band_low_mhz", "band_high_mhz", "band_on_frac", "band_on_mask"}
    (band_on_mask: bool array, True where the band is on), or no band
    (band_low_mhz = band_high_mhz = None, band_on_frac = 0.0)."""
    not_built("find_band", "Member 1")


def measure_floor(iq, mask, band_mask=None):
    """Mean power of the receiver noise: quiet samples (mask False) where the band is
    OFF (band_mask False). Returns a float (same units as iq power)."""
    not_built("measure_floor", "Member 1")


def measure_receiver_flaws(iq, mask, fs):
    """The receiver's flaws, measured from the real bursts (mirror / image) and the noise.

    Returns {"q_gain", "iq_phase_deg", "image_rejection_db", "filter_edge_db"}."""
    not_built("measure_receiver_flaws", "Member 1")

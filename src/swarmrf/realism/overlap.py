"""Does a message overlap a band signal?  (owner: Member 3; band times measured by Member 1)

A band signal (for example a drone's video link) switches on and off inside the quiet gaps.
Member 1's `<recording>_band_times.csv` lists, per recording:
  "on" rows       when each band is on (start_sample, end_sample) and where (low_mhz..high_mhz)
  "checked" rows  the stretches Member 1 looked at; outside them the band state is unknown

A message overlaps a band when they share time AND frequency. The message occupies
centre +- (fs / sps) * (1 + rrc_beta) / 2 (the RRC pulse's bandwidth), its centre being its
frequency shift. Which recordings' bands matter depends on the background mode:
  zero       none: the gaps are exact zero, so no band is there (False)
  one_real   recording A's (its real gaps are kept)
  both_real  A's and B's
Answers: True / False, or None when it cannot be known (outside the checked stretches and
no "on" interval overlaps).

Validation: docs/validation/A5_insertion.md (V1c known truth, V4 (c)).
"""
import os

import numpy as np

from ..noise_model import model_file_name


class BandTimes:
    """One recording's band times (sample indices of that recording)."""

    def __init__(self, on, checked):
        # on: rows (start, end, low_mhz, high_mhz); checked: rows (start, end)
        self.on = np.asarray(on, dtype=np.float64).reshape(-1, 4)
        self.checked = np.asarray(checked, dtype=np.float64).reshape(-1, 2)

    @classmethod
    def load(cls, path):
        import pandas as pd
        d = pd.read_csv(path)
        on = d[d["what"] == "on"][["start_sample", "end_sample", "low_mhz", "high_mhz"]]
        chk = d[d["what"] == "checked"][["start_sample", "end_sample"]]
        return cls(on.to_numpy(dtype=float), chk.to_numpy(dtype=float))

    def _checked_fully(self, s, e):
        """True if [s, e) lies inside the union of the checked stretches."""
        if not len(self.checked):
            return False
        c = self.checked[np.argsort(self.checked[:, 0])]
        pos = s
        for a, b in c:
            if a > pos:
                break
            if b > pos:
                pos = b
            if pos >= e:
                return True
        return pos >= e

    def overlap(self, s, e, f_lo_mhz, f_hi_mhz, use_frequency=True, frequency_first=True):
        """True / False / None for a message on samples [s, e) at f_lo..f_hi MHz.

        Frequency first (team decision P4.2, 19 Dec): if no band of this recording, at any
        time, shares the message's frequencies, the answer is False even outside the checked
        time (assumes find_band lists every band of the recording). Only bands that share
        frequencies need the time check. `frequency_first=False` gives the old rule (V4c')."""
        on = self.on
        if use_frequency and len(on):
            on = on[(on[:, 2] <= f_hi_mhz) & (on[:, 3] >= f_lo_mhz)]
            if frequency_first and not len(on):
                return False
        elif use_frequency and frequency_first:
            return False                               # the recording has no band at all
        t = (on[:, 0] < e) & (on[:, 1] > s) if len(on) else np.zeros(0, bool)
        if t.any():
            return True
        return False if self._checked_fully(s, e) else None


def band_times_path(folder, recording_name):
    return os.path.join(folder, model_file_name(recording_name)[:-5] + "_band_times.csv")


def load_band_times(folder, recording_name):
    """The recording's BandTimes, or None when it has no band-times file (e.g. the dummy folder)."""
    if not folder:
        return None
    path = band_times_path(folder, recording_name)
    return BandTimes.load(path) if os.path.isfile(path) else None


def message_half_width_mhz(cfg, fs):
    """Half of the message's occupied bandwidth, in MHz."""
    return (fs / cfg.sps) * (1 + cfg.rrc_beta) / 2 / 1e6


def band_sources(mode, times_a, times_b):
    """The band times that matter for a background mode: [] means 'no band in the gaps'
    (zero), [None] means unknown."""
    if mode == "zero":
        return []
    if mode == "one_real":
        return [times_a]
    return [times_a, times_b]                 # both_real


def label_overlaps(records, sources, cfg, fs):
    """Add `overlaps_band` (time AND frequency) and `band_on_during_msg` (time only) to every
    inserted record of the insertion log, in place."""
    half = message_half_width_mhz(cfg, fs)
    for r in records:
        if not r.get("inserted"):
            continue
        s, e = int(r["pkt_start"]), int(r["pkt_end"])
        centre = float(r.get("freq_shift_hz", 0.0)) / 1e6
        both, timeonly = [], []
        for src in sources:
            if src is None:
                both.append(None)
                timeonly.append(None)
            else:
                both.append(src.overlap(s, e, centre - half, centre + half))
                timeonly.append(src.overlap(s, e, centre - half, centre + half, use_frequency=False))
        r["overlaps_band"] = _combine(both)
        r["band_on_during_msg"] = _combine(timeonly)
    return records


def _combine(answers):
    """True if any source says True; False if all say False (or there is no source); else None."""
    if any(a is True for a in answers):
        return True
    if all(a is False for a in answers):
        return False
    return None

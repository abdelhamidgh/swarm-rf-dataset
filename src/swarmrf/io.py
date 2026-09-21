"""Reading and writing: raw .dat IQ, conditioned .npz archives, and the catalog."""
import csv
import numpy as np


def read_iq_dat(path):
    """Read a DroneDetect .dat file (interleaved float32 I,Q) into complex64."""
    raw = np.fromfile(path, dtype="float32")
    return raw.view(np.complex64)


def save_conditioned(path, iq, mask, meta):
    """Save one conditioned drone stream (Stage 1 output)."""
    np.savez(path, iq=iq, mask=mask, meta=np.array([meta], dtype=object))


def load_conditioned(path):
    """Load a conditioned .npz -> (iq, mask, meta_dict)."""
    d = np.load(path, allow_pickle=True)
    return d["iq"], d["mask"], dict(d["meta"][0])


def save_combined(path, combined_iq, slot_map, gap_list, meta):
    """Save one TDMA overlay stream (Stage 2 output)."""
    np.savez(path,
             combined_iq=combined_iq,
             slot_map=np.array(slot_map, dtype=object),
             gap_list=np.array(gap_list, dtype=object),
             meta=np.array([meta], dtype=object))


def load_combined(path):
    d = np.load(path, allow_pickle=True)
    return d["combined_iq"], list(d["slot_map"]), list(d["gap_list"]), dict(d["meta"][0])


CATALOG_FIELDS = ["drone_model", "condition", "source_file",
                  "conditioned_npz_path", "fs_hz", "fc_hz",
                  "duration_s", "activity_fraction"]


def write_catalog(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CATALOG_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_catalog(path):
    import pandas as pd
    return pd.read_csv(path)

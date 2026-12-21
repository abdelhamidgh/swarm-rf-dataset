"""Which recordings form the background  (owner: Member 4, Ahmad Milhem). Layer B6.

cfg.background_condition: "" = every recording in the catalog (as before), or one DroneDetect
subset: "clean", "blue" (Bluetooth), "wifi", "both". The real Wi-Fi / Bluetooth in those
recordings is the interference layer.

Validation: docs/validation/B6_interference.md (with Member 1's burst statistics: inside the
real-vs-real margin of held-out BLUE / WIFI recordings; CLEAN vs BLUE detected as different).
"""
from ..realism._todo import not_built

CONDITIONS = ("", "clean", "blue", "wifi", "both")


def select_background(catalog, condition):
    """The catalog rows of one subset. condition "" returns the catalog unchanged."""
    if condition == "":
        return catalog
    not_built(f"select_background(condition={condition!r})", "Member 4")

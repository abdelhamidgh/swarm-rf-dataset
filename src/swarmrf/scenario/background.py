"""Which recordings form the background  (owner: Member 4, Ahmad Milhem). Layer B6.

cfg.background_condition: "" = every recording in the catalog (as before), or one DroneDetect
subset: "clean", "blue" (Bluetooth), "wifi", "both". The real Wi-Fi / Bluetooth in those
recordings is the interference layer.

Validation: docs/validation/B6_interference.md (with Member 1's burst statistics: inside the
real-vs-real margin of held-out BLUE / WIFI recordings; CLEAN vs BLUE detected as different).
"""

CONDITIONS = ("", "clean", "blue", "wifi", "both")


def select_background(catalog, condition):
    """The catalog rows of one subset. condition "" returns the catalog unchanged."""
    if condition == "":
        return catalog
    if condition not in CONDITIONS:
        raise ValueError(f"Unsupported background condition: {condition!r}")
    if "condition" not in catalog.columns:
        raise ValueError("Catalog is missing the 'condition' column")
    selected = catalog.loc[catalog["condition"] == condition].copy()
    if selected.empty:
        raise ValueError(f"No recordings for background condition {condition!r}")
    return selected

"""Scenario presets  (owner: Member 3, Abdelhamid).

A scenario is a YAML file in configs/scenarios/ that sets Phase B layers inside their
validated ranges (e.g. countryside, city, far). It is merged over the base config.
"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SCENARIO_DIR = os.path.join(ROOT, "configs", "scenarios")


def load_scenario(name, folder=SCENARIO_DIR):
    """The settings of scenario `name` (configs/scenarios/<name>.yaml) as a dict."""
    path = os.path.join(folder, f"{name}.yaml")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"no scenario {name!r} in {folder}")
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    d["scenario"] = name
    return d


def apply_scenario(cfg, name, folder=SCENARIO_DIR):
    """A new Config: cfg with scenario `name` merged over it."""
    from ..config import Config
    return Config(**{**cfg.to_dict(), **load_scenario(name, folder)})

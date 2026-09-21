"""swarmrf — generate a labeled, simulated multi-drone RF dataset.

Pipeline stages (each is one module):
    conditioning  -> overlay -> synthesis -> assembly -> validation
"""
__version__ = "0.1.0"

from .config import Config

__all__ = ["Config"]

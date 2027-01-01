"""B8 range test (docs/validation/B8_loss.md): the distance at which the packet error rate reaches
1% and 50%, over the parameter ranges of the sources. Reported, no pass rule.

    python scripts/b8_range_test.py
"""
import itertools
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from swarmrf.config import Config  # noqa: E402
from swarmrf.protocol.messages import MsgType  # noqa: E402
from swarmrf.scenario import loss  # noqa: E402


def distance_at(per_target, cfg, mt):
    d = np.geomspace(10, 200_000, 4000)
    per = np.array([loss.packet_error_rate(loss.a2a_snr_db(x, cfg), mt) for x in d])
    i = np.argmax(per >= per_target)
    return float(d[i]) if per[i] >= per_target else None


def main():
    print("| P_tx (dBm) | NF (dB) | n | type | Es/N0 at 100 m (dB) | d at PER 1% (m) | d at PER 50% (m) |")
    print("|---|---|---|---|---|---|---|")
    for ptx, nf, n in itertools.product((10.0, 16.0, 20.0), (3.0, 8.0), (2.0, 2.27, 2.72)):
        cfg = Config(a2a_tx_power_dbm=ptx, a2a_noise_figure_db=nf, a2a_ple=n)
        for mt in (MsgType.BEACON, MsgType.TASK_ASSIGN):
            print(f"| {ptx:g} | {nf:g} | {n:g} | {mt.value} | {loss.a2a_snr_db(100, cfg):.1f} | "
                  f"{distance_at(0.01, cfg, mt):,.0f} | {distance_at(0.5, cfg, mt):,.0f} |")


if __name__ == "__main__":
    main()

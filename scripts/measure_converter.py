"""
measure_converter.py  (Member 2, step A6 12-bit rounding)

Makes one converter file per DroneDetect recording, read by realism.receiver.quantize:
  - the average and spread conditioning.normalize uses (over the whole recording), to go back to
    the receiver's 12-bit codes exactly;
  - the code table: the box width of every code, by the code density test on strong (burst)
    samples (0 = a code this receiver never produces);
  - the limits where the recording clips (only when it really clips), and the quiet noise's
    average and spread (for the fill-in).
Also writes converter_summary.md (one row per recording).

Run from the repo root, e.g.
    python scripts/measure_converter.py C:/data/FY/*/*.dat --out configs/realism/converter
    python scripts/measure_converter.py ... --stop-s 1.0 --out converter_first_second   (held-out checks)
"""
import argparse
import glob
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from swarmrf.io import read_iq_dat                                   # noqa: E402
from swarmrf.realism.converter import clean_windows_of, measure_converter, save_converter   # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Measure each recording's 12-bit converter.")
    ap.add_argument("files", nargs="+", help=".dat files (wildcards allowed)")
    ap.add_argument("--out", required=True, help="folder for <recording>.json")
    ap.add_argument("--fs", type=float, default=60e6)
    ap.add_argument("--start-s", type=float, default=0.0, help="code table etc. from this time on")
    ap.add_argument("--stop-s", type=float, default=None, help="... up to this time (default: end)")
    ap.add_argument("--quiet-windows", action="store_true",
                    help="old noise values (quietest windows, Sheppard's 1/12) instead of Member 1's "
                         "clean windows with the rounding taken out through the code boxes")
    a = ap.parse_args(argv)

    files = sorted({p for f in a.files for p in (glob.glob(f) or [f])})
    rows = []
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        raw = read_iq_dat(path)
        clean = None if a.quiet_windows else clean_windows_of(raw, a.fs)
        d = measure_converter(raw, name=name, source_file=path, fs=a.fs, start_s=a.start_s,
                              stop_s=a.stop_s, clean=clean)
        del raw
        save_converter(d, a.out)
        rows.append(d)
        print(f"  {name}: empty I codes {len(d['i']['empty_codes'])}, Q {len(d['q']['empty_codes'])}; "
              f"clipped {100 * (d['i']['clipped_share'] + d['q']['clipped_share']) / 2:.3f}%; "
              f"quiet noise sd {d['i']['noise_sd_codes']:.2f} / {d['q']['noise_sd_codes']:.2f} codes",
              flush=True)
    _summary(rows, os.path.join(a.out, "converter_summary.md"))


def _summary(rows, path):
    f = lambda v: f"{v:.2f}"
    L = ["# Converter files: summary", "",
         "Codes are the receiver's 12-bit numbers (value x 2048). Widths by the code density test on "
         "strong samples (1 = even box, 0 = never used). Limits are measured only when at least 100 "
         "samples sit on them (else the nominal -2048 / +2047).", "",
         "| recording | measured on (s) | table range I / Q | empty codes I / Q | first empty I codes | "
         "codes narrower than 0.6, I / Q | limits I | limits Q | clipped I / Q (%) | quiet noise mean I / Q | "
         "noise sd I / Q (codes) | noise sd before rounding I / Q (codes) | noise measured on |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for d in rows:
        rng = []
        narrow = []
        for c in ("i", "q"):
            w = np.array(d[c]["widths"])
            k0 = d[c]["kmin"]
            rng.append("-" if k0 is None else f"{k0}..{k0 + len(w) - 1}")
            narrow.append(int(np.sum((w > 0) & (w < 0.6))))
        lim = lambda c: (f"{d[c]['rails'][0]}{'' if d[c]['rails_measured'][0] else ' (nominal)'} / "
                         f"{d[c]['rails'][1]}{'' if d[c]['rails_measured'][1] else ' (nominal)'}")
        L.append(f"| {d['recording']} | {d['measured_on_s'][0]:.2f}-{d['measured_on_s'][1]:.2f} | "
                 f"{rng[0]} / {rng[1]} | {len(d['i']['empty_codes'])} / {len(d['q']['empty_codes'])} | "
                 f"{', '.join(str(k) for k in d['i']['empty_codes'][:8])} | {narrow[0]} / {narrow[1]} | "
                 f"{lim('i')} | {lim('q')} | {100 * d['i']['clipped_share']:.3f} / "
                 f"{100 * d['q']['clipped_share']:.3f} | {f(d['i']['noise_mean'])} / {f(d['q']['noise_mean'])} | "
                 f"{f(d['i']['noise_sd_codes'])} / {f(d['q']['noise_sd_codes'])} | "
                 f"{f(d['i']['noise_sd_analog'])} / {f(d['q']['noise_sd_analog'])} | "
                 f"{'clean windows (M1), through the boxes' if d.get('noise_method') == 'clean_windows_through_boxes' else 'quietest windows, 1/12'} |")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"\nDone. See {path}")


if __name__ == "__main__":
    main()

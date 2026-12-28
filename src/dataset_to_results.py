#!/usr/bin/env python3
"""
Rebuild results.csv from a finished dataset CSV (dataset_final.csv, dataset.csv or ALU_PPA_dataset_67k.csv).
Use it if you recovered the dataset CSV but not results.csv.

  python3 dataset_to_results.py PATH_TO_DATASET.csv            # writes results.csv
  python3 dataset_to_results.py PATH_TO_DATASET.csv other.csv

The dataset CSV holds design_id, W, abc and the four labels, which is all the later steps need.
The fixed values of the original runs are restored: ABC delay target 0, clock 10 ns, and
slack = clock - delay (that is how slack was computed, so it is exact).
"""
import csv, sys

src = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else "results.csv"
H = ["design_id", "W", "abc", "abc_D_ps", "clock_ns", "cells", "area_um2", "delay_ns", "slack_ns", "power_uW"]
n = 0
with open(src) as f, open(out, "w", newline="") as g:
    w = csv.writer(g, lineterminator="\n")
    w.writerow(H)
    for r in csv.DictReader(f):
        w.writerow([r["design_id"], r["W"], r["abc"], 0, 10.0, r["cells"], r["area_um2"], r["delay_ns"],
                    f"{10.0 - float(r['delay_ns']):.2f}", r["power_uW"]])
        n += 1
print(f"wrote {out}: {n} rows")

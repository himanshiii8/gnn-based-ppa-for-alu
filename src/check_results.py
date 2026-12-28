#!/usr/bin/env python3
"""
Check results.csv after the batch run (pure Python, no extra packages).

  python3 check_results.py
"""
import csv, collections, math, statistics, os

PATH = "results.csv"
EXPECT_DESIGNS, EXPECT_SCRIPTS = 8459, 8        # final dataset: 8,459 designs x 8 scripts
NUM = ["cells", "area_um2", "delay_ns", "slack_ns", "power_uW"]

rows, bad_cells = [], 0
with open(PATH) as f:
    for r in csv.DictReader(f):
        try:
            for k in NUM:
                r[k] = float(r[k])
            if not all(math.isfinite(r[k]) for k in NUM) or \
               r["delay_ns"] <= 0 or r["area_um2"] <= 0 or r["power_uW"] <= 0 or r["cells"] <= 0:
                bad_cells += 1          # nan / inf / zero / negative: do not use this row
                continue
        except (ValueError, TypeError):
            bad_cells += 1
            continue
        r["W"] = int(r["W"])
        rows.append(r)

print("== 1. Counts ==")
pairs = collections.Counter((r["design_id"], r["abc"]) for r in rows)
designs = {r["design_id"] for r in rows}
scripts = collections.Counter(r["abc"] for r in rows)
print(f"rows read                 : {len(rows)}")
print(f"distinct (design,script)  : {len(pairs)}   (expected {EXPECT_DESIGNS*EXPECT_SCRIPTS})")
print(f"repeated (design,script)  : {sum(1 for v in pairs.values() if v > 1)}")
print(f"distinct designs          : {len(designs)}   (expected {EXPECT_DESIGNS})")
print(f"rows per script           : {dict(scripts)}")
print(f"rows with bad/missing/<=0 : {bad_cells}")
if os.path.exists("failures.csv"):
    n = sum(1 for _ in open("failures.csv")) - 1
    print(f"failed runs in failures.csv: {n}")

print("\n== 2. Are the 8 scripts really different? (per design) ==")
by_design = collections.defaultdict(list)
for r in rows:
    by_design[r["design_id"]].append(
        (r["cells"], round(r["area_um2"], 2), r["delay_ns"], round(r["power_uW"], 1)))
dist = collections.Counter(len(set(v)) for v in by_design.values() if len(v) == EXPECT_SCRIPTS)
total = sum(dist.values())
print("distinct label sets among a design's 8 script rows:")
for k in sorted(dist):
    print(f"  {k} distinct: {dist[k]:6d} designs ({100*dist[k]/total:.1f}%)")
allrows = {(r["design_id"], r["cells"], round(r["area_um2"], 2), r["delay_ns"], round(r["power_uW"], 1)) for r in rows}
print(f"distinct (design, labels) rows: {len(allrows)} of {len(rows)}")

print("\n== 3. Do the numbers grow with width? (medians) ==")
byW = collections.defaultdict(list)
for r in rows:
    byW[r["W"]].append(r)
print(f"{'W':>3} {'rows':>7} {'cells':>7} {'area':>8} {'delay':>7} {'power':>7} {'slack<0':>8}")
for W in sorted(byW):
    g = byW[W]
    print(f"{W:>3} {len(g):>7} {statistics.median(x['cells'] for x in g):>7.0f} "
          f"{statistics.median(x['area_um2'] for x in g):>8.0f} "
          f"{statistics.median(x['delay_ns'] for x in g):>7.2f} "
          f"{statistics.median(x['power_uW'] for x in g):>7.1f} "
          f"{100*sum(1 for x in g if x['slack_ns'] < 0)/len(g):>7.1f}%")

print("\n== 4. Held-out width 32 ==")
h = byW.get(32, [])
print(f"rows at width 32: {len(h)}  (training rows: {len(rows)-len(h)})")

print("\n== 5. Ranges ==")
for k in ["cells", "area_um2", "delay_ns", "power_uW"]:
    v = [r[k] for r in rows]
    print(f"{k:9s} min {min(v):10.2f}  median {statistics.median(v):10.2f}  max {max(v):10.2f}")

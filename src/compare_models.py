#!/usr/bin/env python3
"""
Compare the GNN with the two baselines on the SAME test rows (numpy only).

  python3 compare_models.py

Reads baseline_results/test_predictions.csv and gnn_results/test_predictions.csv.
1. Test error of the three models, per label.
2. Is the GNN really better, or could it be luck? A bootstrap over operation-set groups
   (the same groups the split used) gives a 95% interval for (GNN error - baseline error).
   If the whole interval is below 0 the GNN is better; if it contains 0 the gap may be luck.
3. Where the errors are: by width and by ABC script.
4. The 10 designs the GNN gets most wrong for delay.
"""
import csv, collections, re
import numpy as np

LABELS = ["cells", "area_um2", "delay_ns", "power_uW"]
NBOOT = 5000


def main():
    base = {(r["design_id"], r["abc"]): r for r in csv.DictReader(open("baseline_results/test_predictions.csv"))}
    gnn = {(r["design_id"], r["abc"]): r for r in csv.DictReader(open("gnn_results/test_predictions.csv"))}
    keys = sorted(set(base) & set(gnn))
    if len(keys) != len(base) or len(keys) != len(gnn):
        print(f"warning: baseline has {len(base)} rows, GNN {len(gnn)}, shared {len(keys)}")
    n = len(keys)
    W = np.array([int(re.match(r"w(\d+)_", k[0]).group(1)) for k in keys])
    group = [re.match(r"w(\d+)_m([0-9a-f]{2})_", k[0]).groups() for k in keys]
    gid = {g: i for i, g in enumerate(sorted(set(group)))}
    G = np.array([gid[g] for g in group])
    script = np.array([k[1] for k in keys])
    design = np.array([k[0] for k in keys])
    true = {l: np.array([float(gnn[k][f"{l}_true"]) for k in keys]) for l in LABELS}
    tb = {l: np.array([float(base[k][f"{l}_true"]) for k in keys]) for l in LABELS}
    assert all(np.allclose(true[l], tb[l], rtol=1e-4) for l in LABELS), "the two files do not hold the same true values"
    pred = {"GNN": {l: np.array([float(gnn[k][f"{l}_pred"]) for k in keys]) for l in LABELS},
            "baseline A": {l: np.array([float(base[k][f"{l}_pred_A"]) for k in keys]) for l in LABELS},
            "baseline B": {l: np.array([float(base[k][f"{l}_pred_B"]) for k in keys]) for l in LABELS}}
    ape = {m: {l: np.abs(pred[m][l] - true[l]) / true[l] * 100 for l in LABELS} for m in pred}

    print(f"test rows: {n} | designs: {len(set(design))} | operation-set groups: {len(gid)}\n")
    print("=== 1. test error (MAPE %) ===")
    print(f"{'target':9s} {'GNN':>8s} {'baseline A':>11s} {'baseline B':>11s}")
    for l in LABELS:
        print(f"{l:9s} {ape['GNN'][l].mean():8.2f} {ape['baseline A'][l].mean():11.2f} {ape['baseline B'][l].mean():11.2f}")

    print(f"\n=== 2. is the gap real? ({NBOOT} bootstrap resamples over operation-set groups) ===")
    rng = np.random.RandomState(0)
    ng = len(gid)
    cnt = np.bincount(G, minlength=ng).astype(float)
    pick = rng.randint(0, ng, size=(NBOOT, ng))
    print("difference = GNN error minus baseline error, in percentage points (negative = GNN better)")
    print(f"{'target':9s} {'vs':>11s} {'difference':>11s} {'95% interval':>20s} {'GNN better in':>14s}")
    for l in LABELS:
        for other in ("baseline A", "baseline B"):
            d = ape["GNN"][l] - ape[other][l]
            s = np.bincount(G, weights=d, minlength=ng)
            boot = s[pick].sum(1) / cnt[pick].sum(1)
            lo, hi = np.percentile(boot, [2.5, 97.5])
            verdict = "better" if hi < 0 else "worse" if lo > 0 else "unclear"
            print(f"{l:9s} {other:>11s} {d.mean():+11.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100*(boot<0).mean():12.0f}%  {verdict}")

    print("\n=== 3. where are the errors? (MAPE %, mean of the 4 labels | delay only) ===")
    print(f"{'':12s} {'GNN':>7s} {'A':>7s} {'B':>7s}  |  {'GNN':>7s} {'A':>7s} {'B':>7s}   rows")
    for name, sel in [(f"width {w}", W == w) for w in sorted(set(W))] + [(f"{s}", script == s) for s in sorted(set(script))]:
        m = [np.mean([ape[k][l][sel].mean() for l in LABELS]) for k in ("GNN", "baseline A", "baseline B")]
        d = [ape[k]["delay_ns"][sel].mean() for k in ("GNN", "baseline A", "baseline B")]
        print(f"{name:12s} {m[0]:7.2f} {m[1]:7.2f} {m[2]:7.2f}  |  {d[0]:7.2f} {d[1]:7.2f} {d[2]:7.2f}   {int(sel.sum())}")

    print("\n=== 4. the 10 designs with the largest GNN delay error (averaged over the 8 scripts) ===")
    per = collections.defaultdict(list)
    for i in range(n):
        per[design[i]].append(ape["GNN"]["delay_ns"][i])
    worst = sorted(per.items(), key=lambda x: -np.mean(x[1]))[:10]
    for d, v in worst:
        print(f"  {d:28s} {np.mean(v):6.1f}%")
    q = np.percentile(ape["GNN"]["delay_ns"], [50, 90, 99])
    print(f"\nGNN delay error over all rows: median {q[0]:.1f}%, 90th percentile {q[1]:.1f}%, 99th percentile {q[2]:.1f}%")


if __name__ == "__main__":
    main()

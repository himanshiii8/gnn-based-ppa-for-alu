#!/usr/bin/env python3
"""
Baseline model: gradient boosting on SUMMARY numbers (no graph structure).
This is the score the GNN has to beat.

  python3 train_baseline.py
  python3 train_baseline.py --data csv_dataset/dataset_final.csv --out baseline_results

Two feature sets (both include the ABC script):
  A "graph summary"       : node/edge counts, depth, count of each gate type.
                            This is what you can read off the graph without its wiring.
  B "summary + settings"  : A plus the design settings (width, operations, adder, shifter).
                            An upper reference: it is given the settings directly.
Targets are trained in log scale (they span about 3 orders of magnitude).
Rows are split by the 'split' column (train / val / test). Test is looked at once, at the end.
"""
import argparse, csv, os, sys, time
import numpy as np

try:
    from sklearn.ensemble import HistGradientBoostingRegressor
except ImportError:
    sys.exit("scikit-learn is missing. Run:  pip install scikit-learn   (inside your gnn_env)")

LABELS = ["cells", "area_um2", "delay_ns", "power_uW"]
SUMMARY = ["n_nodes", "n_edges", "n_cells", "n_inputs", "n_outputs", "depth"]
OPS = ["ADD", "SUB", "AND", "OR", "XOR", "NOT", "SHL", "SHR"]
CONFIGS = [dict(learning_rate=0.1, max_iter=200, max_leaf_nodes=31),
           dict(learning_rate=0.05, max_iter=500, max_leaf_nodes=31),
           dict(learning_rate=0.05, max_iter=500, max_leaf_nodes=63)]


def load(path):
    with open(path) as f:
        rd = csv.DictReader(f)
        cols = rd.fieldnames
        rows = list(rd)
    gate_cols = [c for c in cols if c.startswith("n$")]
    return rows, SUMMARY + gate_cols


def one_hot(rows, key, cats):
    return np.array([[1.0 if r[key] == c else 0.0 for c in cats] for r in rows])


def features(rows, graph_cols, scripts, adders, shifters, settings):
    X = np.array([[float(r[c]) for c in graph_cols] for r in rows])
    parts = [X, one_hot(rows, "abc", scripts)]
    names = list(graph_cols) + [f"abc={s}" for s in scripts]
    if settings:
        mask = np.array([[(int(r["op_mask"], 16) >> i) & 1 for i in range(8)] for r in rows], dtype=float)
        parts += [np.array([[float(r["W"])] for r in rows]), mask,
                  one_hot(rows, "adder", adders), one_hot(rows, "shifter", shifters)]
        names += ["W"] + [f"op={o}" for o in OPS] + [f"adder={a}" for a in adders] + [f"shifter={s}" for s in shifters]
    return np.hstack(parts), names


def metrics(y_true, y_pred):
    ape = np.abs(y_pred - y_true) / y_true * 100
    ss_res, ss_tot = np.sum((y_true - y_pred) ** 2), np.sum((y_true - y_true.mean()) ** 2)
    return dict(MAPE=ape.mean(), medAPE=np.median(ape), MAE=np.abs(y_pred - y_true).mean(),
                R2=1 - ss_res / ss_tot)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="csv_dataset/dataset_final.csv")
    ap.add_argument("--out", default="baseline_results")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rows, graph_cols = load(a.data)
    split = {s: [r for r in rows if r["split"] == s] for s in ("train", "val", "test")}
    print(f"rows: train {len(split['train'])}, val {len(split['val'])}, test {len(split['test'])} "
          f"| graph-summary features: {len(graph_cols)}")
    scripts = sorted({r["abc"] for r in rows})
    adders = sorted({r["adder"] for r in rows})
    shifters = sorted({r["shifter"] for r in rows})

    results, preds = [], {}
    t0 = time.time()
    for fs_name, settings in (("A graph summary", False), ("B summary + settings", True)):
        Xs = {s: features(split[s], graph_cols, scripts, adders, shifters, settings)[0] for s in split}
        for lab in LABELS:
            ys = {s: np.array([float(r[lab]) for r in split[s]]) for s in split}
            best = None
            for cfg in CONFIGS:                                   # choose settings on VAL only
                m = HistGradientBoostingRegressor(random_state=0, **cfg).fit(Xs["train"], np.log(ys["train"]))
                v = metrics(ys["val"], np.exp(m.predict(Xs["val"])))["MAPE"]
                if best is None or v < best[0]:
                    best = (v, cfg, m)
            _, cfg, m = best
            pr = {s: np.exp(m.predict(Xs[s])) for s in ("val", "test")}
            dummy = np.exp(np.log(ys["train"]).mean())
            for s in ("val", "test"):
                results.append(dict(features=fs_name, target=lab, split=s, **metrics(ys[s], pr[s])))
            results.append(dict(features="dummy (train mean)", target=lab, split="test",
                                **metrics(ys["test"], np.full(len(ys["test"]), dummy))))
            preds[(fs_name, lab)] = pr["test"]
            print(f"  {fs_name:22s} {lab:9s} val MAPE {best[0]:6.2f}%  (config {cfg['learning_rate']}, "
                  f"{cfg['max_iter']} iters, {cfg['max_leaf_nodes']} leaves)  [{time.time()-t0:.0f}s]", flush=True)

    with open(f"{a.out}/metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["features", "target", "split", "MAPE", "medAPE", "MAE", "R2"], lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    with open(f"{a.out}/test_predictions.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["design_id", "W", "abc"] + [f"{l}_true" for l in LABELS] +
                   [f"{l}_pred_{k[0]}" for k in ("A", "B") for l in LABELS])
        for i, r in enumerate(split["test"]):
            w.writerow([r["design_id"], r["W"], r["abc"]] + [r[l] for l in LABELS] +
                       [f"{preds[(fs, l)][i]:.4f}" for fs in ("A graph summary", "B summary + settings") for l in LABELS])

    print("\n=== TEST set (rows the model never saw; operation sets it never trained on) ===")
    print(f"{'features':22s} {'target':9s} {'MAPE %':>8s} {'median %':>9s} {'R2':>7s}")
    for fs in ("dummy (train mean)", "A graph summary", "B summary + settings"):
        for lab in LABELS:
            r = next(x for x in results if x["features"] == fs and x["target"] == lab and x["split"] == "test")
            print(f"{fs:22s} {lab:9s} {r['MAPE']:8.2f} {r['medAPE']:9.2f} {r['R2']:7.3f}")
    print(f"\nwritten: {a.out}/metrics.csv, {a.out}/test_predictions.csv   ({(time.time()-t0)/60:.1f} min)")


if __name__ == "__main__":
    main()

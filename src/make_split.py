#!/usr/bin/env python3
"""
Assign train / val / test to every row of the dataset (pure Python).
All widths, including 32, appear in training.

  python3 make_split.py                       # split by operation set (recommended)
  python3 make_split.py --by design           # split by design (easier test)

A split is made per width, so every width has train, val and test rows.
The 8 ABC-script rows of a design always stay together.

--by ops    : all designs that share the same width AND the same set of operations
              go to the same split (adder/shifter variants of one circuit stay together).
              The test then holds operation sets the model never trained on.
--by design : designs are split at random. Adder/shifter variants of one circuit can
              land on both sides, so the test is easier.
"""
import argparse, csv, collections, random


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default="csv_dataset/dataset_pow2.csv")
    ap.add_argument("--out", default="csv_dataset/dataset_final.csv")
    ap.add_argument("--by", choices=["ops", "design"], default="ops")
    ap.add_argument("--val", type=float, default=0.1)
    ap.add_argument("--test", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    with open(a.inp) as f:
        rd = csv.DictReader(f)
        cols = rd.fieldnames
        rows = list(rd)

    key = (lambda r: (r["W"], r["op_mask"])) if a.by == "ops" else (lambda r: (r["W"], r["design_id"]))
    groups = collections.defaultdict(set)              # width -> set of group keys
    for r in rows:
        groups[r["W"]].add(key(r))

    assign = {}
    for W in sorted(groups, key=int):
        g = sorted(groups[W])
        random.Random(f"{a.seed}-{W}").shuffle(g)
        n_test, n_val = round(len(g) * a.test), round(len(g) * a.val)
        for i, k in enumerate(g):
            assign[k] = "test" if i < n_test else "val" if i < n_test + n_val else "train"

    for r in rows:
        r["split"] = assign[key(r)]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"split by {a.by}; wrote {a.out} ({len(rows)} rows)\n")
    cnt = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        cnt[int(r["W"])][r["split"]] += 1
    print(f"{'width':>5} {'train':>7} {'val':>6} {'test':>6}   (rows)")
    tot = collections.Counter()
    for W in sorted(cnt):
        c = cnt[W]
        tot.update(c)
        print(f"{W:>5} {c['train']:>7} {c['val']:>6} {c['test']:>6}")
    print(f"{'all':>5} {tot['train']:>7} {tot['val']:>6} {tot['test']:>6}")


if __name__ == "__main__":
    main()

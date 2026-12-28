#!/usr/bin/env python3
"""
Pack the graphs and labels into one array file for the GNN (numpy only, no torch needed).

  python3 build_graph_data.py
  python3 build_graph_data.py --data csv_dataset/dataset_final.csv --out gnn_data.npz

One training example = ONE DESIGN:
  input  : its gate-level graph (nodes have a gate type, edges are wires)
  target : 8 ABC scripts x 4 labels = 32 numbers (cells, area, delay, power for each script)
Because every design has all 8 scripts, the graph is processed once, not eight times.
The split (train/val/test) is taken from the 'split' column of dataset_final.csv.
"""
import argparse, csv, os, sys, time
import numpy as np

LABELS = ["cells", "area_um2", "delay_ns", "power_uW"]
SPLITS = {"train": 0, "val": 1, "test": 2}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="csv_dataset/dataset_final.csv")
    ap.add_argument("--dir", default="csv_dataset")
    ap.add_argument("--out", default="gnn_data.npz")
    a = ap.parse_args()
    t0 = time.time()

    # ---- labels and split, per design
    tgt, split = {}, {}
    scripts = set()
    with open(a.data) as f:
        for r in csv.DictReader(f):
            scripts.add(r["abc"])
            tgt.setdefault(r["design_id"], {})[r["abc"]] = [float(r[l]) for l in LABELS]
            sp = split.setdefault(r["design_id"], r["split"])
            if sp != r["split"]:
                sys.exit(f"design {r['design_id']} appears in two splits")
    scripts = sorted(scripts)
    designs = sorted(tgt)
    didx = {d: i for i, d in enumerate(designs)}
    n = len(designs)
    print(f"designs: {n} | scripts: {len(scripts)} | labels: {len(LABELS)}")

    Y = np.zeros((n, len(scripts), len(LABELS)), dtype=np.float32)
    mask = np.zeros((n, len(scripts)), dtype=bool)
    for d, per in tgt.items():
        for k, s in enumerate(scripts):
            if s in per:
                Y[didx[d], k] = per[s]
                mask[didx[d], k] = True
    print(f"design/script pairs with labels: {int(mask.sum())} of {n * len(scripts)}")

    legend = {int(r["type_id"]): r["type"] for r in csv.DictReader(open(f"{a.dir}/node_type_legend.csv"))}
    n_types = max(legend) + 1

    # ---- nodes: design_id,node_id,type_id  (rows of one design are together, node ids ascending)
    node_lists = [None] * n
    cur, buf = None, []
    with open(f"{a.dir}/graph_nodes.csv") as f:
        rd = csv.reader(f)
        next(rd)
        for did, nid, tid in rd:
            if did != cur:
                if cur is not None and cur in didx:
                    node_lists[didx[cur]] = np.array(buf, dtype=np.int16)
                cur, buf = did, []
            buf.append(int(tid))
        if cur in didx:
            node_lists[didx[cur]] = np.array(buf, dtype=np.int16)
    miss = [designs[i] for i, x in enumerate(node_lists) if x is None]
    if miss:
        sys.exit(f"{len(miss)} designs have no nodes in graph_nodes.csv, e.g. {miss[:3]}")
    print(f"nodes read ({(time.time()-t0):.0f}s)")

    # ---- edges: design_id,src,dst,port
    ports = {}
    edge_lists = [None] * n
    cur, s_, d_, p_ = None, [], [], []

    def flush(name):
        if name in didx:
            edge_lists[didx[name]] = (np.array(s_, dtype=np.int32), np.array(d_, dtype=np.int32), np.array(p_, dtype=np.int8))

    with open(f"{a.dir}/graph_edges.csv") as f:
        rd = csv.reader(f)
        next(rd)
        for did, src, dst, port in rd:
            if did != cur:
                if cur is not None:
                    flush(cur)
                cur, s_, d_, p_ = did, [], [], []
            s_.append(int(src)); d_.append(int(dst))
            p_.append(ports.setdefault(port, len(ports)))
        if cur is not None:
            flush(cur)
    miss = [designs[i] for i, x in enumerate(edge_lists) if x is None]
    if miss:
        sys.exit(f"{len(miss)} designs have no edges in graph_edges.csv, e.g. {miss[:3]}")
    print(f"edges read ({(time.time()-t0):.0f}s)")

    # ---- checks against graph_summary.csv and basic sanity
    bad = 0
    summ = f"{a.dir}/graph_summary.csv"
    if os.path.exists(summ):
        for r in csv.DictReader(open(summ)):
            i = didx.get(r["design_id"])
            if i is not None and (len(node_lists[i]) != int(r["n_nodes"]) or len(edge_lists[i][0]) != int(r["n_edges"])):
                bad += 1
    for i in range(n):
        nn = len(node_lists[i])
        s, d, _ = edge_lists[i]
        if len(s) and (s.min() < 0 or d.min() < 0 or s.max() >= nn or d.max() >= nn):
            bad += 1
    print(f"designs failing the node/edge count or index checks: {bad}")
    if bad:
        sys.exit("graph data is inconsistent, not saving")

    node_ptr = np.concatenate([[0], np.cumsum([len(x) for x in node_lists])]).astype(np.int64)
    edge_ptr = np.concatenate([[0], np.cumsum([len(x[0]) for x in edge_lists])]).astype(np.int64)
    np.savez_compressed(
        a.out,
        designs=np.array(designs), split=np.array([SPLITS[split[d]] for d in designs], dtype=np.int8),
        node_type=np.concatenate(node_lists), node_ptr=node_ptr,
        edge_src=np.concatenate([x[0] for x in edge_lists]), edge_dst=np.concatenate([x[1] for x in edge_lists]),
        edge_port=np.concatenate([x[2] for x in edge_lists]), edge_ptr=edge_ptr,
        Y=Y, mask=mask, scripts=np.array(scripts), labels=np.array(LABELS),
        type_names=np.array([legend[i] for i in range(n_types)]),
        port_names=np.array([p for p, _ in sorted(ports.items(), key=lambda x: x[1])]))

    sizes = np.diff(node_ptr)
    sp = np.array([SPLITS[split[d]] for d in designs])
    print(f"\nsaved {a.out}  ({os.path.getsize(a.out)/1e6:.0f} MB, {(time.time()-t0)/60:.1f} min)")
    print(f"node types: {n_types} | edge port types: {len(ports)} {sorted(ports, key=ports.get)}")
    print(f"nodes per graph: min {sizes.min()}, median {int(np.median(sizes))}, mean {sizes.mean():.0f}, max {sizes.max()}")
    print(f"total nodes {int(sizes.sum()):,} | total edges {int(edge_ptr[-1]):,}")
    for name, k in SPLITS.items():
        print(f"  {name:5s}: {int((sp == k).sum()):5d} designs, {int(sizes[sp == k].sum()):>9,} nodes")


if __name__ == "__main__":
    main()

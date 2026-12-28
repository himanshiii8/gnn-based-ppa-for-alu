#!/usr/bin/env python3
"""
Build the CSV form of the dataset (labels + graphs), pure Python.

Reads : results.csv, designs/manifest.csv, graphs/<design_id>.json
Writes (folder csv_dataset/):
  dataset.csv          one row per run: knobs, ABC script, labels, split, graph summary,
                       graph_file (gate-level graph) and diagram_file (block diagram)
  graph_nodes.csv      design_id,node_id,type_id          (one row per node)
  graph_edges.csv      design_id,src,dst,port             (one row per wire, src -> dst)
  node_type_legend.csv type_id,type
  graph_summary.csv    one row per design (counts, depth)

  python3 build_csv_dataset.py
  python3 build_csv_dataset.py --limit 200      # quick test on 200 designs
"""
import argparse, csv, glob, json, os, sys, time, collections

LABELS = ["cells", "area_um2", "delay_ns", "power_uW"]


def graph_from_json(js):
    """Yosys pre-mapping netlist -> (node type names, edges [(src,dst,port)])."""
    mod = next(iter(js["modules"].values()))
    types = []

    def new(t):
        types.append(t)
        return len(types) - 1

    driver, consts, cell_id = {}, {}, {}
    for pname, p in mod["ports"].items():
        if p["direction"] == "input":
            for b in p["bits"]:
                if isinstance(b, int) and b not in driver:
                    driver[b] = new("PI_" + pname)
    for cname, c in mod["cells"].items():
        cell_id[cname] = new(c["type"])
        for port, bits in c["connections"].items():
            if c["port_directions"][port] == "output":
                for b in bits:
                    if isinstance(b, int):
                        driver[b] = cell_id[cname]

    def src_of(b):
        if b in driver:
            return driver[b]
        key = ("CONST_" + b) if isinstance(b, str) else "UNDRIVEN"
        if key not in consts:
            consts[key] = new(key)
        return consts[key]

    edges = []
    for cname, c in mod["cells"].items():
        dst = cell_id[cname]
        for port, bits in c["connections"].items():
            if c["port_directions"][port] == "input":
                for b in bits:
                    edges.append((src_of(b), dst, port))
    for pname, p in mod["ports"].items():
        if p["direction"] == "output":
            for b in p["bits"]:
                dst = new("PO_" + pname)
                edges.append((src_of(b), dst, "D"))
    return types, edges


def depth_of(n, edges):
    """Longest path (in wires) from any source to any node. -1 if a loop is found."""
    out = [[] for _ in range(n)]
    indeg = [0] * n
    for s, d, _ in edges:
        out[s].append(d)
        indeg[d] += 1
    dist = [0] * n
    stack = [i for i in range(n) if indeg[i] == 0]
    seen = 0
    while stack:
        u = stack.pop()
        seen += 1
        for v in out[u]:
            if dist[u] + 1 > dist[v]:
                dist[v] = dist[u] + 1
            indeg[v] -= 1
            if indeg[v] == 0:
                stack.append(v)
    return max(dist) if seen == n else -1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results.csv")
    ap.add_argument("--manifest", default="designs/manifest.csv")
    ap.add_argument("--graphs", default="graphs")
    ap.add_argument("--out", default="csv_dataset")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    manifest = {r["design_id"]: r for r in csv.DictReader(open(a.manifest))}
    results = list(csv.DictReader(open(a.results)))
    design_ids = sorted({r["design_id"] for r in results if r["design_id"] in manifest})
    n_skip = len({r["design_id"] for r in results}) - len(design_ids)
    if n_skip:
        print(f"note: {n_skip} designs in results.csv are not in the manifest (other widths) and are left out")
    results = [r for r in results if r["design_id"] in manifest]
    if a.limit:
        design_ids = design_ids[:a.limit]
    keep = set(design_ids)
    print(f"designs to convert: {len(design_ids)} | result rows: {sum(r['design_id'] in keep for r in results)}")

    # find each design's graph file. Early test runs saved it as <design>__<script>_D0.json
    graph_path, missing = {}, []
    for did in design_ids:
        p = f"{a.graphs}/{did}.json"
        if not os.path.exists(p):
            old = sorted(glob.glob(f"{a.graphs}/{did}__*.json"))
            p = old[0] if old else None
        if p:
            graph_path[did] = p
        else:
            missing.append(did)
    if missing:
        print(f"\nSTOPPED: {len(missing)} designs have no graph file in {a.graphs}/ :")
        for did in missing[:20]:
            print("  ", did)
        print("Run: python3 run_one.py <design_id> default 0 10   for each, then rerun this script.")
        sys.exit(1)
    n_old = sum(1 for d, p in graph_path.items() if not p.endswith(f"/{d}.json"))
    if n_old:
        print(f"note: {n_old} designs use an old-style graph file name (same content, used as is)")

    type_id, summary = {}, {}
    t0 = time.time()
    with open(f"{a.out}/graph_nodes.csv", "w", newline="") as fn, \
         open(f"{a.out}/graph_edges.csv", "w", newline="") as fe:
        wn = csv.writer(fn, lineterminator="\n")
        we = csv.writer(fe, lineterminator="\n")
        wn.writerow(["design_id", "node_id", "type_id"])
        we.writerow(["design_id", "src", "dst", "port"])
        for i, did in enumerate(design_ids, 1):
            js = json.load(open(graph_path[did]))
            types, edges = graph_from_json(js)
            ids = [type_id.setdefault(t, len(type_id)) for t in types]
            wn.writerows([did, k, t] for k, t in enumerate(ids))
            we.writerows([did, s, d, p] for s, d, p in edges)
            counts = collections.Counter(types)
            summary[did] = {
                "n_nodes": len(types), "n_edges": len(edges),
                "n_cells": sum(v for k, v in counts.items() if k.startswith("$")),
                "n_inputs": sum(v for k, v in counts.items() if k.startswith("PI_")),
                "n_outputs": sum(v for k, v in counts.items() if k.startswith("PO_")),
                "depth": depth_of(len(types), edges), "counts": counts}
            if i % 2000 == 0:
                print(f"  {i}/{len(design_ids)} graphs  ({(time.time()-t0)/60:.1f} min)", flush=True)

    with open(f"{a.out}/node_type_legend.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["type_id", "type"])
        for t, k in sorted(type_id.items(), key=lambda x: x[1]):
            w.writerow([k, t])

    cell_types = sorted(t for t in type_id if t.startswith("$"))
    sum_cols = ["n_nodes", "n_edges", "n_cells", "n_inputs", "n_outputs", "depth"]
    with open(f"{a.out}/graph_summary.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["design_id"] + sum_cols + ["n" + t for t in cell_types])
        for did in design_ids:
            s = summary[did]
            w.writerow([did] + [s[c] for c in sum_cols] + [s["counts"].get(t, 0) for t in cell_types])

    # dataset.csv : one row per run
    head = (["design_id", "W", "op_mask", "ops", "adder", "shifter", "split", "abc"] + LABELS +
            ["repeat_labels"] + sum_cols + ["n" + t for t in cell_types] + ["graph_file", "diagram_file"])
    seen = {}
    n_rows = n_rep = 0
    with open(f"{a.out}/dataset.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        for r in results:
            did = r["design_id"]
            if did not in keep:
                continue
            m, s = manifest[did], summary[did]
            lab = tuple(r[k] for k in LABELS)
            rep = 1 if lab in seen.setdefault(did, set()) else 0
            seen[did].add(lab)
            n_rep += rep
            n_rows += 1
            w.writerow([did, m["W"], m["op_mask"], m["ops"], m["adder"], m["shifter"],
                        "test" if m["held_out"] == "1" else "train", r["abc"]] + [r[k] for k in LABELS] +
                       [rep] + [s[c] for c in sum_cols] + [s["counts"].get(t, 0) for t in cell_types] +
                       [f"graphs/{did}.json", f"diagrams/{did}.svg"])
    print(f"\nwrote {a.out}/: dataset.csv ({n_rows} rows, {n_rep} with repeated labels), "
          f"graph_nodes.csv, graph_edges.csv, graph_summary.csv, node_type_legend.csv")
    print(f"node types found: {len(type_id)}   total time {(time.time()-t0)/60:.1f} min")
    for fn in ["dataset.csv", "graph_nodes.csv", "graph_edges.csv"]:
        print(f"  {fn:18s} {os.path.getsize(os.path.join(a.out, fn))/1e6:8.1f} MB")


if __name__ == "__main__":
    main()

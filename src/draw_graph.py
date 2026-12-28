#!/usr/bin/env python3
"""
Draw one design's graph from the CSV dataset as an SVG picture (pure Python).

  python3 draw_graph.py w4_m03_ripple_na
  python3 draw_graph.py w4_m03_ripple_na --out my_graph.svg

Reads csv_dataset/graph_nodes.csv, graph_edges.csv, node_type_legend.csv, dataset.csv.
Open the .svg by double-clicking it (it opens in your browser).
Small designs (under about 150 nodes) give a readable picture.
"""
import argparse, csv, sys
from xml.sax.saxutils import escape

SHORT = {"$_AND_": "AND", "$_OR_": "OR", "$_XOR_": "XOR", "$_XNOR_": "XNOR", "$_NOT_": "NOT",
         "$_NAND_": "NAND", "$_NOR_": "NOR", "$_MUX_": "MUX", "$_ANDNOT_": "ANDN", "$_ORNOT_": "ORN"}
COLOR = {"AND": "#cfe3ff", "NAND": "#a9c9f5", "ANDN": "#bcd6fb", "OR": "#ffe0b8", "NOR": "#f7c98f",
         "ORN": "#fbd5a3", "XOR": "#e3d0ff", "XNOR": "#d2b8f7", "NOT": "#e2e2e2", "MUX": "#bff0e4"}


def load(did, d):
    types = {r["type_id"]: r["type"] for r in csv.DictReader(open(f"{d}/node_type_legend.csv"))}
    nodes, edges = {}, []
    key = did + ","
    with open(f"{d}/graph_nodes.csv") as f:
        for line in f:
            if line.startswith(key):
                _, n, t = line.strip().split(",")
                nodes[int(n)] = types[t]
    with open(f"{d}/graph_edges.csv") as f:
        for line in f:
            if line.startswith(key):
                _, s, t, p = line.strip().split(",")
                edges.append((int(s), int(t), p))
    rows = [r for r in csv.DictReader(open(f"{d}/dataset.csv")) if r["design_id"] == did]
    return nodes, edges, rows


def layout(nodes, edges):
    preds = {i: [] for i in nodes}
    outs = {i: [] for i in nodes}
    indeg = {i: 0 for i in nodes}
    for s, t, _ in edges:
        preds[t].append(s)
        outs[s].append(t)
        indeg[t] += 1
    level = {i: 0 for i in nodes}
    stack = [i for i in nodes if indeg[i] == 0]
    while stack:
        u = stack.pop()
        for v in outs[u]:
            level[v] = max(level[v], level[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                stack.append(v)
    top = max(level.values())
    for i in nodes:                      # outputs go in the last column
        if nodes[i].startswith("PO_"):
            level[i] = top
    cols = {}
    for i in sorted(nodes):
        cols.setdefault(level[i], []).append(i)
    ypos = {}
    for lv in sorted(cols):
        for k, i in enumerate(cols[lv]):
            ypos[i] = k
    for _ in range(4):                   # reduce crossings: order by average neighbour position
        for lv in sorted(cols):
            if lv == 0:
                continue
            cols[lv].sort(key=lambda i: (sum(ypos[p] for p in preds[i]) / len(preds[i])) if preds[i] else ypos[i])
            for k, i in enumerate(cols[lv]):
                ypos[i] = k
    return level, cols, ypos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design_id")
    ap.add_argument("--csv", default="csv_dataset")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    nodes, edges, rows = load(a.design_id, a.csv)
    if not nodes:
        sys.exit(f"design {a.design_id} not found in {a.csv}/graph_nodes.csv")
    if len(nodes) > 400:
        print(f"warning: {len(nodes)} nodes, the picture will be crowded. Try a smaller design.")
    level, cols, ypos = layout(nodes, edges)
    DX, DY, R, M = 95, 34, 13, 40
    maxrows = max(len(v) for v in cols.values())
    W = (max(cols) + 1) * DX + 2 * M
    H = maxrows * DY + 2 * M + 60 + 22 * len(rows)
    X = lambda i: M + level[i] * DX
    Y = lambda i: M + 40 + (ypos[i] + (maxrows - len(cols[level[i]])) / 2) * DY
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Arial" font-size="10">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" '
           'orient="auto"><path d="M0 1L9 5L0 9z" fill="#666"/></marker></defs>']
    out.append(f'<text x="{M}" y="22" font-size="15" font-weight="bold">{escape(a.design_id)}</text>')
    out.append(f'<text x="{M}" y="38" fill="#555">{len(nodes)} nodes, {len(edges)} wires. Gates are circles, '
               f'inputs are green squares, outputs are red squares. Arrows go from driver to user.</text>')
    for s_, t_, p in edges:
        x1, y1, x2, y2 = X(s_), Y(s_), X(t_), Y(t_)
        out.append(f'<line x1="{x1+R}" y1="{y1}" x2="{x2-R}" y2="{y2}" stroke="#888" stroke-width="0.8" '
                   f'opacity="0.55" marker-end="url(#a)"/>')
    for i, t in nodes.items():
        x, y = X(i), Y(i)
        if t.startswith("PI_"):
            out.append(f'<rect x="{x-R}" y="{y-9}" width="{2*R}" height="18" fill="#c9efc9" stroke="#2a8a2a"/>')
            lab = t[3:]
        elif t.startswith("PO_"):
            out.append(f'<rect x="{x-R}" y="{y-9}" width="{2*R}" height="18" fill="#f9c9c9" stroke="#b03030"/>')
            lab = t[3:]
        elif t.startswith("CONST") or t == "UNDRIVEN":
            out.append(f'<rect x="{x-R}" y="{y-9}" width="{2*R}" height="18" fill="#eee" stroke="#999"/>')
            lab = t[6:] if t.startswith("CONST") else "?"
        else:
            lab = SHORT.get(t, t)
            out.append(f'<circle cx="{x}" cy="{y}" r="{R}" fill="{COLOR.get(lab, "#ddd")}" stroke="#555"/>')
        out.append(f'<text x="{x}" y="{y+3}" text-anchor="middle" font-size="8">{escape(lab)}</text>')
    y0 = H - 22 * len(rows) - 10
    if rows:
        out.append(f'<text x="{M}" y="{y0-8}" font-weight="bold">Measured results for this circuit, '
                   f'one line per ABC script (cells, area, delay, power):</text>')
        for k, r in enumerate(rows):
            out.append(f'<text x="{M}" y="{y0+14+22*k}">{escape(r["abc"]):14s} cells={r["cells"]}  '
                       f'area={float(r["area_um2"]):.0f}  delay={r["delay_ns"]} ns  power={r["power_uW"]} uW</text>')
    out.append("</svg>")
    path = a.out or f"{a.design_id}.svg"
    open(path, "w").write("\n".join(out))
    print(f"wrote {path}  ({len(nodes)} nodes, {len(edges)} edges, {max(cols)+1} columns)")


if __name__ == "__main__":
    main()

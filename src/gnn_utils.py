"""
Graph utilities for the GNN (numpy only, so they can be tested without torch).

  load_data(path)     -> object with all arrays from gnn_data.npz plus gate-depth features
  make_batch(D, idx)  -> numpy arrays for a list of design indices (graphs stacked, node numbers shifted)
  levels(n, src, dst) -> longest path from any source, for every node (Kahn's algorithm)
"""
import os
import numpy as np


def levels(n, src, dst):
    """Longest path (number of wires) from any node with no incoming wire to each node."""
    lvl = np.zeros(n, dtype=np.int32)
    if len(src) == 0:
        return lvl
    order = np.argsort(src, kind="stable")
    s_sorted, d_sorted = src[order], dst[order]
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(s_sorted, minlength=n), out=indptr[1:])
    indeg = np.bincount(dst, minlength=n).tolist()
    ds = d_sorted.tolist()
    ip = indptr.tolist()
    lv = [0] * n
    stack = [i for i in range(n) if indeg[i] == 0]
    seen = 0
    while stack:
        u = stack.pop()
        seen += 1
        lu = lv[u] + 1
        for k in range(ip[u], ip[u + 1]):
            v = ds[k]
            if lv[v] < lu:
                lv[v] = lu
            indeg[v] -= 1
            if indeg[v] == 0:
                stack.append(v)
    if seen != n:
        raise ValueError("graph has a loop")
    return np.array(lv, dtype=np.int32)


class Data:
    pass


def load_data(path, cache=None):
    z = np.load(path, allow_pickle=False)
    D = Data()
    for k in ("designs", "split", "node_ptr", "edge_src", "edge_dst", "edge_port", "edge_ptr", "Y", "mask"):
        setattr(D, k, z[k])
    D.node_type = z["node_type"]
    D.scripts = [str(s) for s in z["scripts"]]
    D.labels = [str(s) for s in z["labels"]]
    D.n_types = len(z["type_names"])
    D.n_ports = len(z["port_names"])
    D.n = len(D.designs)
    cache = cache or (os.path.splitext(path)[0] + "_levels.npz")
    if os.path.exists(cache):
        c = np.load(cache)
        D.lvl_f, D.lvl_b = c["lvl_f"], c["lvl_b"]
        if len(D.lvl_f) == len(D.node_type):
            return D
    lf, lb = [], []
    for i in range(D.n):
        a, b = D.node_ptr[i], D.node_ptr[i + 1]
        ea, eb = D.edge_ptr[i], D.edge_ptr[i + 1]
        s, d = D.edge_src[ea:eb], D.edge_dst[ea:eb]
        lf.append(levels(b - a, s, d))
        lb.append(levels(b - a, d, s))
    D.lvl_f = np.concatenate(lf).astype(np.int16)
    D.lvl_b = np.concatenate(lb).astype(np.int16)
    np.savez_compressed(cache, lvl_f=D.lvl_f, lvl_b=D.lvl_b)
    return D


def make_batch(D, idx):
    """Stack several designs into one big graph. Returns numpy arrays."""
    nt, lf, lb, src, dst, prt, bat = [], [], [], [], [], [], []
    off = 0
    for k, i in enumerate(idx):
        a, b = D.node_ptr[i], D.node_ptr[i + 1]
        ea, eb = D.edge_ptr[i], D.edge_ptr[i + 1]
        nt.append(D.node_type[a:b])
        lf.append(D.lvl_f[a:b])
        lb.append(D.lvl_b[a:b])
        src.append(D.edge_src[ea:eb].astype(np.int64) + off)
        dst.append(D.edge_dst[ea:eb].astype(np.int64) + off)
        prt.append(D.edge_port[ea:eb])
        bat.append(np.full(b - a, k, dtype=np.int64))
        off += b - a
    return dict(
        node_type=np.concatenate(nt).astype(np.int64),
        lvl_f=np.concatenate(lf).astype(np.float32) / 100.0,
        lvl_b=np.concatenate(lb).astype(np.float32) / 100.0,
        src=np.concatenate(src), dst=np.concatenate(dst),
        port=np.concatenate(prt).astype(np.int64),
        batch=np.concatenate(bat), n_graphs=len(idx))

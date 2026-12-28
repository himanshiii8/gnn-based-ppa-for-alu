#!/usr/bin/env python3
"""
GNN for PPA prediction (plain PyTorch, no PyTorch Geometric needed).

Order of use:
  python3 train_gnn.py --selftest     # checks the code is correct (about 1 minute)
  python3 train_gnn.py --smoke        # tiny run, tells you how long the real run will take
  python3 train_gnn.py                # the real run (checkpoints every epoch)
  python3 train_gnn.py --resume       # continue after an interruption

Model
  Input : one design's gate-level graph. Each node has a gate type, its depth from the inputs,
          its depth to the outputs, and its in/out degree. Each wire has a port type (A, B, S, D).
  Layers: every layer sends a message along each wire (driver -> user) and against it, using a
          different weight for each port type, averages the messages, and updates the node.
  Output: pooled over the graph (sum, mean, max) -> 32 numbers = 8 ABC scripts x 4 labels
          (cells, area, delay, power), predicted in log scale.
"""
import argparse, csv, math, os, sys, time
import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
except ImportError:
    sys.exit("PyTorch is missing in this environment (try: source ~/gnn_env/bin/activate)")
import gnn_utils as U


# ------------------------------------------------------------------ model
class Layer(nn.Module):
    def __init__(self, H, P):
        super().__init__()
        self.H, self.P = H, P
        self.fwd = nn.Linear(H, P * H, bias=False)      # one H x H matrix per port, along the wire
        self.bwd = nn.Linear(H, P * H, bias=False)      # one per port, against the wire
        self.mlp = nn.Sequential(nn.Linear(3 * H, H), nn.ReLU(), nn.Linear(H, H))
        self.norm = nn.LayerNorm(H)

    def forward(self, h, src, dst, port, indeg, outdeg):
        N = h.shape[0]
        mf = self.fwd(h).view(N, self.P, self.H)[src, port]     # message from driver src, matrix of the wire's port
        mb = self.bwd(h).view(N, self.P, self.H)[dst, port]     # message from user dst
        zeros = torch.zeros_like(h)
        agg_f = torch.index_add(zeros, 0, dst, mf) / indeg.clamp(min=1).unsqueeze(1)
        agg_b = torch.index_add(zeros, 0, src, mb) / outdeg.clamp(min=1).unsqueeze(1)
        return self.norm(h + self.mlp(torch.cat([h, agg_f, agg_b], dim=1)))


def pool(h, batch, B):
    """Per-graph sum, mean, max of node vectors, plus log of the node count."""
    H = h.shape[1]
    s = torch.zeros(B, H, dtype=h.dtype).index_add(0, batch, h)
    cnt = torch.zeros(B, dtype=h.dtype).index_add(0, batch, torch.ones(h.shape[0], dtype=h.dtype))
    idx = batch.unsqueeze(1).expand(-1, H).contiguous()
    mx = torch.full((B, H), -1e9, dtype=h.dtype).scatter_reduce(0, idx, h, reduce="amax", include_self=True)
    return torch.cat([s / 1000.0, s / cnt.unsqueeze(1), mx, torch.log(cnt).unsqueeze(1) / 8.0], dim=1)


class Net(nn.Module):
    def __init__(self, n_types, n_ports, H=64, L=4, n_out=32):
        super().__init__()
        self.emb = nn.Embedding(n_types, H)
        self.inp = nn.Linear(H + 4, H)
        self.layers = nn.ModuleList([Layer(H, n_ports) for _ in range(L)])
        self.head = nn.Sequential(nn.Linear(3 * H + 1, 2 * H), nn.ReLU(), nn.Linear(2 * H, n_out))

    def forward(self, b):
        nt, src, dst, port, batch = b["node_type"], b["src"], b["dst"], b["port"], b["batch"]
        N = nt.shape[0]
        ones = torch.ones(src.shape[0])
        indeg = torch.zeros(N).index_add(0, dst, ones)
        outdeg = torch.zeros(N).index_add(0, src, ones)
        x = torch.cat([self.emb(nt), b["lvl_f"].unsqueeze(1), b["lvl_b"].unsqueeze(1),
                       torch.log1p(indeg).unsqueeze(1), torch.log1p(outdeg).unsqueeze(1)], dim=1)
        h = F.relu(self.inp(x))
        for layer in self.layers:
            h = layer(h, src, dst, port, indeg, outdeg)
        return self.head(pool(h, batch, b["n_graphs"]))


# ------------------------------------------------------------------ data helpers
def to_t(batch):
    return {k: (torch.from_numpy(v) if isinstance(v, np.ndarray) else v) for k, v in batch.items()}


def prepare_targets(D):
    y = np.where(D.Y > 0, D.Y, 1.0).reshape(D.n, -1).astype(np.float64)    # (n, 32), index = script*4 + label
    logY = np.log(y)
    tr = D.split == 0
    mu, sd = logY[tr].mean(0), logY[tr].std(0) + 1e-6
    T = ((logY - mu) / sd).astype(np.float32)
    M = np.repeat(D.mask, len(D.labels), axis=1).astype(np.float32)
    return T, M, mu, sd


@torch.no_grad()
def predict(model, D, idx, mu, sd, bs=64):
    model.eval()
    out = [model(to_t(U.make_batch(D, idx[i:i + bs]))).numpy() for i in range(0, len(idx), bs)]
    z = np.concatenate(out).astype(np.float64)
    return np.exp(z * sd + mu).reshape(len(idx), len(D.scripts), len(D.labels))


def scores(D, idx, pred):
    res = {}
    for l, name in enumerate(D.labels):
        m = D.mask[idx]
        y, p = D.Y[idx][:, :, l][m].astype(np.float64), pred[:, :, l][m]
        ape = np.abs(p - y) / y * 100
        res[name] = dict(MAPE=float(ape.mean()), medAPE=float(np.median(ape)),
                         R2=float(1 - ((y - p) ** 2).sum() / ((y - y.mean()) ** 2).sum()))
    return res


# ------------------------------------------------------------------ self-test
def selftest(args):
    torch.manual_seed(0)
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  [{'PASS' if cond else 'FAIL'}] {name} {extra}")

    print("1. message-passing layer equals a slow loop version")
    H, P, N = 8, 4, 9
    layer = Layer(H, P).eval()
    h = torch.randn(N, H)
    src = torch.tensor([0, 1, 2, 3, 4, 5, 6, 7, 0, 2, 4])
    dst = torch.tensor([3, 3, 4, 5, 5, 6, 7, 8, 8, 8, 1])
    port = torch.tensor([0, 1, 2, 3, 0, 1, 2, 3, 0, 1, 2])
    ones = torch.ones(len(src))
    indeg, outdeg = torch.zeros(N).index_add(0, dst, ones), torch.zeros(N).index_add(0, src, ones)
    with torch.no_grad():
        fast = layer(h, src, dst, port, indeg, outdeg)
        Wf, Wb = layer.fwd.weight.view(P, H, H), layer.bwd.weight.view(P, H, H)
        af, ab = torch.zeros(N, H), torch.zeros(N, H)
        for e in range(len(src)):
            u, v, p = int(src[e]), int(dst[e]), int(port[e])
            af[v] += Wf[p] @ h[u]
            ab[u] += Wb[p] @ h[v]
        af /= indeg.clamp(min=1).unsqueeze(1)
        ab /= outdeg.clamp(min=1).unsqueeze(1)
        slow = layer.norm(h + layer.mlp(torch.cat([h, af, ab], 1)))
    check("layer output", torch.allclose(fast, slow, atol=1e-5), f"(largest difference {float((fast - slow).abs().max()):.2e})")

    print("2. graph pooling equals a slow loop version")
    hh = torch.randn(10, H)
    bat = torch.tensor([0, 0, 0, 1, 1, 2, 2, 2, 2, 2])
    g = pool(hh, bat, 3)
    good = True
    for k in range(3):
        r = hh[bat == k]
        ref = torch.cat([r.sum(0) / 1000, r.mean(0), r.max(0).values, (torch.log(torch.tensor(float(len(r)))) / 8).view(1)])
        good = good and torch.allclose(g[k], ref, atol=1e-5)
    check("sum / mean / max / log-size", good)

    if not os.path.exists(args.data):
        print(f"(skipping the tests that need {args.data}: file not found)")
        print("SELF-TEST", "PASSED (partial)" if ok else "FAILED")
        return ok
    D = U.load_data(args.data)
    model = Net(D.n_types, D.n_ports, H=16, L=3).eval()
    tr = np.where(D.split == 0)[0]

    print("3. designs in one batch do not influence each other")
    idx = list(tr[[0, 5, 17, 40]])
    with torch.no_grad():
        both = model(to_t(U.make_batch(D, idx)))
        single = torch.cat([model(to_t(U.make_batch(D, [i]))) for i in idx])
    check("batch of 4 equals 4 separate runs", torch.allclose(both, single, atol=1e-4),
          f"(largest difference {float((both - single).abs().max()):.2e})")

    print("4. the answer does not depend on how nodes and wires are numbered")
    i = int(tr[3])
    b = U.make_batch(D, [i])
    n = len(b["node_type"])
    pos = np.random.RandomState(1).permutation(n)               # old node k moves to position pos[k]
    b2 = dict(b)
    for key in ("node_type", "lvl_f", "lvl_b", "batch"):
        a2 = np.empty_like(b[key]); a2[pos] = b[key]; b2[key] = a2
    eorder = np.random.RandomState(2).permutation(len(b["src"]))
    b2["src"], b2["dst"], b2["port"] = pos[b["src"]][eorder], pos[b["dst"]][eorder], b["port"][eorder]
    with torch.no_grad():
        o1, o2 = model(to_t(b)), model(to_t(b2))
    check("renumbered graph gives the same output", torch.allclose(o1, o2, atol=1e-4),
          f"(largest difference {float((o1 - o2).abs().max()):.2e})")

    print("5. gradients flow and the model can learn (8 designs, 150 steps)")
    T, M, _, _ = prepare_targets(D)
    sel = list(tr[:8])
    net = Net(D.n_types, D.n_ports, H=32, L=3)
    opt = torch.optim.AdamW(net.parameters(), lr=3e-3)
    batch, tgt = to_t(U.make_batch(D, sel)), torch.from_numpy(T[sel])
    first = last = None
    for step in range(150):
        loss = ((net(batch) - tgt) ** 2).mean()
        opt.zero_grad(); loss.backward(); opt.step()
        first = loss.item() if first is None else first
        last = loss.item()
    finite = all(torch.isfinite(p.grad).all() for p in net.parameters() if p.grad is not None)
    check("all gradients finite", finite)
    check("loss falls to under 30% of its start", last < 0.3 * first, f"({first:.3f} -> {last:.3f})")
    print("\nSELF-TEST", "PASSED" if ok else "FAILED")
    return ok


# ------------------------------------------------------------------ training
def run(args):
    D = U.load_data(args.data)
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.RandomState(args.seed)
    T, M, mu, sd = prepare_targets(D)
    tr, va, te = (np.where(D.split == k)[0] for k in (0, 1, 2))
    if args.smoke:
        tr, va, args.epochs = tr[:300], va[:100], 2
    print(f"designs: train {len(tr)}, val {len(va)}, test {len(te)} | threads {args.threads} | "
          f"hidden {args.hidden}, layers {args.layers}, batch {args.batch}, epochs {args.epochs}")
    model = Net(D.n_types, D.n_ports, args.hidden, args.layers, len(D.scripts) * len(D.labels))
    print(f"parameters: {sum(p.numel() for p in model.parameters()):,}")
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    os.makedirs(args.out, exist_ok=True)
    start, best = 0, float("inf")
    last_path, best_path = f"{args.out}/last.pt", f"{args.out}/best.pt"
    if args.resume and os.path.exists(last_path):
        ck = torch.load(last_path, weights_only=False)
        model.load_state_dict(ck["model"]); opt.load_state_dict(ck["opt"])
        start, best = ck["epoch"], ck["best"]
        print(f"resuming after epoch {start}, best val MAPE so far {best:.2f}%")
    new_log = not (args.resume and os.path.exists(f"{args.out}/log.csv"))
    logf = open(f"{args.out}/log.csv", "w" if new_log else "a", newline="")
    lw = csv.writer(logf, lineterminator="\n")
    if new_log:
        lw.writerow(["epoch", "train_loss"] + [f"val_MAPE_{l}" for l in D.labels] + ["val_mean_MAPE", "seconds"])

    t_train_total = 0.0
    for epoch in range(start, args.epochs):
        for g in opt.param_groups:
            g["lr"] = args.lr * 0.5 * (1 + math.cos(math.pi * epoch / args.epochs))
        model.train()
        perm = rng.permutation(tr)
        t0, tot, cnt = time.time(), 0.0, 0
        for i in range(0, len(perm), args.batch):
            idx = perm[i:i + args.batch]
            out = model(to_t(U.make_batch(D, idx)))
            tgt, msk = torch.from_numpy(T[idx]), torch.from_numpy(M[idx])
            loss = (((out - tgt) ** 2) * msk).sum() / msk.sum()
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tot += loss.item() * len(idx)
            cnt += len(idx)
        t_train = time.time() - t0
        t_train_total += t_train
        sc = scores(D, va, predict(model, D, va, mu, sd))
        vm = float(np.mean([sc[l]["MAPE"] for l in D.labels]))
        secs = time.time() - t0
        print(f"epoch {epoch+1:3d}/{args.epochs}  train loss {tot/cnt:.4f}  val MAPE " +
              "  ".join(f"{l} {sc[l]['MAPE']:.2f}%" for l in D.labels) + f"  | mean {vm:.2f}%  [{secs:.0f}s]", flush=True)
        lw.writerow([epoch + 1, f"{tot/cnt:.5f}"] + [f"{sc[l]['MAPE']:.3f}" for l in D.labels] + [f"{vm:.3f}", f"{secs:.0f}"])
        logf.flush()
        if vm < best:
            best = vm
            torch.save(model.state_dict(), best_path)
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "epoch": epoch + 1, "best": best}, last_path)

    if args.smoke:
        per_design = t_train_total / (args.epochs * len(tr))
        full = per_design * 6689
        print(f"\nSMOKE RUN OK. Training speed: {per_design*1000:.0f} ms per design.")
        print(f"A full epoch of 6,689 designs would take about {full/60:.1f} min, "
              f"so 40 epochs would take about {full*40/3600:.1f} hours.")
        return

    # ---- final: best checkpoint on the TEST set, once
    model.load_state_dict(torch.load(best_path))
    pred = predict(model, D, te, mu, sd)
    sc = scores(D, te, pred)
    base = {}
    bp = "baseline_results/metrics.csv"
    if os.path.exists(bp):
        for r in csv.DictReader(open(bp)):
            if r["split"] == "test":
                base[(r["features"][0], r["target"])] = r
    print("\n=== TEST set (designs and operation sets the model never saw) ===")
    print(f"{'target':9s} {'GNN MAPE %':>11s} {'GNN R2':>8s} | {'baseline A %':>13s} {'baseline B %':>13s}")
    for l in D.labels:
        a_, b_ = base.get(("A", l)), base.get(("B", l))
        print(f"{l:9s} {sc[l]['MAPE']:11.2f} {sc[l]['R2']:8.3f} | "
              f"{float(a_['MAPE']) if a_ else float('nan'):13.2f} {float(b_['MAPE']) if b_ else float('nan'):13.2f}")
    with open(f"{args.out}/test_metrics.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["target", "MAPE", "medAPE", "R2"])
        for l in D.labels:
            w.writerow([l, f"{sc[l]['MAPE']:.4f}", f"{sc[l]['medAPE']:.4f}", f"{sc[l]['R2']:.5f}"])
    with open(f"{args.out}/test_predictions.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["design_id", "abc"] + [f"{l}_true" for l in D.labels] + [f"{l}_pred" for l in D.labels])
        for r, i in enumerate(te):
            for k, s in enumerate(D.scripts):
                w.writerow([D.designs[i], s] + [f"{D.Y[i, k, j]:.4f}" for j in range(len(D.labels))] +
                           [f"{pred[r, k, j]:.4f}" for j in range(len(D.labels))])
    print(f"\nwritten: {args.out}/test_metrics.csv, test_predictions.csv, log.csv, best.pt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="gnn_data.npz")
    ap.add_argument("--out", default="gnn_results")
    ap.add_argument("--hidden", type=int, default=64)
    ap.add_argument("--layers", type=int, default=4)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--threads", type=int, default=min(10, os.cpu_count() or 4))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(0 if selftest(a) else 1)
    run(a)


if __name__ == "__main__":
    main()

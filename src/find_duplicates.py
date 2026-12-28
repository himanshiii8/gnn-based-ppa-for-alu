#!/usr/bin/env python3
"""
Step 3: find duplicate designs.

Two designs are duplicates if they synthesize to the same circuit. We cannot
compare Verilog text (different adder styles are written differently), so we
run Yosys 'synth' (no technology mapping), turn the netlist into a graph, and
fingerprint the wiring with a Weisfeiler-Lehman hash. Same fingerprint = same
wiring, so only truly identical circuits are merged.

  python3 find_duplicates.py --widths 4 --jobs 4        # one width, ~3 minutes
  python3 find_duplicates.py --jobs 4                    # all widths (long)

Writes: dup_report.csv  (design_id, fingerprint_id, group_size, keep)
        keep=1 for the first design of each group, 0 for the rest.
"""
import argparse, csv, json, os, shutil, subprocess, hashlib, tempfile
from concurrent.futures import ThreadPoolExecutor
import gen_designs as G


def wl_hash(js, rounds=5):
    """Weisfeiler-Lehman hash of the netlist graph (cells = nodes, wires = edges).
    Same hash = same wiring (ignoring names and the order bits are numbered in)."""
    mod = next(iter(js["modules"].values()))
    label, ins = {}, {}                      # node -> label ; node -> [(port, driver node)]
    driver = {}                              # net bit -> node that drives it
    for pname, p in mod["ports"].items():
        if p["direction"] == "input":
            for b in p["bits"]:
                if isinstance(b, int):
                    node = ("PI", b)
                    label[node] = "PI_" + pname
                    ins[node] = []
                    driver[b] = node
    for cname, c in mod["cells"].items():
        node = ("C", cname)
        label[node] = c["type"]
        ins[node] = []
        for port, bits in c["connections"].items():
            if c["port_directions"][port] == "output":
                for b in bits:
                    if isinstance(b, int):
                        driver[b] = node
    for cname, c in mod["cells"].items():
        node = ("C", cname)
        for port, bits in c["connections"].items():
            if c["port_directions"][port] == "input":
                for b in bits:
                    ins[node].append((port, driver.get(b, ("K", str(b)))))
    for pname, p in mod["ports"].items():
        if p["direction"] == "output":
            for i, b in enumerate(p["bits"]):
                node = ("PO", pname, i)
                label[node] = "PO_" + pname
                ins[node] = [("D", driver.get(b, ("K", str(b))))]
    for n in list(ins.values()):
        for _, d in n:
            if d[0] == "K" and d not in label:
                label[d] = "K_" + d[1]
                ins[d] = []
    cur = dict(label)
    for _ in range(rounds):
        nxt = {}
        for n in cur:
            sig = cur[n] + "|" + ",".join(sorted(f"{p}:{cur[d]}" for p, d in ins[n]))
            nxt[n] = hashlib.md5(sig.encode()).hexdigest()[:12]
        cur = nxt
    return hashlib.md5(",".join(sorted(cur.values())).encode()).hexdigest()[:10]


def fingerprint(args):
    did, path = args
    top = "alu_" + did
    tmp = tempfile.mkdtemp(prefix="fp_")
    try:
        subprocess.run(["yosys", "-q", "-p",
                        f"read_verilog {path}; synth -top {top}; write_json {tmp}/n.json"],
                       capture_output=True, text=True)
        return did, wl_hash(json.load(open(f"{tmp}/n.json")))
    except Exception:
        return did, None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--designs", default="designs")
    ap.add_argument("--widths", type=int, nargs="*", default=G.WIDTHS)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--results", default="", help="results.csv: designs already measured are kept first (optional)")
    a = ap.parse_args()

    todo = [(d["id"], f"{a.designs}/{d['id']}.v") for d in G.enumerate_designs(a.widths)]
    print(f"fingerprinting {len(todo)} designs ...")
    fp = {}
    with ThreadPoolExecutor(a.jobs) as ex:
        for i, (did, f) in enumerate(ex.map(fingerprint, todo), 1):
            fp[did] = f
            if i % 200 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    measured = set()
    if a.results and os.path.exists(a.results):
        measured = {r["design_id"] for r in csv.DictReader(open(a.results))}
    failed = [d for d, f in fp.items() if f is None]
    groups = {}
    for did, f in fp.items():
        if f is not None:
            groups.setdefault(f, []).append(did)
    with open("dup_report.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["design_id", "fingerprint", "group_size", "keep"])
        for f, members in groups.items():
            for i, did in enumerate(sorted(members, key=lambda x: (x not in measured, not any(f'_{a}_' in x for a in ('behav', 'cla', 'ripple')), x))):
                w.writerow([did, f, len(members), 1 if i == 0 else 0])
        for did in failed:
            w.writerow([did, "FAILED", 1, 1])

    n = len(todo)
    distinct = len(groups)
    print(f"\ndesigns checked      : {n}")
    print(f"distinct circuits    : {distinct}")
    print(f"duplicates to drop   : {n - len(failed) - distinct}")
    print(f"could not fingerprint: {len(failed)}")
    big = sorted(groups.values(), key=len, reverse=True)[:5]
    print("largest duplicate groups:")
    for m in big:
        if len(m) > 1:
            print(f"  {len(m)} designs, e.g. {', '.join(sorted(m)[:3])}")
    print("report written to dup_report.csv")


if __name__ == "__main__":
    main()

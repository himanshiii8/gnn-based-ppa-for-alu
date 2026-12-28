#!/usr/bin/env python3
"""
Rebuild the gate-level graph files graphs/<design_id>.json with Yosys only
(no ABC mapping, no OpenSTA, so it is fast).  Use it when you have the labels (dataset CSV)
but not the graphs, or to prepare graphs before the long synthesis run.

  python3 make_graphs.py --from-dataset csv_dataset/dataset_final.csv --jobs 10
  python3 make_graphs.py --widths 4 8 16 32 64 --dups dup_report.csv --jobs 10

It runs the same Yosys commands as run_one.py (read, hierarchy, proc, opt, synth, write_json),
so the graph is the same one run_one.py saves. Existing files are skipped, so it can be restarted.
"""
import argparse, csv, os, shutil, subprocess, sys, tempfile, time
from multiprocessing import Pool
import gen_designs as G

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "graphs")


def work(d):
    did = d["id"]
    final = f"{OUT}/{did}.json"
    if os.path.exists(final):
        return did, "skip", ""
    tmp = tempfile.mkdtemp(prefix="g_")
    try:
        vf = f"{tmp}/d.v"
        open(vf, "w").write(G.make_verilog(d))
        top = "alu_" + did
        r = subprocess.run(["yosys", "-q", "-p", f"read_verilog {vf}; hierarchy -check -top {top}; proc; opt; "
                            f"synth -top {top}; write_json {tmp}/g.json"], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(f"{tmp}/g.json"):
            return did, "fail", r.stderr[-200:]
        part = f"{final}.{os.getpid()}.tmp"
        shutil.move(f"{tmp}/g.json", part)
        os.replace(part, final)
        return did, "ok", ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-dataset", default="", help="any CSV with a design_id column")
    ap.add_argument("--widths", type=int, nargs="*", default=G.WIDTHS)
    ap.add_argument("--dups", nargs="*", default=[], help="dup report csv files; keep=0 designs are skipped")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    by_id = {d["id"]: d for d in G.enumerate_designs(sorted(set(a.widths) | set(G.WIDTHS)))}
    if a.from_dataset:
        ids = sorted({r["design_id"] for r in csv.DictReader(open(a.from_dataset))})
    else:
        skip = set()
        for fn in a.dups:
            skip |= {r["design_id"] for r in csv.DictReader(open(fn)) if r["keep"] == "0"}
        ids = sorted(d["id"] for d in G.enumerate_designs(a.widths) if d["id"] not in skip)
    missing = [i for i in ids if i not in by_id]
    if missing:
        sys.exit(f"{len(missing)} design ids are not in the generator's design space, e.g. {missing[:3]}")
    todo = [by_id[i] for i in ids if not os.path.exists(f"{OUT}/{i}.json")]
    if a.limit:
        todo = todo[:a.limit]
    os.makedirs(OUT, exist_ok=True)
    print(f"designs wanted: {len(ids)} | to build now: {len(todo)}")
    t0, ok, bad = time.time(), 0, []
    with Pool(a.jobs) as pool:
        for i, (did, st, err) in enumerate(pool.imap_unordered(work, todo, chunksize=4), 1):
            if st == "fail":
                bad.append((did, err))
            else:
                ok += 1
            if i % 200 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)}  ok={ok} failed={len(bad)}  {(time.time()-t0)/60:.1f} min", flush=True)
    if bad:
        open(f"{HERE}/graphs_failures.txt", "w").write("\n".join(f"{d}\t{e}" for d, e in bad))
        print(f"{len(bad)} failed, listed in graphs_failures.txt")
    print(f"done: {ok} built in {(time.time()-t0)/60:.1f} min -> {OUT}/")


if __name__ == "__main__":
    main()

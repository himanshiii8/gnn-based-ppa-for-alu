#!/usr/bin/env python3
"""
Simulate generated designs with Icarus Verilog against a golden model.

  python verify_designs.py --sample 300          # random sample over all widths
  python verify_designs.py --sample 0 --widths 8 # every design of width 8 (slow)
Always includes: for every width, the full op set with every adder x shifter combo.
"""
import argparse, random, subprocess, tempfile, shutil
from concurrent.futures import ThreadPoolExecutor
import gen_designs as G


def run(d):
    work = tempfile.mkdtemp(prefix="v_")
    try:
        v, tb, out = f"{work}/d.v", f"{work}/tb.v", f"{work}/sim"
        open(v, "w").write(G.make_verilog(d))
        open(tb, "w").write(G.make_tb(d))
        c = subprocess.run(["iverilog", "-g2012", "-o", out, v, tb], capture_output=True, text=True)
        if c.returncode != 0:
            return d["id"], "COMPILE_ERROR", c.stderr[:200]
        r = subprocess.run(["vvp", out], capture_output=True, text=True).stdout
        return d["id"], ("PASS" if "PASS" in r else "FAIL"), r.strip()[:200]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--widths", type=int, nargs="*", default=G.WIDTHS)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()

    alld = list(G.enumerate_designs(a.widths))
    random.seed(a.seed)
    chosen = {d["id"]: d for d in (random.sample(alld, a.sample) if a.sample else alld)}
    for d in alld:                                   # always include full-op combos
        if len(d["ops"]) == 8:
            chosen[d["id"]] = d
    todo = list(chosen.values())
    print(f"simulating {len(todo)} designs ...")
    bad = 0
    with ThreadPoolExecutor(a.jobs) as ex:
        for did, st, info in ex.map(run, todo):
            if st != "PASS":
                bad += 1
                print(st, did, info)
    print(f"done: {len(todo) - bad} PASS, {bad} not passing")


if __name__ == "__main__":
    main()

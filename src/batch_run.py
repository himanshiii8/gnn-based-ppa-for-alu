#!/usr/bin/env python3
"""
Batch runner: runs every (design x ABC script) through run_one at one fixed clock
and appends rows to results.csv.

  * resumable : rows already in results.csv are skipped, so you can Ctrl+C and restart
  * parallel  : --jobs N worker processes (one Yosys+OpenSTA run each)
  * safe      : a failed run is logged to failures.csv and the batch carries on
  * shuffled  : designs run in a fixed random order, so a partial run is still a
                random sample over all widths / operation sets / adder / shifter types

Examples
  python3 batch_run.py --widths 4 --limit 40 --jobs 4          # small test
  python3 batch_run.py --jobs 4                                 # everything
  python3 batch_run.py --jobs 4 --scripts default resyn2        # only some scripts

Duplicate designs: pass the reports from find_duplicates.py with --dups
  python3 batch_run.py --jobs 4 --dups dup_w4.csv dup_report.csv
"""
import argparse, csv, os, random, time
from multiprocessing import Pool
import gen_designs as G
import run_one as R

SCRIPTS = ["default", "resyn2", "nodelay_map", "area_map", "resyn", "dch_map",
           "compress2rs", "resyn2rs_dch"]
CLOCK = 10.0
FAILS = os.path.join(R.HERE, "failures.csv")


def work(task):
    did, abc = task
    t = time.time()
    try:
        rows = R.run_one(did, abc, 0, [CLOCK])
        return did, abc, rows, "", time.time() - t
    except Exception as e:                      # keep going, log it
        return did, abc, None, repr(e)[:200], time.time() - t


def already_done():
    done = set()
    if os.path.exists(R.CSV_PATH):
        with open(R.CSV_PATH) as f:
            for r in csv.DictReader(f):
                if float(r["abc_D_ps"]) == 0 and float(r["clock_ns"]) == CLOCK:
                    done.add((r["design_id"], r["abc"]))
    return done


def skip_list(files):
    skip = set()
    for fn in files or []:
        with open(fn) as f:
            for r in csv.DictReader(f):
                if r["keep"] == "0":
                    skip.add(r["design_id"])
    return skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--widths", type=int, nargs="*", default=G.WIDTHS)
    ap.add_argument("--scripts", nargs="*", default=SCRIPTS)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="only the first N tasks (testing)")
    ap.add_argument("--dups", nargs="*", help="dup report csv files (keep=0 rows are skipped)")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()

    skip = skip_list(a.dups)
    designs = [d["id"] for d in G.enumerate_designs(a.widths) if d["id"] not in skip]
    random.Random(a.seed).shuffle(designs)
    done = already_done()
    tasks = [(d, s) for d in designs for s in a.scripts if (d, s) not in done]
    total_all = len(designs) * len(a.scripts)
    if a.limit:
        tasks = tasks[:a.limit]
    print(f"designs: {len(designs)} (skipped as duplicates: {len(skip)}) | scripts: {len(a.scripts)}")
    print(f"total runs wanted: {total_all} | already done: {len(done)} | to run now: {len(tasks)}")
    if not tasks:
        print("nothing to do")
        return

    t0, ok, bad = time.time(), 0, 0
    per_script = {}
    newfail = not os.path.exists(FAILS)
    ff = open(FAILS, "a", newline="")
    fw = csv.writer(ff, lineterminator="\n")
    if newfail:
        fw.writerow(["design_id", "abc", "error"])
    try:
        with Pool(a.jobs) as pool:
            for did, abc, rows, err, secs in pool.imap_unordered(work, tasks, chunksize=1):
                if rows:
                    R.append_rows(rows)
                    ok += 1
                else:
                    fw.writerow([did, abc, err])
                    ff.flush()
                    bad += 1
                n = per_script.setdefault(abc, [0, 0.0])
                n[0] += 1
                n[1] += secs
                k = ok + bad
                if k % 100 == 0 or k == len(tasks):
                    el = time.time() - t0
                    eta = el / k * (len(tasks) - k)
                    print(f"  {k}/{len(tasks)}  ok={ok} failed={bad}  "
                          f"elapsed {el/60:.1f} min  ETA {eta/60:.1f} min", flush=True)
    except KeyboardInterrupt:
        print("\nstopped. Progress is saved in results.csv; run the same command to resume.")
    finally:
        ff.close()
    print(f"\nfinished: {ok} ok, {bad} failed, {(time.time()-t0)/60:.1f} min")
    print("average seconds per run, by script:")
    for s, (n, t) in sorted(per_script.items()):
        print(f"  {s:14s} {t/n:5.2f}s  ({n} runs)")
    if bad:
        print("failures are listed in failures.csv")


if __name__ == "__main__":
    main()

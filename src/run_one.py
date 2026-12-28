#!/usr/bin/env python3
"""
Step 4: ONE run. Takes one generated design, runs Yosys+ABC, then OpenSTA at each
clock you list, and appends one row per clock to results.csv.

  python3 run_one.py <design_id> <abc_name> <abc_D_ps> <clock_ns> [<clock_ns> ...]

  abc_name : default | resyn2 | any name from abc_scripts/ (without .abc)
  abc_D_ps : ABC delay target in ps, 0 = none

Example:
  python3 run_one.py w8_mff_ripple_by1 default 0 10
  python3 run_one.py w8_mff_ripple_by1 default 0 2 10 20
"""
import csv, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("ALU_ASSETS", os.path.join(HERE, "..", "assets"))   # liberty, ban_opts.txt, resyn2.abc
LIB = f"{BASE}/sky130_fd_sc_hd__tt_025C_1v80.lib"
BAN = open(f"{BASE}/ban_opts.txt").read().strip()
ABC = {"default": "", "resyn2": f"-script {BASE}/resyn2.abc"}
_AB = f"{HERE}/abc_scripts"                              # extra scripts: any abc_scripts/<name>.abc
if os.path.isdir(_AB):
    for _f in sorted(os.listdir(_AB)):
        if _f.endswith(".abc") and _f[:-4] not in ABC:
            ABC[_f[:-4]] = f"-script {_AB}/{_f}"
GRAPHS = f"{HERE}/graphs"
CSV_PATH = f"{HERE}/results.csv"
HEADER = ["design_id", "W", "abc", "abc_D_ps", "clock_ns", "cells", "area_um2",
          "delay_ns", "slack_ns", "power_uW"]


# ---------------------------------------------------------------- parsing
def parse_yosys(out):
    m = re.findall(r"Number of cells:\s+(\d+)", out) or re.findall(r"\n\s+(\d+)\s+cells", out)
    a = re.findall(r"Chip area for (?:top )?module '.*?':\s+([\d.]+)", out)
    if not m or not a:
        raise ValueError("could not find cell count / chip area in Yosys output")
    return int(m[-1]), float(a[-1])


def parse_sta(s):
    d = re.findall(r"([\d.]+)\s+data arrival time", s)
    sl = re.findall(r"(-?[\d.]+)\s+slack", s)
    tot = [l for l in s.splitlines() if l.startswith("Total")]
    if not d or not sl or not tot:
        raise ValueError("could not find delay / slack / power in OpenSTA output")
    vals = re.findall(r"[\d.]+e[+-]\d+", tot[0])
    return float(d[0]), float(sl[0]), float(vals[3]) * 1e6


# ---------------------------------------------------------------- one run
def run_one(did, abc_name, delay_ps, clocks):
    vfile = f"{HERE}/designs/{did}.v"
    if not os.path.exists(vfile):
        raise FileNotFoundError(vfile)
    top = "alu_" + did
    W = int(did.split("_")[0][1:])
    os.makedirs(GRAPHS, exist_ok=True)
    work = tempfile.mkdtemp(prefix="run_")
    try:
        abc_line = (f"abc {BAN} {ABC[abc_name]} "
                    + (f"-D {delay_ps} " if delay_ps else "") + f"-liberty {LIB}")
        ys = f"""read_verilog {vfile}
hierarchy -check -top {top}
proc
opt
synth -top {top}
write_json {work}/pre_map.json
{abc_line}
opt_clean -purge
stat -liberty {LIB}
write_verilog -noattr {work}/mapped.v
"""
        open(f"{work}/flow.ys", "w").write(ys)
        y = subprocess.run(["yosys", f"{work}/flow.ys"], capture_output=True, text=True)
        cells, area = parse_yosys(y.stdout)
        gpath = f"{GRAPHS}/{did}.json"                      # pre-ABC graph: same for every script
        if not os.path.exists(gpath):
            shutil.copy(f"{work}/pre_map.json", gpath + f".{os.getpid()}.tmp")
            os.replace(gpath + f".{os.getpid()}.tmp", gpath)

        rows = []
        for clk in clocks:
            tcl = f"""read_liberty {LIB}
read_verilog {work}/mapped.v
link_design {top}
create_clock -name vclk -period {clk}
set_input_delay 0 -clock vclk [all_inputs]
set_output_delay 0 -clock vclk [all_outputs]
report_checks -path_delay max
report_power
exit
"""
            open(f"{work}/sta.tcl", "w").write(tcl)
            s = subprocess.run(["sta", "-no_init", f"{work}/sta.tcl"],
                               capture_output=True, text=True).stdout
            delay, slack, power = parse_sta(s)
            rows.append([did, W, abc_name, delay_ps, clk, cells, area, delay, slack, power])
        return rows
    finally:
        shutil.rmtree(work, ignore_errors=True)


def append_rows(rows):
    new = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new:
            w.writerow(HEADER)
        w.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(1)
    did, abc_name, delay_ps = sys.argv[1], sys.argv[2], int(sys.argv[3])
    clocks = [float(c) for c in sys.argv[4:]]
    rows = run_one(did, abc_name, delay_ps, clocks)
    append_rows(rows)
    print(",".join(HEADER))
    for r in rows:
        print(",".join(str(x) for x in r))

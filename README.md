# GNN-based PPA prediction for ALU circuits

A graph neural network that predicts the **area, delay, power and cell count** of a digital ALU
from its gate-level graph, without re-running synthesis for every design choice. The project also
builds the labeled dataset such a model needs, using only open-source tools
(Yosys, ABC, OpenSTA and the open Sky130 cell library).

B.Tech minor project, Jaypee Institute of Information Technology, Noida (2026-27).

## Results

Test error (MAPE %, lower is better) on **918 test designs (7,344 rows)** whose operation sets
were never used in training:

| Target | GNN (graph only) | Baseline A (graph summary numbers) | Baseline B (summary + design settings) |
|---|---|---|---|
| cells | 3.53 | 3.79 | 3.56 |
| area | 2.97 | 3.32 | 3.04 |
| delay | **7.98** | 9.81 | 8.22 |
| power | 3.88 | 4.43 | 3.86 |

* Predicting the training average instead gives 94% to 177% error on the same rows.
* The GNN is better than baseline A on all four targets (bootstrap, 5,000 resamples over the
  130 operation-set groups of the test set: every 95% interval is below zero). Delay is the main
  gain: 9.81% down to 7.98%, about 19% lower.
* Against baseline B, which is told the width, operations, adder and shifter, the GNN is
  statistically tied on cells, area and power, and at most slightly better on delay.
* The model alone takes 4.9 ms (32-bit design) and 13.8 ms (64-bit design) on a laptop CPU, from a
  graph that is already built. The time of the synthesis flow was not measured, so **no speed-up
  ratio is claimed**.

**Limits.** One training run with one random seed. One synthesis flow and one cell library. The test
set uses new operation sets at the *same* five widths, so nothing is claimed about unseen widths or
larger circuits. Power is OpenSTA's estimate with default switching activity at a fixed 10 ns clock.

## Dataset

* **67,672 rows** from **8,459 distinct ALU designs**, each synthesized under **8 ABC scripts**
  (801 rows repeat another script's labels exactly, so 66,871 rows have distinct labels).
* Designs come from four knobs: width (4, 8, 16, 32, 64), operation set (255 non-empty subsets of
  ADD, SUB, AND, OR, XOR, NOT, SHL, SHR), adder style (ripple-carry, carry-lookahead, carry-select,
  Brent-Kung, Kogge-Stone, behavioural) and shifter style (barrel, shift-by-1).
  The generator wrote 10,635 designs and 2,176 were exact duplicates (found by a graph hash), so they are skipped.
* Labels per row: `cells`, `area_um2`, `delay_ns`, `power_uW`.
* Each design is also stored as a gate-level graph (gates = nodes with 16 types, wires = edges with
  port types A, B, S, D), taken before ABC maps it, so one graph serves all 8 scripts.
* Split by **operation set**, not by random rows: train 6,689 / validation 852 / test 918 designs.

## How it works

1. `gen_designs.py` writes the Verilog of every design from the four knobs;
   `verify_designs.py` simulates designs against a plain reference model (Icarus Verilog).
2. `find_duplicates.py` hashes each synthesized graph and marks duplicate designs.
3. `batch_run.py` (with `run_one.py`) runs Yosys + ABC and OpenSTA for every design and script. It is
   parallel and restartable, and keeps going if one run fails.
4. `build_csv_dataset.py` and `make_split.py` turn the results into `dataset_final.csv`
   (plus graph CSV files) with the train / val / test column.
5. `train_baseline.py` trains gradient boosting on summary numbers (versions A and B).
6. `build_graph_data.py` and `train_gnn.py` pack the graphs and train the GNN
   (plain PyTorch, 4 message-passing layers, forward and backward messages, one weight per port type,
   one graph in and 32 numbers out: 4 labels x 8 scripts, in log scale).
7. `compare_models.py` compares the models with a bootstrap and shows where the errors are.

Extra tools: `draw_block_diagram.py` and `make_gallery.py` (a block diagram and a searchable page for
every design), `draw_graph.py` (gate-level graph picture), `make_graphs.py` (rebuild the graph files
with Yosys only), `check_results.py` (sanity checks on `results.csv`), `dataset_to_results.py` (rebuild `results.csv` from a finished dataset CSV).

## Repository layout

```
src/        all scripts (run them from inside src/)
assets/     ban_opts.txt and resyn2.abc used by the ABC runs; the Sky130 .lib is downloaded, not stored
scripts/    setup_ubuntu.sh, get_sky130.sh
docs/       project report and slides, example designs and a block diagram
run_pipeline.sh   the whole pipeline, step by step
```

## Reproducing it

Tested on Ubuntu (WSL) with Yosys 0.52, OpenSTA 3.1.0, Python 3.14 and PyTorch 2.14.1 (CPU build).

**Yosys must be 0.52 or newer.** Yosys 0.33 (the package in Ubuntu 24.04) does not accept `abc -dont_use`,
which `assets/ban_opts.txt` needs; `scripts/setup_ubuntu.sh` warns if your version is older.

```bash
bash scripts/setup_ubuntu.sh      # tools; build OpenSTA as the script describes
bash scripts/get_sky130.sh        # cell library (about 13 MB)
bash run_pipeline.sh              # see the file; the long steps are marked
```

Rough times from the original project on a 12-core laptop CPU: design generation about 1 minute;
the synthesis and timing runs several hours (the second run of 34,152 runs took 2 hours);
baseline training about 1 minute; GNN training about 40 minutes (40 epochs, about 1 minute each).
Without a GPU, which is not needed.

The numbers above are from the original run. Another CPU or other tool versions can change them
slightly, so compare a fresh run against the table before relying on it.

## Tools and credits

Yosys, ABC (UC Berkeley), OpenSTA, the SkyWater Sky130 open PDK (`sky130_fd_sc_hd`), scikit-learn, PyTorch.
The Sky130 library is not redistributed here; `scripts/get_sky130.sh` downloads it.

## License

MIT, see `LICENSE`.

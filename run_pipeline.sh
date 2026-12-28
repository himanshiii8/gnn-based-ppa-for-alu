#!/bin/bash
# The whole project, step by step. Run it from the repository root.
# Needs: yosys, iverilog, sta (OpenSTA), python3 with numpy, scikit-learn, torch,
#        and assets/sky130_fd_sc_hd__tt_025C_1v80.lib (bash scripts/get_sky130.sh).
# Steps marked LONG take hours; run them one at a time and read the output.
set -e
JOBS=${JOBS:-10}                      # parallel runs; use about your core count minus 2
cd "$(dirname "$0")/src"

python3 gen_designs.py --out designs                      # 10,635 designs + manifest.csv (about 1 min)
python3 verify_designs.py --sample 300                    # simulate a sample: expect all PASS
python3 find_duplicates.py --jobs $JOBS                   # expect 8,459 distinct, 2,176 duplicates (LONG, tens of minutes)

# LONG: Yosys + ABC + OpenSTA for 8,459 designs x 8 scripts = 67,672 runs. Restartable: run again to continue.
python3 batch_run.py --widths 4 8 16 32 64 --jobs $JOBS --dups dup_report.csv 2>&1 | tee batch.log
python3 check_results.py                                  # counts and sanity checks

python3 build_csv_dataset.py                              # csv_dataset/ (labels + graph CSV files)
python3 make_split.py --inp csv_dataset/dataset.csv --out csv_dataset/dataset_final.csv
python3 train_baseline.py                                 # about 1 min; the score the GNN must beat

python3 build_graph_data.py                               # gnn_data.npz
python3 train_gnn.py --selftest && python3 train_gnn.py --smoke
python3 train_gnn.py 2>&1 | tee gnn_run.log               # LONG: about 40 min on a CPU
python3 compare_models.py                                 # bootstrap and error breakdown

# optional: pictures of every design
python3 draw_block_diagram.py --all --only dup_report.csv
python3 make_gallery.py --only dup_report.csv             # open diagrams/index.html

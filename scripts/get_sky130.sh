#!/bin/bash
# Download the open Sky130 (sky130_fd_sc_hd, tt 025C 1v80) Liberty file into assets/.
# It is about 13 MB, so it is not stored in this repository.
set -e
cd "$(dirname "$0")/../assets"
URL="https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/master/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
curl -L --fail -o sky130_fd_sc_hd__tt_025C_1v80.lib "$URL"
SIZE=$(stat -c %s sky130_fd_sc_hd__tt_025C_1v80.lib)
if [ "$SIZE" -lt 10000000 ]; then echo "download looks wrong ($SIZE bytes)"; exit 1; fi
echo "ok: assets/sky130_fd_sc_hd__tt_025C_1v80.lib ($SIZE bytes)"

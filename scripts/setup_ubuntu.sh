#!/bin/bash
# Set up the tools on Ubuntu (WSL works). Versions used in the project: Yosys 0.52, OpenSTA 3.1.0,
# Python 3.14, PyTorch 2.14.1 (CPU build).
# NOTE: the OpenSTA build is the standard recipe from the OpenSTA README and is only printed here,
# not run. If it fails, follow https://github.com/parallaxsw/OpenSTA
set -e
sudo apt-get update
sudo apt-get install -y yosys iverilog git cmake g++ tcl-dev swig bison flex libeigen3-dev unzip
python3 -m pip install -r "$(dirname "$0")/../requirements.txt"
MIN=$(yosys -V 2>/dev/null | sed -E 's/^Yosys [0-9]+\.([0-9]+).*/\1/')
if [ -z "$MIN" ] || ! [ "$MIN" -ge 52 ] 2>/dev/null; then
  echo
  echo "WARNING: Yosys is older than 0.52 (found: $(yosys -V 2>/dev/null))."
  echo "The project used Yosys 0.52. Older versions, e.g. 0.33 from Ubuntu 24.04, do not accept"
  echo "'abc -dont_use', which assets/ban_opts.txt needs. Install a newer Yosys, for example the Linux build from"
  echo "https://github.com/YosysHQ/oss-cad-suite-build/releases  (extract it, then: source oss-cad-suite/environment)"
fi
echo
echo "Now build OpenSTA (needed for the delay and power labels):"
echo "  git clone https://github.com/parallaxsw/OpenSTA.git && cd OpenSTA"
echo "  mkdir build && cd build && cmake .. && make -j\$(nproc)"
echo "  sudo cp sta /usr/local/bin/      # then check:  sta -version"
echo "And download the cell library:   bash scripts/get_sky130.sh"

#!/bin/sh
# One-time setup for enhance.py on Linux. Needs python3 (3.11-3.13) with venv (Debian/Ubuntu: sudo apt install python3-venv).
set -e
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements.txt
echo "Done. Run:  ./enhance.sh path/to/enhance_pack.zip enhanced"

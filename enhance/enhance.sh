#!/bin/sh
# enhance.sh PACK.zip OUTDIR [options]   (run setup_linux.sh once first)
cd "$(dirname "$0")" && exec .venv/bin/python enhance.py "$@"

#!/bin/sh
# Builds both fonts and the page. Needs Python 3.11 or newer and the packages in requirements.txt.
set -e
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
"$PYTHON" src/ascii.py
"$PYTHON" src/geist.py
"$PYTHON" src/page.py

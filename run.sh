#!/usr/bin/env bash
# mtkkit - one-click launcher for Linux/macOS
set -e
cd "$(dirname "$0")"

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
    echo "[!] python3 not found"
    exit 1
fi

"$PY" -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip >/dev/null
pip install -r requirements.txt
python -m mtkkit setup --yes
python -m mtkkit update --auto || true
python -m mtkkit gui

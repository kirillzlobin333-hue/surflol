#!/usr/bin/env bash
# mtkkit - one-click launcher for Linux/macOS
cd "$(dirname "$0")"
PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
    echo "[!] python3 not found"
    exit 1
fi
exec "$PY" launch.py

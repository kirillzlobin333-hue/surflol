"""Optional "deep engine": delegate advanced BROM operations to mtkclient.

Flashing via a Download Agent, seccfg unlock and similar deep operations need
vendor DA binaries and per-chip payloads. Rather than reinventing those, mtkkit
delegates them to the well-known mtkclient project when it is installed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

MTKCLIENT_GIT = "https://github.com/bkerler/mtkclient"
INSTALL_CMD = f"{sys.executable} -m pip install git+{MTKCLIENT_GIT}"


def find_engine() -> str | None:
    """Return the command that runs mtkclient, or None if not installed."""
    exe = shutil.which("mtk")
    if exe:
        return exe
    try:
        import importlib.util

        if importlib.util.find_spec("mtkclient") is not None:
            return f"{sys.executable} -m mtkclient"
    except Exception:
        pass
    return None


def install_engine() -> int:
    print("Installing mtkclient (public GPLv3 project) from GitHub ...")
    print(f"  {INSTALL_CMD}")
    return subprocess.call(INSTALL_CMD.split())


def run(args: list[str]) -> int:
    """Run mtkclient with the given arguments.

    Examples:
        mtkkit deep -- printgpt
        mtkkit deep -- da seccfg unlock
        mtkkit deep -- rl / boot boot.bin
    """
    engine = find_engine()
    if engine is None:
        print("mtkclient is not installed. Deep BROM operations (Download Agent")
        print("flashing, seccfg unlock etc.) need it as the low-level engine.")
        print()
        print("Install it with:")
        print(f"  {INSTALL_CMD}")
        print("or:  mtkkit deep --install")
        return 3
    cmd = engine.split() + args
    print(f"-> {' '.join(cmd)}")
    return subprocess.call(cmd)


def install_interactive() -> int:
    engine = find_engine()
    if engine:
        print(f"Engine already available: {engine}")
        return 0
    if "--yes" in sys.argv or "-y" in sys.argv:
        return install_engine()
    try:
        answer = input("Install mtkclient now? [y/N]: ").strip().lower()
    except EOFError:
        answer = ""
    return install_engine() if answer in ("y", "yes") else 1

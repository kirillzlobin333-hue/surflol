"""Thin wrapper around the Android `adb` command-line tool."""

from __future__ import annotations

import logging
import shutil
import subprocess
from typing import Optional

log = logging.getLogger("mtkkit.adb")

ADB_DOCS = (
    "adb не найден. Установите Android platform-tools: "
    "https://developer.android.com/tools/releases/platform-tools "
    "(или добавьте adb в PATH)"
)


class AdbError(RuntimeError):
    pass


class Adb:
    def __init__(self, exe: Optional[str] = None):
        self.exe = exe or shutil.which("adb")
        if not self.exe:
            raise AdbError(ADB_DOCS)

    def run(self, *args: str, timeout: Optional[float] = 30) -> subprocess.CompletedProcess:
        cmd = [self.exe, *args]
        log.debug("adb: %s", " ".join(cmd))
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb timeout: {' '.join(args)}") from exc

    def devices(self) -> dict[str, str]:
        """Return {serial: state} for all listed devices."""
        out = self.run("devices").stdout
        result = {}
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                result[parts[0]] = parts[1]
        return result

    def state(self) -> str:
        """Best-effort connection state: 'device', 'offline', 'unauthorized', 'none'."""
        devs = self.devices()
        for state in devs.values():
            return state
        return "none"

    def is_ready(self) -> bool:
        return self.state() == "device"

    def reboot(self, target: str = "") -> None:
        args = ["reboot"] + ([target] if target else [])
        res = self.run(*args)
        if res.returncode != 0:
            raise AdbError(f"adb reboot failed: {res.stderr.strip()}")

    def push(self, local: str, remote: str) -> None:
        res = self.run("push", local, remote, timeout=300)
        if res.returncode != 0:
            raise AdbError(f"adb push failed: {res.stderr.strip()}")

    def pull(self, remote: str, local: str) -> None:
        res = self.run("pull", remote, local, timeout=300)
        if res.returncode != 0:
            raise AdbError(f"adb pull failed: {res.stderr.strip()}")

    def shell(self, *args: str, timeout: Optional[float] = 30) -> str:
        res = self.run("shell", *args, timeout=timeout)
        if res.returncode != 0:
            raise AdbError(f"adb shell failed: {res.stderr.strip()}")
        return res.stdout.strip()

    def install(self, apk: str) -> None:
        res = self.run("install", "-r", apk, timeout=600)
        if res.returncode != 0 or "Success" not in res.stdout:
            raise AdbError(f"adb install failed: {res.stdout.strip() or res.stderr.strip()}")

    def getprop(self, name: str) -> str:
        return self.shell("getprop", name)


def find_adb() -> Optional[str]:
    return shutil.which("adb")


def try_adb() -> Optional[Adb]:
    try:
        return Adb()
    except AdbError:
        return None

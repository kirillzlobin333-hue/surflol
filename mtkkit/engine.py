"""Engine layer: orchestration over the mtkclient project.

mtkclient (https://github.com/bkerler/mtkclient, GPLv3) does the actual
BROM/preloader/Download-Agent work: flashing, seccfg unlock, payloads etc.
mtkkit never reimplements that — it finds the engine and drives it.

Engine resolution order:
  1. pip-installed `mtkclient` package  (python -m mtkclient.mtk)
  2. console script `mtk` on PATH
  3. cloned checkout in engine/mtkclient (mtkkit setup --clone)
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from typing import Callable, Optional

log = logging.getLogger("mtkkit.engine")

MTKCLIENT_ZIP = "https://github.com/bkerler/mtkclient/archive/refs/heads/main.zip"
MTKCLIENT_GIT = "https://github.com/bkerler/mtkclient.git"
ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine", "mtkclient")

#: runtime deps of the mtkclient CLI (its Qt GUI is not needed here)
ENGINE_DEPS = [
    "pyusb",
    "pyserial",
    "colorama",
    "pycryptodome",
    "pycryptodomex",
    "mfusepy",
    "capstone",
    "keystone-engine",
    "unicorn",
]


class EngineError(RuntimeError):
    pass


class Engine:
    """A runnable mtkclient CLI instance."""

    def __init__(self, cmd: list[str], cwd: Optional[str] = None, name: str = ""):
        self.cmd = cmd
        self.cwd = cwd
        self.name = name or " ".join(cmd)

    def build(self, args: list[str]) -> list[str]:
        return list(self.cmd) + list(args)

    def run(self, args: list[str], on_line: Optional[Callable[[str], None]] = None,
            timeout: Optional[float] = None) -> int:
        """Run an mtkclient command; stream its output.

        `on_line` receives each output line (used by the GUI log). Returns the
        exit code.
        """
        cmd = self.build(args)
        log.info("engine: %s", " ".join(cmd))
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=self.cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise EngineError(f"failed to start mtkclient: {exc}") from exc

        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                line = line.rstrip("\n")
                if on_line:
                    on_line(line)
                else:
                    print(line)
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise EngineError(f"mtkclient timed out after {timeout}s")
        return proc.returncode

    # -- typed helpers (thin wrappers over documented mtkclient commands) ---

    def get_target_config(self, **kw) -> int:
        return self.run(["gettargetconfig"], **kw)

    def print_gpt(self, **kw) -> int:
        return self.run(["printgpt"], **kw)

    def read_partition(self, part: str, filename: str, **kw) -> int:
        return self.run(["r", part, filename], **kw)

    def write_partition(self, part: str, filename: str, **kw) -> int:
        return self.run(["w", part, filename], **kw)

    def erase(self, parts: str, **kw) -> int:
        return self.run(["e", parts], **kw)

    def seccfg(self, action: str = "unlock", **kw) -> int:
        return self.run(["da", "seccfg", action], **kw)

    def vbmeta_disable(self, **kw) -> int:
        """Disable dm-verity + verification (mtkclient: da vbmeta 3)."""
        return self.run(["da", "vbmeta", "3"], **kw)

    def reset(self, **kw) -> int:
        return self.run(["reset"], **kw)

    def payload_fastboot(self, **kw) -> int:
        """Boot the device into fastboot mode from BROM/preloader."""
        return self.run(["payload", "--metamode", "FASTBOOT"], **kw)

    def dump_preloader(self, filename: str, **kw) -> int:
        return self.run(["dumppreloader"], **kw)


def find_engine() -> Optional[Engine]:
    """Locate the mtkclient engine (installed package, PATH or local clone)."""
    try:
        import importlib.util

        if importlib.util.find_spec("mtkclient") is not None:
            return Engine([sys.executable, "-m", "mtkclient.mtk"], name="mtkclient (pip)")
    except Exception:
        pass

    exe = shutil.which("mtk")
    if exe:
        return Engine([exe], name="mtk (PATH)")

    if os.path.isfile(os.path.join(ENGINE_DIR, "mtk.py")):
        return Engine(
            [sys.executable, os.path.join(ENGINE_DIR, "mtk.py")],
            cwd=ENGINE_DIR,
            name="mtkclient (engine/mtkclient)",
        )
    return None


def require_engine() -> Engine:
    engine = find_engine()
    if engine is None:
        raise EngineError(
            "движок mtkclient не установлен. Запустите:  mtkkit setup\n"
            "(или склонируйте bkerler/mtkclient в папку engine/mtkclient)"
        )
    return engine


def setup(clone: bool = False, assume_yes: bool = False) -> int:
    """Install the mtkclient engine and its runtime dependencies.

    Default: pip install from the official GitHub archive (no git needed).
    --clone: git clone the sources into engine/mtkclient instead.
    """
    if find_engine() is not None:
        print("Движок mtkclient уже доступен:", find_engine().name)
        _ensure_magisk()
        return 0

    if clone:
        target = os.path.dirname(ENGINE_DIR)
        os.makedirs(target, exist_ok=True)
        if shutil.which("git") is None:
            print("git не найден — используем обычную установку через pip.")
        else:
            print(f"Клонирую mtkclient в {ENGINE_DIR} ...")
            rc = subprocess.call(["git", "clone", "--depth", "1", MTKCLIENT_GIT, ENGINE_DIR])
            if rc == 0:
                print("Готово. Дополнительные модули ставлю через pip ...")
                _pip_install_best_effort(ENGINE_DEPS)
                return 0
            print("Клонирование не удалось, пробую pip-установку ...")

    print("Устанавливаю зависимости движка (pip) ...")
    ok = _pip_install_best_effort(ENGINE_DEPS)
    print("Устанавливаю mtkclient (официальный архив GitHub) ...")
    rc = subprocess.call([sys.executable, "-m", "pip", "install", "--no-deps", MTKCLIENT_ZIP])
    if rc == 0:
        print("Движок mtkclient установлен.")
    else:
        print("Не удалось установить mtkclient автоматически.")
        print("Сделайте это вручную:")
        print(f"  {sys.executable} -m pip install {MTKCLIENT_ZIP}")
        return 3

    _ensure_magisk()
    return 0 if ok else 1


def _ensure_magisk() -> None:
    """Download the Magisk APK into the data folder (best effort)."""
    print("Проверяю Magisk APK в папке данных ...")
    try:
        from .downloader import download_magisk, find_magisk_apk

        existing = find_magisk_apk()
        if existing:
            print(f"Magisk уже скачан: {existing}")
            return
        path = download_magisk(progress=_download_progress())
        print(f"Magisk скачан: {path}")
    except Exception as exc:
        print(f"(не критично) Magisk не скачался: {exc}")
        print("Скачаете позже кнопкой в программе или командой: mtkkit magisk")


def _download_progress():
    last = [-1]

    def cb(got, total):
        pct = int(got * 100 / total) if total else 0
        if pct != last[0] and pct % 10 == 0:
            print(f"  загрузка Magisk: {pct}%")
            last[0] = pct

    return cb


def _pip_install_best_effort(packages: list[str]) -> bool:
    """Install packages one by one; optional heavy ones may fail."""
    all_ok = True
    for pkg in packages:
        rc = subprocess.call([sys.executable, "-m", "pip", "install", "-q", pkg])
        if rc != 0:
            print(f"  (не критично) не удалось установить {pkg} — часть функций может быть недоступна")
            all_ok = False
    return all_ok

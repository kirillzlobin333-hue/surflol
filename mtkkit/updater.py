"""Self-update: the program updates itself from the official GitHub repo.

Instead of downloading a fresh archive every time, mtkkit checks the main
branch of the official repository and, when a newer version is available,
replaces its own program files in place. The data folder, the venv, the
engine and user settings are never touched.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from typing import Callable, Optional

REPO = "kirillzlobin333-hue/surflol"
BRANCH = "main"
RAW_INIT = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/mtkkit/__init__.py"
TARBALL_URL = f"https://codeload.github.com/{REPO}/tar.gz/refs/heads/{BRANCH}"
USER_AGENT = "mtkkit-updater"

#: replaced in place on update
PROGRAM_FILES = ("README.md", "requirements.txt", "pyproject.toml",
                 "launch.py", "LICENSE")
PROGRAM_DIRS = ("mtkkit",)
#: launchers are replaced via *.new files when they already exist (they may
#: be in use while running; surflol.exe swaps its own *.new file in on the
#: next start). A launcher that does not exist yet is copied directly.
LAUNCHERS = ("run.bat", "run.sh", "surflol.exe")
#: never touched by the updater
PROTECTED = (".venv", "venv", "engine", "mtkkit.json", "mtkkit-backup", "logs")

Progress = Callable[[str], None]


class UpdateError(RuntimeError):
    pass


def _open(url: str, timeout: float = 60.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def local_version() -> str:
    from . import __version__

    return __version__


def parse_version(text: str) -> tuple:
    parts = re.findall(r"\d+", text)
    return tuple(int(p) for p in parts) if parts else (0,)


def fetch_remote_version(timeout: float = 20.0) -> str:
    """Read __version__ of the program on GitHub (main branch)."""
    errors = []
    # primary: raw file; fallback: GitHub contents API (works in more networks)
    try:
        with _open(RAW_INIT, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "replace")
    except Exception as exc:
        errors.append(str(exc))
        body = ""
    if not body:
        try:
            api = f"https://api.github.com/repos/{REPO}/contents/mtkkit/__init__.py?ref={BRANCH}"
            req = urllib.request.Request(api, headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/vnd.github+json",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                import base64
                import json

                data = json.load(resp)
                body = base64.b64decode(data["content"]).decode("utf-8", "replace")
        except Exception as exc:
            errors.append(str(exc))
    if not body:
        raise UpdateError("не удалось связаться с GitHub: " + "; ".join(errors))
    m = re.search(r'__version__\s*=\s*"([^"]+)"', body)
    if not m:
        raise UpdateError("не удалось определить версию на GitHub")
    return m.group(1)


def check_for_update() -> dict:
    """Return {"local", "remote", "available"}. Raises UpdateError offline."""
    local = local_version()
    remote = fetch_remote_version()
    return {
        "local": local,
        "remote": remote,
        "available": parse_version(remote) > parse_version(local),
    }


def _download_tarball(dest_dir: str, progress: Optional[Progress] = None) -> str:
    dest = os.path.join(dest_dir, "update.tar.gz")
    try:
        with _open(TARBALL_URL, timeout=120) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            got = 0
            with open(dest, "wb") as fh:
                while True:
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
                    if progress and total:
                        pct = got * 100 // total
                        if pct % 20 == 0:
                            progress(f"загрузка обновления: {pct}%")
    except Exception as exc:
        raise UpdateError(f"не удалось скачать обновление: {exc}") from exc
    return dest


def _find_extracted_root(tmp: str) -> str:
    """The tarball extracts to <repo>-<branch>/ — find and validate it."""
    for name in os.listdir(tmp):
        cand = os.path.join(tmp, name)
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "mtkkit", "gui.py")):
            return cand
    raise UpdateError("архив обновления повреждён (нет файлов программы)")


def _copy_tree_over(src_dir: str, dst_dir: str) -> int:
    """Copy src over dst recursively. Returns number of updated files."""
    count = 0
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        rel = os.path.relpath(root, src_dir)
        out_dir = dst_dir if rel == "." else os.path.join(dst_dir, rel)
        os.makedirs(out_dir, exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(root, name), os.path.join(out_dir, name))
            count += 1
    return count


def apply_update(on_line: Optional[Progress] = None) -> bool:
    """Download the latest version from GitHub and update program files.

    Returns True when files were updated. Raises UpdateError on failure.
    """
    def say(msg: str) -> None:
        (on_line or print)(msg)

    from .selfdelete import program_dir

    target = program_dir()
    if not os.path.isdir(os.path.join(target, "mtkkit")):
        raise UpdateError(f"не найдена папка программы: {target}")

    tmp = tempfile.mkdtemp(prefix="mtkkit-update-")
    try:
        say("Скачиваю обновление с GitHub ...")
        tarball = _download_tarball(tmp, progress=say)
        say("Распаковываю ...")
        with tarfile.open(tarball) as tf:
            tf.extractall(tmp)
        src = _find_extracted_root(tmp)

        say("Обновляю файлы программы ...")
        updated = 0
        pkg_src = os.path.join(src, "mtkkit")
        updated += _copy_tree_over(pkg_src, os.path.join(target, "mtkkit"))
        for name in PROGRAM_FILES:
            s = os.path.join(src, name)
            if os.path.isfile(s):
                d = os.path.join(target, name)
                deps_changed = (name == "requirements.txt" and os.path.isfile(d)
                                and open(d, "rb").read() != open(s, "rb").read())
                shutil.copy2(s, d)
                if deps_changed:
                    # состав зависимостей изменился - пусть при следующем
                    # запуске они переустановятся (быстрый запуск отключится)
                    marker = os.path.join(target, ".setup-done")
                    try:
                        os.remove(marker)
                    except OSError:
                        pass
                    say("  зависимости изменились - они обновятся при следующем запуске")
                updated += 1
        for name in LAUNCHERS:
            s = os.path.join(src, name)
            d = os.path.join(target, name)
            if not os.path.isfile(s):
                continue
            if not os.path.isfile(d):
                # new file - nothing can hold it, copy directly
                shutil.copy2(s, d)
                updated += 1
                say(f"  {name}: добавлен")
                continue
            same = open(d, "rb").read() == open(s, "rb").read()
            if not same:
                # a running cmd.exe/exe may hold the file - write .new instead
                shutil.copy2(s, d + ".new")
                say(f"  {name}: новая версия сохранена как {name}.new "
                    f"(применится при следующем запуске)")

        say(f"Обновлено файлов: {updated}")
        return updated > 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def auto_update(on_line: Optional[Progress] = None) -> bool:
    """Check and update quietly if a newer version exists. Never raises.

    Returns True when an update was applied. Safe to call on every launch:
    any failure (offline, etc.) simply means 'no update'.
    """
    try:
        info = check_for_update()
        if not info["available"]:
            return False
        if on_line:
            on_line(f"Найдена новая версия {info['remote']} "
                    f"(у вас {info['local']}) — обновляю ...")
        apply_update(on_line=on_line)
        if on_line:
            on_line("Обновление установлено!")
        return True
    except Exception:
        return False


def restart_program() -> None:
    """Start a fresh GUI instance (used right after an update)."""
    import subprocess

    from .selfdelete import program_dir

    subprocess.Popen([sys.executable, "-m", "mtkkit", "gui"],
                     cwd=program_dir())

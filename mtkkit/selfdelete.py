"""Safe self-removal of the surflol (mtkkit) program folder.

Only the program folder itself is deleted (the one containing the mtkkit
package and run.bat / run.sh). The data folder (D:\\mtkkit with backups) is
never touched. When mtkkit is installed via pip, the user is told to use
`pip uninstall mtkkit` instead.

A running program cannot delete its own files directly, so a tiny detached
cleanup script is spawned first; the application must exit right after.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

MARKERS = ("mtkkit/gui.py", "run.bat", "run.sh")


def program_dir() -> str:
    """The folder the program was extracted to (parent of the package)."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def installed_via_pip() -> bool:
    return "site-packages" in os.path.abspath(__file__).replace("\\", "/")


def is_safe_program_dir(path: str) -> bool:
    """True only if `path` really looks like an extracted mtkkit folder."""
    if not path:
        return False
    d = os.path.realpath(path)
    home = os.path.realpath(os.path.expanduser("~"))
    # never allow drive roots, filesystem root or the home directory itself
    if d in ("/", "C:\\", "c:\\", home) or os.path.dirname(d) == d:
        return False
    if len(d) < 6:
        return False
    has_package = os.path.isfile(os.path.join(d, "mtkkit", "gui.py"))
    has_launcher = (os.path.isfile(os.path.join(d, "run.bat"))
                    or os.path.isfile(os.path.join(d, "run.sh")))
    return has_package and has_launcher


def _cleanup_script_windows(target: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".bat", prefix="mtkkit-cleanup-")
    os.close(fd)
    with open(path, "w", encoding="cp866") as fh:
        fh.write("@echo off\r\n")
        fh.write("timeout /t 2 /nobreak >nul\r\n")
        fh.write(f'rmdir /s /q "{target}"\r\n')
        fh.write('del "%~f0"\r\n')
    return path


def _cleanup_script_posix(target: str) -> str:
    fd, path = tempfile.mkstemp(suffix=".sh", prefix="mtkkit-cleanup-")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n")
        fh.write("sleep 2\n")
        fh.write(f"rm -rf '{target}'\n")
        fh.write('rm -- "$0"\n')
    os.chmod(path, 0o700)
    return path


def schedule_delete(target: str) -> str:
    """Spawn a detached cleanup script that removes `target` after exit.

    Returns the path of the cleanup script. The caller must terminate the
    application immediately afterwards.
    """
    target = os.path.realpath(target)
    if not is_safe_program_dir(target):
        raise ValueError(f"отказ: {target!r} не похоже на папку программы mtkkit")

    if sys.platform == "win32":
        script = _cleanup_script_windows(target)
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | \
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        subprocess.Popen(["cmd", "/c", script], creationflags=flags,
                         close_fds=True)
    else:
        script = _cleanup_script_posix(target)
        subprocess.Popen(["/bin/sh", script], start_new_session=True,
                         close_fds=True)
    return script


def uninstall(on_line=None) -> int:
    """Interactive uninstall used by the CLI command. Returns exit code."""
    def say(msg):
        (on_line or print)(msg)

    if installed_via_pip():
        say("mtkkit установлен через pip. Удалите командой:")
        say(f"  {sys.executable} -m pip uninstall mtkkit")
        return 1

    target = program_dir()
    if not is_safe_program_dir(target):
        say(f"Не могу удалить {target!r}: папка не похожа на программу mtkkit.")
        say("Удалите её вручную, если уверены.")
        return 2

    say(f"Будет удалена папка программы: {target}")
    say("Папка данных с бэкапами (например D:\\mtkkit) НЕ тронется.")
    try:
        answer = input("Удалить программу? [введите YES]: ").strip()
    except EOFError:
        answer = ""
    if answer != "YES":
        say("Отменено.")
        return 1
    try:
        script = schedule_delete(target)
    except (OSError, ValueError) as exc:
        say(f"Не удалось удалить: {exc}")
        return 2
    say(f"Удаление запущено (скрипт {script}). Программа сейчас закроется.")
    return 0

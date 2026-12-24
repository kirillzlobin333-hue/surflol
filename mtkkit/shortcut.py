# -*- coding: utf-8 -*-
"""Создание ярлыка surflol на рабочем столе Windows.

Ярлык создаётся через PowerShell (WScript.Shell), потому что только так
можно узнать НАСТОЯЩИЙ путь рабочего стола — включая случай, когда он
перенесён в OneDrive. Иконкой ярлыка становится сам surflol.exe,
в который вшит котёнок.
"""

from __future__ import annotations

import os
import subprocess
import sys


def shortcut_target(program_dir: str) -> str:
    """Файл, на который будет указывать ярлык."""
    if sys.platform.startswith("win"):
        return os.path.join(program_dir, "surflol.exe")
    return os.path.join(program_dir, "run.sh")


def create_desktop_shortcut(program_dir: str) -> str:
    """Создать ярлык surflol на рабочем столе. Возвращает путь ярлыка."""
    if not sys.platform.startswith("win"):
        raise OSError("Ярлык на рабочем столе создаётся только в Windows")
    target = shortcut_target(program_dir)
    # Внимание: PowerShell не использует обратный слеш для экранирования,
    # поэтому пути в одинарных кавычках подставляются как есть.
    ps = (
        "$desktop=[Environment]::GetFolderPath('Desktop');"
        "$lnk=$desktop+'\\surflol.lnk';"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($lnk);"
        f"$s.TargetPath='{target}';"
        f"$s.WorkingDirectory='{program_dir}';"
        f"$s.IconLocation='{target},0';"
        "$s.Description='surflol - разблокировка и рут телефонов MediaTek';"
        "$s.Save();"
        "Write-Output $lnk"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True, text=True, timeout=60,
    )
    if out.returncode != 0 or not out.stdout.strip():
        raise OSError(out.stderr.strip() or "PowerShell не смог создать ярлык")
    return out.stdout.strip().splitlines()[-1]

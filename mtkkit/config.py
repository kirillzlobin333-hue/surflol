"""User settings: where mtkkit keeps backups and downloads.

Windows default: D:\\mtkkit when a D: drive exists (keeps the system C:
drive clean), otherwise <user home>\\mtkkit. Everywhere else: ~/mtkkit.
The choice can be changed in the GUI ("Выбрать папку") and is stored in
mtkkit.json next to the project.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Callable, Optional

CONFIG_NAME = "mtkkit.json"

_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), CONFIG_NAME
)


def _default_workdir(platform: str = sys.platform,
                     exists: Callable[[str], bool] = os.path.exists,
                     home: Optional[str] = None) -> str:
    home = home or os.path.expanduser("~")
    if platform == "win32":
        if exists("D:\\"):
            return "D:\\mtkkit"
        return os.path.join(home, "mtkkit")
    return os.path.join(home, "mtkkit")


def load(path: Optional[str] = None) -> dict:
    path = path or _CONFIG_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def save(cfg: dict, path: Optional[str] = None) -> None:
    path = path or _CONFIG_PATH
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)


def workdir(cfg_path: Optional[str] = None) -> str:
    """Current data folder (backups, dumps, pulled images); created on demand."""
    cfg = load(cfg_path)
    path = cfg.get("workdir") or _default_workdir()
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"не удалось создать папку для данных {path!r}: {exc}. "
            f"Выберите другую папку в GUI или флагом --workdir"
        ) from exc
    return path


def get_option(key: str, default=None, cfg_path: Optional[str] = None):
    """Read an arbitrary user option (e.g. the saved window geometry)."""
    return load(cfg_path).get(key, default)


def set_option(key: str, value, cfg_path: Optional[str] = None) -> None:
    """Persist an arbitrary user option."""
    cfg_path = cfg_path or _CONFIG_PATH
    cfg = load(cfg_path)
    cfg[key] = value
    save(cfg, cfg_path)


def set_workdir(path: str, cfg_path: Optional[str] = None) -> None:
    """Persist a new data folder and create it."""
    cfg_path = cfg_path or _CONFIG_PATH
    if not path:
        raise ValueError("путь не указан")
    cfg = load(cfg_path)
    cfg["workdir"] = os.path.abspath(path)
    save(cfg, cfg_path)
    os.makedirs(cfg["workdir"], exist_ok=True)

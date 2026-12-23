"""Built-in downloads: the program fetches everything itself.

Currently: the latest Magisk APK (from the official GitHub releases) straight
into the mtkkit data folder, so backups, the engine and Magisk all live in
one place. No browser needed.
"""

from __future__ import annotations

import glob
import json
import os
import urllib.request
from typing import Callable, Optional, Tuple

from . import config

MAGISK_API = "https://api.github.com/repos/topjohnwu/Magisk/releases/latest"
USER_AGENT = "mtkkit/0.2"


class DownloadError(RuntimeError):
    pass


def _open(url: str, timeout: float = 60.0):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def latest_magisk_asset(timeout: float = 30.0) -> Tuple[str, str, str]:
    """Return (version_tag, download_url, filename) of the newest Magisk APK."""
    try:
        with _open(MAGISK_API, timeout=timeout) as resp:
            data = json.load(resp)
    except Exception as exc:
        raise DownloadError(f"не удалось получить список релизов Magisk: {exc}") from exc

    tag = data.get("tag_name") or "?"
    assets = data.get("assets", [])
    # the release ships both a debug build and the real Magisk-<ver>.apk;
    # always prefer the latter
    for asset in assets:
        name = asset.get("name", "")
        if name.lower().startswith("magisk") and name.lower().endswith(".apk"):
            return tag, asset["browser_download_url"], name
    for asset in assets:
        name = asset.get("name", "")
        if name.lower().endswith(".apk"):
            return tag, asset["browser_download_url"], name
    raise DownloadError("в последнем релизе Magisk не найден APK-файл")


def download(url: str, dest: str,
             progress: Optional[Callable[[int, int], None]] = None,
             timeout: float = 120.0) -> str:
    """Download `url` to `dest`; `progress(received, total)` is called along the way."""
    try:
        with _open(url, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            got = 0
            with open(dest, "wb") as fh:
                while True:
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
                    if progress:
                        progress(got, total)
    except Exception as exc:
        try:
            os.unlink(dest)
        except OSError:
            pass
        raise DownloadError(f"загрузка не удалась ({url}): {exc}") from exc
    return dest


def find_magisk_apk(dest_dir: Optional[str] = None) -> Optional[str]:
    """Path to an already downloaded Magisk APK in the data folder, if any."""
    try:
        base = dest_dir or config.workdir()
    except RuntimeError:
        return None
    found = sorted(glob.glob(os.path.join(base, "Magisk*.apk")))
    return found[-1] if found else None


def download_magisk(dest_dir: Optional[str] = None,
                    progress: Optional[Callable[[int, int], None]] = None,
                    force: bool = False) -> str:
    """Download the latest Magisk APK into the data folder. Returns its path.

    Skips the download when an APK is already there (unless force=True).
    """
    existing = None if force else find_magisk_apk(dest_dir)
    if existing:
        return existing

    try:
        base = dest_dir or config.workdir()
    except RuntimeError as exc:
        raise DownloadError(str(exc)) from exc

    tag, url, name = latest_magisk_asset()
    dest = os.path.join(base, name)
    download(url, dest, progress=progress)
    return dest

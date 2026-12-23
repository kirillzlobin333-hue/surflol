"""Fully automatic Magisk patching over adb — no tapping in the Magisk app.

Uses only official Magisk components taken from the official Magisk APK
(which mtkkit already downloads from the official GitHub releases):
boot_patch.sh, util_functions.sh and the magisk binaries are pushed to
/data/local/tmp on the phone and executed there via `adb shell`
(root is NOT required). The Magisk app normally does exactly this.

If anything fails, the caller falls back to the guided Magisk-app flow.
"""

from __future__ import annotations

import logging
import os
import zipfile
from datetime import datetime
from typing import Callable, Optional

log = logging.getLogger("mtkkit.magiskpatch")

REMOTE_DIR = "/data/local/tmp/mtkpatch"

Progress = Callable[[str], None]

# ABI reported by the phone -> lib directory inside the Magisk APK
ABI_TO_LIBDIR = {
    "arm64-v8a": "arm64-v8a",
    "arm64": "arm64-v8a",
    "armeabi-v7a": "armeabi-v7a",
    "armeabi": "armeabi-v7a",
    "x86_64": "x86_64",
    "x86": "x86",
}


class PatchError(RuntimeError):
    pass


def detect_abi(adb) -> str:
    """Return the APK lib dir name for the connected phone."""
    abi = ""
    try:
        abi = adb.getprop("ro.product.cpu.abi").strip()
    except Exception:
        pass
    libdir = ABI_TO_LIBDIR.get(abi)
    if not libdir:
        try:
            abilist = adb.getprop("ro.product.cpu.abilist").strip()
        except Exception:
            abilist = ""
        for cand in abilist.split(","):
            if cand.strip() in ABI_TO_LIBDIR:
                libdir = ABI_TO_LIBDIR[cand.strip()]
                break
    if not libdir:
        raise PatchError(f"не удалось определить архитектуру телефона (abi={abi!r})")
    return libdir


def _extract(apk: str, dest: str, libdir: str) -> list[str]:
    """Extract official patch files from the Magisk APK with proper names."""
    # (member inside APK, name in the working dir, required)
    wanted = [
        ("assets/boot_patch.sh", "boot_patch.sh", True),
        ("assets/util_functions.sh", "util_functions.sh", True),
        ("assets/stub.apk", "stub.apk", False),
        (f"lib/{libdir}/libmagiskboot.so", "magiskboot", True),
        (f"lib/{libdir}/libmagiskinit.so", "magiskinit", True),
        (f"lib/{libdir}/libmagisk64.so", "magisk64", False),
        (f"lib/{libdir}/libmagisk32.so", "magisk32", False),
        (f"lib/{libdir}/libinit-ld.so", "init-ld", False),
    ]
    extracted = []
    with zipfile.ZipFile(apk) as zf:
        names = set(zf.namelist())
        for member, out_name, required in wanted:
            if member not in names:
                if required:
                    raise PatchError(f"в Magisk APK нет файла {member} "
                                     f"(неподходящая версия APK?)")
                continue
            with zf.open(member) as src, open(os.path.join(dest, out_name), "wb") as out:
                out.write(src.read())
            extracted.append(out_name)

    # boot_patch.sh expects a single binary named 'magisk'
    # 64-bit phones use magisk64, 32-bit use magisk32
    have = set(extracted)
    magisk_src = None
    if "magisk64" in have and libdir in ("arm64-v8a", "x86_64"):
        magisk_src = "magisk64"
    elif "magisk32" in have:
        magisk_src = "magisk32"
    elif "magisk64" in have:
        magisk_src = "magisk64"
    if magisk_src is None:
        raise PatchError("в Magisk APK нет бинарника magisk")
    with open(os.path.join(dest, magisk_src), "rb") as src, \
            open(os.path.join(dest, "magisk"), "wb") as out:
        out.write(src.read())
    extracted.append("magisk")
    return extracted


def patch_on_phone(adb, boot_img: str, apk: str, workdir: str,
                   on_line: Optional[Progress] = None) -> str:
    """Patch boot/init_boot image entirely via adb. Returns local patched path.

    Raises PatchError on any failure so callers can fall back to the guided
    Magisk-app flow.
    """
    def say(msg: str) -> None:
        if on_line:
            on_line(msg)
        else:
            print(msg)

    if not os.path.isfile(boot_img):
        raise PatchError(f"нет файла образа: {boot_img}")
    if not os.path.isfile(apk):
        raise PatchError(f"нет Magisk APK: {apk}")

    say("Определяю архитектуру телефона ...")
    libdir = detect_abi(adb)
    say(f"Архитектура: {libdir}")

    staging = os.path.join(workdir, "magisk-patch-files")
    os.makedirs(staging, exist_ok=True)
    try:
        files = _extract(apk, staging, libdir)
        say(f"Извлёк из официального Magisk APK: {', '.join(files)}")

        say("Загружаю файлы на телефон ...")
        adb.run("shell", "rm", "-rf", REMOTE_DIR)
        adb.run("shell", "mkdir", "-p", REMOTE_DIR)
        for name in files:
            adb.push(os.path.join(staging, name), f"{REMOTE_DIR}/{name}")
        adb.push(boot_img, f"{REMOTE_DIR}/boot.img")

        say("Патчу образ на телефоне (официальный скрипт Magisk) ...")
        script = (f"cd {REMOTE_DIR} && "
                  "KEEPVERITY=false KEEPFORCEENCRYPT=false PATCHVBMETAFLAG=false "
                  "sh boot_patch.sh boot.img 2>&1")
        res = adb.run("shell", "sh", "-c", script, timeout=300)
        output = (res.stdout or "") + (res.stderr or "")
        for line in output.splitlines():
            if line.strip():
                say(f"  {line.strip()}")
        if "Unable to patch" in output or "abort" in output.lower():
            raise PatchError("скрипт Magisk сообщил об ошибке (см. журнал)")

        listing = adb.shell("sh", "-c", f"ls {REMOTE_DIR}")
        if "new-boot.img" not in listing:
            raise PatchError("пропатченный образ не создан (нет new-boot.img)")

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        local = os.path.join(workdir, f"boot-magisk-patched-{stamp}.img")
        say("Забираю пропатченный образ ...")
        adb.pull(f"{REMOTE_DIR}/new-boot.img", local)
        if not os.path.isfile(local) or os.path.getsize(local) < 1024 * 1024:
            raise PatchError("пропатченный образ подозрительно мал или не скачался")

        say("Убираю временные файлы с телефона ...")
        try:
            adb.run("shell", "rm", "-rf", REMOTE_DIR)
        except Exception:
            pass
        say(f"Готово! Пропатченный образ: {local}")
        return local
    except PatchError:
        raise
    except Exception as exc:
        raise PatchError(f"патч через adb не удался: {exc}") from exc

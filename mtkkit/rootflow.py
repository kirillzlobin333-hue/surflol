"""Workflows: bootloader unlock, rooting and device monitoring."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from datetime import datetime
from typing import Optional

from .fastboot import Fastboot, FastbootError

log = logging.getLogger("mtkkit.rootflow")

UNLOCK_WIPE_WARNING = """\
===============================================================
  WARNING: bootloader unlock WIPES ALL USER DATA on the device
  (factory reset). The device will also show an "unlocked
  bootloader" warning at boot and some apps (banking, DRM) may
  refuse to work. Warranty may be void. Continue only if this
  is YOUR device.
==============================================================="""


def _confirm(question: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        answer = input(f"{question} [type YES to continue]: ").strip()
    except EOFError:
        return False
    return answer == "YES"


def _load_image(path: str) -> bytes:
    if not os.path.isfile(path):
        raise FileNotFoundError(f"image not found: {path}")
    with open(path, "rb") as fh:
        data = fh.read()
    if not data:
        raise ValueError(f"image is empty: {path}")
    return data


def _progress_printer(label: str):
    last = [-1]

    def cb(sent: int, total: int) -> None:
        pct = int(sent * 100 / total) if total else 100
        if pct != last[0] and pct % 5 == 0:
            print(f"\r  {label}: {pct:3d}% ({sent}/{total} bytes)", end="", flush=True)
            last[0] = pct
        if sent >= total:
            print()

    return cb


# ---------------------------------------------------------------------------
# Unlock
# ---------------------------------------------------------------------------

#: (command, note) tried in order until one is accepted
UNLOCK_COMMANDS = [
    ("flashing unlock", "standard fastboot unlock (AOSP)"),
    ("flashing unlock_critical", "unlock critical partitions"),
    ("oem unlock", "legacy oem unlock"),
    ("flashing unlock_go", "old moto-style unlock"),
]


def cmd_unlock(fb: Fastboot, assume_yes: bool = False) -> int:
    print(UNLOCK_WIPE_WARNING)
    state = (fb.getvar("unlocked") or "?").strip()
    print(f"Current unlock state: {state}")
    if state.lower() == "yes":
        print("Bootloader is already unlocked — nothing to do.")
        return 0
    if not _confirm("Proceed with bootloader unlock?", assume_yes):
        print("Aborted.")
        return 1

    errors = []
    for cmd, note in UNLOCK_COMMANDS:
        print(f"Trying: {cmd} ({note})")
        try:
            fb.raw(cmd, timeout_ms=180000)
        except FastbootError as exc:
            errors.append(f"{cmd}: {exc}")
            continue
        print(f"  accepted: {cmd}")
        time.sleep(1.0)
        new_state = (fb.getvar("unlocked") or "?").strip()
        print(f"Unlock state now: {new_state}")
        if new_state.lower() in ("yes", "true", "1"):
            print("Bootloader unlocked.")
            return 0
        print("  device accepted the command but state did not change yet;")
        print("  if the phone shows a confirmation screen, accept it on-device")
        print("  and re-run 'mtkkit unlock' to verify.")
        return 0

    print("All unlock commands were rejected:")
    for line in errors:
        print(f"  {line}")
    print()
    print("This usually means the OEM gates unlock (Xiaomi/Infinix/Tecno/Huawei")
    print("token flow etc). Options:")
    print("  * use the manufacturer unlock procedure")
    print("  * if you have mtkclient installed, try:  mtkkit deep -- da seccfg unlock")
    return 2


# ---------------------------------------------------------------------------
# Flash helper
# ---------------------------------------------------------------------------


def cmd_flash(fb: Fastboot, partition: str, image: str, slot: str = "",
              both_slots: bool = False, assume_yes: bool = False) -> int:
    data = _load_image(image)
    suffix = fb.slot_suffix() if fb.is_ab() else ""

    targets = []
    if both_slots and suffix:
        targets = [partition + "_a", partition + "_b"]
    elif slot:
        targets = [f"{partition}_{slot}"]
    elif suffix and fb.getvar(f"partition-type:{partition}{suffix}"):
        targets = [partition + suffix]
    elif fb.getvar(f"partition-type:{partition}"):
        targets = [partition]
    else:
        # last resort: try the bare name
        targets = [partition]

    print(f"Image: {image} ({len(data)} bytes)")
    for t in targets:
        ptype = fb.getvar(f"partition-type:{t}") or "?"
        size = fb.getvar(f"partition-size:{t}") or "?"
        print(f"Target: {t} (type {ptype}, size {size})")

    if not _confirm(f"Flash {', '.join(targets)}?", assume_yes):
        print("Aborted.")
        return 1

    for t in targets:
        print(f"Flashing {t} ...")
        fb.flash(t, data, progress=_progress_printer(t))
    print("Done.")
    return 0


# ---------------------------------------------------------------------------
# Root
# ---------------------------------------------------------------------------

ROOT_GUIDE = """\
Rooting flow (Magisk):

  1. Unlock the bootloader first:   mtkkit unlock
  2. Install the Magisk app on the device (github.com/topjohnwu/Magisk).
  3. Copy the stock boot image to the phone:
        adb push {boot} /sdcard/Download/boot.img
  4. In Magisk: Install -> Select and patch a file -> pick boot.img
  5. Pull the patched image back:
        adb pull /sdcard/Download/magisk_patched-XXXXX_XXXXX.img {patched}
  6. Finish the job:
        mtkkit root --boot {boot} --patched {patched}
"""


def cmd_root(fb: Fastboot, boot_img: str, patched_img: Optional[str] = None,
             vbmeta: str = "skip", both_slots: bool = False,
             no_reboot: bool = False, workdir: str = "mtkkit-backup",
             assume_yes: bool = False) -> int:
    state = (fb.getvar("unlocked") or "?").strip()
    print(f"Bootloader unlock state: {state}")
    if state.lower() not in ("yes", "true", "1"):
        print("Bootloader is locked — unlock it first (mtkkit unlock).")
        return 2

    stock = _load_image(boot_img)
    suffix = fb.slot_suffix()
    os.makedirs(workdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    # keep a copy of everything we flash
    stock_copy = os.path.join(workdir, f"boot-stock-{stamp}.img")
    shutil.copyfile(boot_img, stock_copy)
    print(f"Saved stock boot copy: {stock_copy}")

    if not patched_img:
        patched_name = os.path.join(workdir, f"boot-magisk-patched-{stamp}.img")
        print(ROOT_GUIDE.format(boot=boot_img, patched=patched_name))
        return 0

    patched = _load_image(patched_img)
    if len(patched) > len(stock) * 4 + 1024 * 1024:
        print("WARNING: patched image is much larger than stock — check the file.")

    targets = [f"boot{suffix}"] if suffix else ["boot"]
    if both_slots and suffix:
        targets = ["boot_a", "boot_b"]

    print("\nPlan:")
    for t in targets:
        print(f"  flash {t}  <- {patched_img} ({len(patched)} bytes)")
    if vbmeta == "disable":
        print("  flash vbmeta  <- 256 zero bytes (verification disabled)")
    elif vbmeta not in ("skip", ""):
        print(f"  flash vbmeta  <- {vbmeta}")

    if not _confirm("Proceed?", assume_yes):
        print("Aborted.")
        return 1

    for t in targets:
        part = t if fb.getvar(f"partition-type:{t}") else t.replace(suffix, "")
        print(f"Flashing {part} ...")
        fb.flash(part, patched, progress=_progress_printer(part))

    if vbmeta == "disable":
        vbmeta_part = "vbmeta" + (suffix if fb.getvar(f"partition-type:vbmeta{suffix}") else "")
        if fb.getvar(f"partition-type:{vbmeta_part}"):
            # Host-side --disable-verity flags just produce a vbmeta with
            # verification disabled; flashing a zeroed header does the same
            # on stock fastboot builds that lack the flag.
            print(f"Disabling verity: writing zeroed header to {vbmeta_part} ...")
            fb.flash(vbmeta_part, b"\x00" * 256)
        else:
            print("No vbmeta partition found — skipping.")
    elif vbmeta not in ("skip", ""):
        vbmeta_part = "vbmeta" + (suffix if fb.getvar(f"partition-type:vbmeta{suffix}") else "")
        data = _load_image(vbmeta)
        if fb.getvar(f"partition-type:{vbmeta_part}"):
            fb.flash(vbmeta_part, data)

    if suffix:
        cur = fb.getvar("current-slot") or "a"
        fb.set_active(cur)
        print(f"Kept active slot: {cur}")

    print("\nDone. Next steps:")
    print("  * reboot:            mtkkit reboot")
    print("  * install Magisk APK on the device")
    print("  * if the device loops at boot logo, flash the stock copy back:")
    print(f"        mtkkit flash boot {stock_copy}")
    if not no_reboot:
        print("\nRebooting to system ...")
        fb.reboot()
    return 0


# ---------------------------------------------------------------------------
# Monitor
# ---------------------------------------------------------------------------

def _adb_state() -> Optional[str]:
    adb = shutil.which("adb")
    if not adb:
        return None
    try:
        out = subprocess.run([adb, "devices"], capture_output=True, text=True,
                             timeout=3).stdout
    except Exception:
        return None
    lines = [l.split()[0] for l in out.splitlines()[1:] if l.strip() and "device" in l]
    return lines[0] if lines else None


def monitor(poll_s: float = 1.0, timeout_s: Optional[float] = None,
            quiet: bool = False) -> int:
    """Watch the USB bus and report devices appearing in MTK/fastboot/adb modes."""
    from . import transport as T

    print("Watching for devices (Ctrl+C to stop) ...")
    seen: dict[str, str] = {}
    deadline = time.monotonic() + timeout_s if timeout_s else None
    try:
        while True:
            if deadline and time.monotonic() > deadline:
                break
            current: dict[str, str] = {}
            for cand in T.scan():
                current[cand.describe()] = cand.mode
            adb = _adb_state()
            if adb:
                current[f"[adb] {adb}"] = "adb"

            for key, mode in current.items():
                if key not in seen:
                    print(f"+ {key}")
                    if not quiet and mode in ("brom", "preloader"):
                        _try_quick_info(key)
            for key in seen:
                if key not in current:
                    print(f"- {key}")
            seen = current
            time.sleep(poll_s)
    except KeyboardInterrupt:
        print()
    return 0


def _try_quick_info(key: str) -> None:
    """Best-effort chip identification right after connect (short timeout)."""
    from .preloader import PreloaderError, open_session

    try:
        session = open_session(timeout_s=8.0)
        with session:
            info = session.identify()
            print(f"    {info.soc}, hwver {info.hwver:#x}, swver {info.swver:#x}")
    except (PreloaderError, OSError) as exc:
        print(f"    (identification skipped: {exc})")

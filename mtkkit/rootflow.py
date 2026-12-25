"""Workflows: bootloader unlock, rooting and device monitoring."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from datetime import datetime
from typing import Callable, Optional

from . import config
from .fastboot import Fastboot, FastbootError

log = logging.getLogger("mtkkit.rootflow")

LineSink = Callable[[str], None]


def _say(msg: str, on_line: Optional[LineSink] = None) -> None:
    if on_line:
        on_line(msg)
    else:
        print(msg)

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


def cmd_unlock(fb: Optional[Fastboot], assume_yes: bool = False,
               via_brom: bool = False, on_line: Optional[LineSink] = None) -> int:
    if via_brom:
        return cmd_unlock_brom(assume_yes=assume_yes, on_line=on_line)
    if fb is None:
        print("no fastboot device — use --via-brom or reboot to bootloader")
        return 2
    _say(UNLOCK_WIPE_WARNING, on_line)
    state = (fb.getvar("unlocked") or "?").strip()
    _say(f"Current unlock state: {state}", on_line)
    if state.lower() == "yes":
        _say("Bootloader is already unlocked — nothing to do.", on_line)
        return 0
    if not _confirm("Proceed with bootloader unlock?", assume_yes):
        _say("Aborted.", on_line)
        return 1

    errors = []
    for cmd, note in UNLOCK_COMMANDS:
        _say(f"Trying: {cmd} ({note})", on_line)
        try:
            fb.raw(cmd, timeout_ms=180000)
        except FastbootError as exc:
            errors.append(f"{cmd}: {exc}")
            continue
        _say(f"  accepted: {cmd}", on_line)
        time.sleep(1.0)
        new_state = (fb.getvar("unlocked") or "?").strip()
        _say(f"Unlock state now: {new_state}", on_line)
        if new_state.lower() in ("yes", "true", "1"):
            print("Bootloader unlocked.")
            return 0
        _say("  device accepted the command but state did not change yet;", on_line)
        _say("  if the phone shows a confirmation screen, accept it on-device", on_line)
        _say("  and re-run 'mtkkit unlock' to verify.", on_line)
        return 0

    _say("All unlock commands were rejected:", on_line)
    for line in errors:
        _say(f"  {line}", on_line)
    _say("", on_line)
    _say("This usually means the OEM gates unlock (Xiaomi/Infinix/Tecno/Huawei", on_line)
    _say("token flow etc). Options:", on_line)
    _say("  * use the manufacturer unlock procedure", on_line)
    _say("  * unlock via the BROM engine:  mtkkit unlock --via-brom", on_line)
    return 2


def save_state(workdir: str, **kw) -> None:
    import json

    path = os.path.join(workdir, "mtkkit-state.json")
    state = load_state(workdir)
    state.update(kw)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def load_state(workdir: str) -> dict:
    import json

    path = os.path.join(workdir, "mtkkit-state.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


# ---------------------------------------------------------------------------
# BROM engine flows (mtkclient: da seccfg unlock / vbmeta / w-boot ...)
# ---------------------------------------------------------------------------

BROM_WIPE_PARTITIONS = "userdata,metadata,md_udc,cache"


def cmd_unlock_brom(assume_yes: bool = False, on_line: Optional[LineSink] = None) -> int:
    """Unlock the bootloader through the mtkclient BROM/DA engine."""
    from .engine import EngineError, require_engine

    engine = require_engine()
    _say(UNLOCK_WIPE_WARNING, on_line)
    _say("Схема (движок mtkclient):", on_line)
    _say("  1. da seccfg unlock        — разблокировка загрузчика", on_line)
    _say(f"  2. e {BROM_WIPE_PARTITIONS}  — стирание данных", on_line)
    _say("  3. da vbmeta 3             — отключение verity/verification", on_line)
    _say("  4. reset                   — перезагрузка", on_line)
    if not _confirm("Proceed with BROM unlock?", assume_yes):
        _say("Aborted.", on_line)
        return 1

    try:
        _say(">> mtk da seccfg unlock", on_line)
        if engine.seccfg("unlock", on_line=on_line) != 0:
            _say("seccfg unlock failed — возможно, включён SLA/DAA (нужен auth-файл).", on_line)
            return 2
        _say(f">> mtk e {BROM_WIPE_PARTITIONS}", on_line)
        engine.erase(BROM_WIPE_PARTITIONS, on_line=on_line)
        _say(">> mtk da vbmeta 3", on_line)
        engine.vbmeta_disable(on_line=on_line)
        _say(">> mtk reset", on_line)
        engine.reset(on_line=on_line)
    except EngineError as exc:
        _say(f"error: {exc}", on_line)
        return 1

    _say("Готово: загрузчик разблокирован, телефон перезагружается.", on_line)
    _say("Отключите USB-кабель и дайте ему загрузиться.", on_line)
    return 0


def brom_dump_boot(workdir: Optional[str] = None,
                   on_line: Optional[LineSink] = None) -> str:
    """Dump stock boot (+ vbmeta) via the engine. Returns the boot image path."""
    from .engine import require_engine

    engine = require_engine()
    workdir = workdir or config.workdir()
    os.makedirs(workdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    boot_path = os.path.join(workdir, f"boot-stock-{stamp}.img")
    vbmeta_path = os.path.join(workdir, f"vbmeta-stock-{stamp}.img")

    _say(">> mtk r boot " + boot_path, on_line)
    if engine.read_partition("boot", boot_path, on_line=on_line) != 0:
        raise RuntimeError("не удалось прочитать раздел boot (телефон в BROM?)")
    _say(">> mtk r vbmeta " + vbmeta_path, on_line)
    if engine.read_partition("vbmeta", vbmeta_path, on_line=on_line) != 0:
        _say("(vbmeta не прочитался — не страшно, продолжаем)", on_line)
    _say(f"Сохранено: {boot_path}", on_line)
    return boot_path


def brom_dump_both(workdir: Optional[str] = None,
                   on_line: Optional[LineSink] = None) -> dict:
    """Dump boot AND init_boot (newer devices patch init_boot instead of boot).

    Returns {"boot": path|None, "init_boot": path|None}.
    """
    from .engine import require_engine

    engine = require_engine()
    workdir = workdir or config.workdir()
    os.makedirs(workdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = {"boot": None, "init_boot": None}

    for part in ("boot", "init_boot"):
        path = os.path.join(workdir, f"{part}-stock-{stamp}.img")
        _say(f">> mtk r {part} {path}", on_line)
        if engine.read_partition(part, path, on_line=on_line) == 0 \
                and os.path.isfile(path) and os.path.getsize(path) > 0:
            out[part] = path
            _say(f"Сохранено: {path}", on_line)
        else:
            _say(f"(раздела {part} нет или не прочитался — пропускаем)", on_line)

    if not out["boot"] and not out["init_boot"]:
        raise RuntimeError("не удалось прочитать ни boot, ни init_boot "
                           "(телефон в BROM?)")
    return out


def device_uses_init_boot(adb) -> bool:
    """True if the booted device has an init_boot partition (Android 13+)."""
    try:
        listing = adb.shell("sh", "-c", "ls /dev/block/by-name/ 2>/dev/null || ls /dev/block/bootdevice/by-name/ 2>/dev/null")
    except Exception:
        return False
    return "init_boot" in listing


def adb_patch_phase(boot_img: Optional[str], workdir: Optional[str] = None,
                    on_line: Optional[LineSink] = None,
                    init_boot_img: Optional[str] = None) -> str:
    """Patch the boot image with Magisk and pull the patched result.

    First tries FULLY AUTOMATIC patching over adb (official Magisk tools run
    on the phone in /data/local/tmp — nothing to tap). If that fails, falls
    back to the guided Magisk-app flow. Returns the local patched image path.
    """
    from .adb import AdbError, try_adb
    from .downloader import DownloadError, download_magisk, find_magisk_apk
    from . import magiskpatch

    adb = try_adb()
    if adb is None:
        raise RuntimeError("adb не найден — установите platform-tools")
    if not adb.is_ready():
        raise RuntimeError(f"adb-устройство не готово (state: {adb.state()})")

    workdir = workdir or config.workdir()

    # newer devices (Android 13+) need init_boot patched instead of boot
    use_init = False
    if init_boot_img and os.path.isfile(init_boot_img):
        use_init = device_uses_init_boot(adb)
    target_img = init_boot_img if use_init else boot_img
    partition = "init_boot" if use_init else "boot"
    if not target_img or not os.path.isfile(target_img):
        raise RuntimeError("нет дамп-образа для патча")
    _say(f"Раздел для патча: {partition}", on_line)
    save_state(workdir, patch_partition=partition, stock_image=target_img)

    # --- attempt 1: fully automatic patch over adb ---
    try:
        apk = find_magisk_apk(workdir)
        if apk is None:
            _say("Качаю Magisk APK для автоматического патча ...", on_line)
            apk = download_magisk(dest_dir=workdir)
        _say("Пробую полностью автоматический патч (без нажатий на телефоне) ...", on_line)
        patched = magiskpatch.patch_on_phone(adb, target_img, apk, workdir,
                                             on_line=on_line)
        save_state(workdir, patched_image=patched)
        return patched
    except (magiskpatch.PatchError, DownloadError, AdbError) as exc:
        _say(f"Автоматический патч не получился ({exc}).", on_line)
        _say("Перехожу к патчу через приложение Magisk на телефоне.", on_line)

    # --- attempt 2: guided flow with the Magisk app on the phone ---
    remote = f"/sdcard/Download/{partition}.img"
    _say(f">> adb push {target_img} {remote}", on_line)
    adb.push(target_img, remote)

    apk = find_magisk_apk(workdir)
    _say("", on_line)
    _say("Теперь на телефоне (последний раз, потом всё автоматически):", on_line)
    if apk:
        _say(f"  1. Magisk уже скачан программой: {apk}", on_line)
        _say("     установите его (кнопка «Установить Magisk на телефон» "
             "или: mtkkit adb install <путь к apk>)", on_line)
    else:
        _say("  1. Скачайте Magisk кнопкой «Скачать Magisk APK» в программе", on_line)
    _say("  2. Magisk → «Установка» → «Выбрать и пропатчить файл»", on_line)
    _say(f"     → выберите /sdcard/Download/{partition}.img", on_line)
    _say("  3. Дождитесь появления magisk_patched-*.img в /sdcard/Download", on_line)

    patched_remote = None
    for _ in range(600):  # ждём до 10 минут
        time.sleep(2)
        try:
            listing = adb.shell("ls", "/sdcard/Download/")
        except AdbError:
            continue
        names = [n for n in listing.split() if n.startswith("magisk_patched")]
        if names:
            patched_remote = "/sdcard/Download/" + sorted(names)[-1]
            break

    if patched_remote is None:
        raise RuntimeError("magisk_patched-*.img так и не появился на телефоне")

    os.makedirs(workdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    local = os.path.join(workdir, f"boot-magisk-patched-{stamp}.img")
    _say(f">> adb pull {patched_remote} {local}", on_line)
    adb.pull(patched_remote, local)
    _say(f"Пропатченный образ получен: {local}", on_line)
    save_state(workdir, patched_image=local)
    return local


def adb_install_magisk(apk: Optional[str] = None,
                      on_line: Optional[LineSink] = None) -> str:
    """Install the downloaded Magisk APK onto the device over adb."""
    from .adb import try_adb
    from .downloader import download_magisk, find_magisk_apk

    adb = try_adb()
    if adb is None:
        raise RuntimeError("adb не найден — установите platform-tools")
    if not adb.is_ready():
        raise RuntimeError(f"adb-устройство не готово (state: {adb.state()})")

    path = apk or find_magisk_apk()
    if path is None:
        _say("Magisk ещё не скачан — качаю ...", on_line)
        path = download_magisk()
    _say(f">> adb install {path}", on_line)
    adb.install(path)
    _say("Magisk установлен на телефон.", on_line)
    return path


def brom_flash_patched(patched_img: str, on_line: Optional[LineSink] = None,
                      partition: str = "boot") -> int:
    """Flash the Magisk-patched boot/init_boot and disable verity."""
    from .engine import EngineError, require_engine

    engine = require_engine()
    try:
        _say(">> mtk da vbmeta 3", on_line)
        engine.vbmeta_disable(on_line=on_line)
        _say(f">> mtk w {partition} {patched_img}", on_line)
        if engine.write_partition(partition, patched_img, on_line=on_line) != 0:
            _say(f"запись {partition} не удалась", on_line)
            return 2
        _say(">> mtk reset", on_line)
        engine.reset(on_line=on_line)
    except EngineError as exc:
        _say(f"error: {exc}", on_line)
        return 1
    _say("Готово! Отключите кабель, телефон перезагружается с root.", on_line)
    return 0


def cmd_root_brom(workdir: Optional[str] = None, assume_yes: bool = False,
                  on_line: Optional[LineSink] = None) -> int:
    """Interactive BROM root wizard (dump → Magisk patch over adb → flash)."""
    _say("=== Root через BROM (mtkclient + Magisk) ===", on_line)
    _say("Шаг 1. Выключите телефон, подключите USB (BROM/preloader).", on_line)
    if not _confirm("Телефон подключён в BROM. Дампить boot?", assume_yes):
        return 1
    boot_img = brom_dump_boot(workdir, on_line=on_line)

    _say("", on_line)
    _say("Шаг 2. Включите телефон, дождитесь загрузки системы.", on_line)
    if not _confirm("Система загрузилась, adb доступен?", assume_yes):
        return 1
    patched = adb_patch_phase(boot_img, workdir, on_line=on_line)

    _say("", on_line)
    _say("Шаг 3. Выключите телефон снова и подключите его в BROM.", on_line)
    if not _confirm("Телефон снова в BROM. Прошить пропатченный boot?", assume_yes):
        return 1
    return brom_flash_patched(patched, on_line=on_line)


# ---------------------------------------------------------------------------
# Flash helper
# ---------------------------------------------------------------------------


def cmd_flash(fb: Fastboot, partition: str, image: str, slot: str = "",
              both_slots: bool = False, assume_yes: bool = False,
              on_line: Optional[LineSink] = None) -> int:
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

    _say(f"Image: {image} ({len(data)} bytes)", on_line)
    for t in targets:
        ptype = fb.getvar(f"partition-type:{t}") or "?"
        size = fb.getvar(f"partition-size:{t}") or "?"
        _say(f"Target: {t} (type {ptype}, size {size})", on_line)

    if not _confirm(f"Flash {', '.join(targets)}?", assume_yes):
        _say("Aborted.", on_line)
        return 1

    for t in targets:
        _say(f"Flashing {t} ...", on_line)
        fb.flash(t, data, progress=_progress_printer(t))
    _say("Done.", on_line)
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


def cmd_root(fb: Optional[Fastboot], boot_img: str, patched_img: Optional[str] = None,
             vbmeta: str = "skip", both_slots: bool = False,
             no_reboot: bool = False, workdir: Optional[str] = None,
             assume_yes: bool = False, via_brom: bool = False,
             on_line: Optional[LineSink] = None) -> int:
    if via_brom:
        return cmd_root_brom(workdir=workdir, assume_yes=assume_yes, on_line=on_line)
    if fb is None:
        print("no fastboot device — use --via-brom or reboot to bootloader")
        return 2
    state = (fb.getvar("unlocked") or "?").strip()
    print(f"Bootloader unlock state: {state}")
    if state.lower() not in ("yes", "true", "1"):
        print("Bootloader is locked — unlock it first (mtkkit unlock).")
        return 2

    stock = _load_image(boot_img)
    suffix = fb.slot_suffix()
    workdir = workdir or config.workdir()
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


# ---------------------------------------------------------------------------
# One-click ("для чайника") flow: wait helpers + full auto root
# ---------------------------------------------------------------------------


def wait_for_brom(timeout_s: float = 300.0, on_line: Optional[LineSink] = None) -> None:
    """Block until a device in BROM/preloader mode shows up on USB."""
    from . import transport as T

    deadline = time.monotonic() + timeout_s
    last_msg = 0.0
    while time.monotonic() < deadline:
        try:
            candidates = T.scan()
        except Exception:
            candidates = []
        for cand in candidates:
            if cand.mode in ("brom", "preloader"):
                _say(f"Телефон найден: {cand.describe()}", on_line)
                return
        now = time.monotonic()
        if now - last_msg >= 5:
            _say("жду телефон в режиме BROM ...", on_line)
            last_msg = now
        time.sleep(1)
    raise RuntimeError(
        "телефон так и не подключился в режиме BROM. "
        "Выключите его, зажмите кнопку громкости (обычно «+») и подключите кабель."
    )


def wait_no_brom(timeout_s: float = 30.0, on_line: Optional[LineSink] = None) -> None:
    """Block until no BROM/preloader device is connected (device rebooted)."""
    from . import transport as T

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            candidates = T.scan()
        except Exception:
            candidates = []
        if not any(c.mode in ("brom", "preloader") for c in candidates):
            return
        time.sleep(1)


def wait_for_adb(timeout_s: float = 300.0, on_line: Optional[LineSink] = None):
    """Block until the phone is available over adb (with friendly hints)."""
    from .adb import try_adb

    deadline = time.monotonic() + timeout_s
    last_msg = 0.0
    while time.monotonic() < deadline:
        adb = try_adb()
        if adb is not None:
            try:
                state = adb.state()
            except Exception:
                state = "none"
            if state == "device":
                _say("Телефон на связи через adb.", on_line)
                return adb
            if state == "unauthorized":
                _say("На экране телефона появится запрос «Разрешить отладку по USB?» — нажмите «Разрешить».",
                     on_line)
                last_msg = time.monotonic()
        now = time.monotonic()
        if now - last_msg >= 10:
            _say("жду, пока телефон загрузится и разрешит отладку ...", on_line)
            last_msg = now
        time.sleep(2)
    raise RuntimeError(
        "телефон не вышел на связь через adb. Включите «Отладку по USB» "
        "в настройках разработчика и подключите кабель."
    )


def oneclick_root(workdir: Optional[str] = None, on_line: Optional[LineSink] = None) -> int:
    """Full automatic flow for beginners: unlock bootloader + root.

    The user only performs physical actions when asked (plug the cable in
    BROM mode). The Magisk patch is done automatically over adb by the
    program itself (official Magisk tools) — no tapping on the phone needed.
    """
    from .engine import require_engine

    engine = require_engine()
    workdir = workdir or config.workdir()

    _say("=== АВТОМАТ: разблокировка загрузчика + рут ===", on_line)
    _say("ВНИМАНИЕ: все данные с телефона будут стёрты — это нормально", on_line)
    _say("при разблокировке загрузчика.", on_line)
    _say("", on_line)
    _say("ШАГ 1 из 3. Выключите телефон. Зажмите и держите кнопку громкости", on_line)
    _say("(обычно «громкость +», на некоторых моделях «−») и подключите кабель.", on_line)
    _say("Всё остальное программа сделает сама — просто ждите.", on_line)
    wait_for_brom(on_line=on_line)

    _say("", on_line)
    _say("Разблокирую загрузчик ...", on_line)
    if engine.seccfg("unlock", on_line=on_line) != 0:
        _say("Не получилось: производитель закрыл разблокировку на этой модели.", on_line)
        _say("Тогда поможет только сервисный центр / официальная разблокировка.", on_line)
        return 2
    engine.erase(BROM_WIPE_PARTITIONS, on_line=on_line)
    engine.vbmeta_disable(on_line=on_line)

    _say("Сохраняю копии стоковых образов (на случай отката) ...", on_line)
    dumps = brom_dump_both(workdir, on_line=on_line)

    _say("Перезагружаю телефон ...", on_line)
    engine.reset(on_line=on_line)
    wait_no_brom(on_line=on_line)

    _say("", on_line)
    _say("ШАГ 2 из 3. Телефон включается. Разблокируйте экран и, если спросит,", on_line)
    _say("разрешите «Отладку по USB» (галочка + «Разрешить»).", on_line)
    wait_for_adb(on_line=on_line)

    patched = adb_patch_phase(dumps.get("boot"), workdir, on_line=on_line,
                              init_boot_img=dumps.get("init_boot"))
    state = load_state(workdir)
    partition = state.get("patch_partition", "boot")

    _say("", on_line)
    _say("ШАГ 3 из 3. Выключите телефон, снова зажмите громкость и подключите", on_line)
    _say("кабель к ПК.", on_line)
    wait_for_brom(on_line=on_line)

    return brom_flash_patched(patched, on_line=on_line, partition=partition)


# ---------------------------------------------------------------------------
# Backup / restore: one-button safety net
# ---------------------------------------------------------------------------

BACKUP_PARTITIONS = ("boot", "init_boot", "vbmeta")


def backup_partitions(workdir: Optional[str] = None,
                      on_line: Optional[LineSink] = None) -> int:
    """Dump boot / init_boot / vbmeta from the phone (via BROM engine) to the
    data folder. The safety net before any flashing."""
    from .engine import require_engine

    engine = require_engine()
    workdir = workdir or config.workdir()
    os.makedirs(workdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    got = 0
    for part in BACKUP_PARTITIONS:
        path = os.path.join(workdir, f"{part}-stock-{stamp}.img")
        _say(f">> mtk r {part} {path}", on_line)
        if engine.read_partition(part, path, on_line=on_line) == 0 \
                and os.path.isfile(path) and os.path.getsize(path) > 0:
            _say(f"Сохранено: {path}", on_line)
            got += 1
        else:
            _say(f"(раздела {part} нет — пропускаем)", on_line)
    if got == 0:
        _say("Ни один раздел не прочитан. Телефон в режиме BROM?", on_line)
        return 2
    _say(f"Готово: сохранено разделов — {got}.", on_line)
    return 0


def _latest_stock(workdir: str, part: str) -> Optional[str]:
    import glob

    files = sorted(glob.glob(os.path.join(workdir, f"{part}-stock-*.img")))
    return files[-1] if files else None


def restore_stock(workdir: Optional[str] = None, assume_yes: bool = False,
                  on_line: Optional[LineSink] = None) -> int:
    """Flash the stock backups back to the phone (undo root / undo failed flash)."""
    from .engine import EngineError, require_engine

    engine = require_engine()
    workdir = workdir or config.workdir()
    state = load_state(workdir)
    partition = state.get("patch_partition", "boot")

    targets = []
    stock_main = _latest_stock(workdir, partition)
    if stock_main:
        targets.append((partition, stock_main))
    else:
        for part in ("boot", "init_boot"):
            p = _latest_stock(workdir, part)
            if p:
                targets.append((part, p))
                break
    stock_vbmeta = _latest_stock(workdir, "vbmeta")
    if stock_vbmeta:
        targets.append(("vbmeta", stock_vbmeta))

    if not targets:
        _say("В папке данных нет стоковых бэкапов — сначала сделайте бэкап "
             "(кнопка «Бэкап разделов»).", on_line)
        return 2

    _say("План отката:", on_line)
    for part, path in targets:
        _say(f"  {part} <- {path}", on_line)
    if not _confirm("Вернуть стоковые разделы на телефон? (BROM)", assume_yes):
        _say("Отменено.", on_line)
        return 1

    try:
        for part, path in targets:
            _say(f">> mtk w {part} {path}", on_line)
            if engine.write_partition(part, path, on_line=on_line) != 0:
                _say(f"запись {part} не удалась", on_line)
                return 2
        _say(">> mtk reset", on_line)
        engine.reset(on_line=on_line)
    except EngineError as exc:
        _say(f"error: {exc}", on_line)
        return 1
    _say("Готово: стоковые разделы возвращены, телефон перезагружается.", on_line)
    return 0


def adb_reboot_to_brom(adb, on_line=None) -> bool:
    """Попробовать перезагрузить телефон прямо в режим BROM по команде.

    Многие телефоны MediaTek понимают `adb reboot brom` — тогда зажимать
    кнопки не нужно вообще. Требуется включённая отладка по USB.
    Работает, увы, не на всех моделях (зависит от прошивки).
    """
    def say(msg: str) -> None:
        if on_line:
            on_line(msg)

    say("Пробую перевести телефон в BROM без кнопок: adb reboot brom ...")
    try:
        res = adb.run("reboot", "brom", timeout=15)
        if res.returncode == 0:
            say("Команда принята! Телефон должен сам уйти в режим BROM.")
            return True
    except Exception as exc:
        say(f"Обычная команда не прошла ({exc}), пробую через adb shell ...")
    try:
        adb.shell("reboot", "brom", timeout=15)
        say("Команда принята! Телефон должен сам уйти в режим BROM.")
        return True
    except Exception as exc:
        say(f"Не получилось: {exc}")
        return False


def adb_sideload_zip(adb, zip_path: str, on_line=None, wait_s: float = 240.0) -> int:
    """Установить zip-прошивку через кастомное рекавери (adb sideload).

    Телефон должен быть в рекавери (TWRP) в режиме ADB Sideload — программа
    сама дождётся этого режима и сама отправит файл. Возвращает 0 при успехе.
    """
    def say(msg: str) -> None:
        if on_line:
            on_line(msg)

    say("Жду, пока телефон войдёт в режим ADB Sideload...")
    deadline = time.time() + wait_s
    while True:
        try:
            devs = adb.devices()
        except Exception:
            devs = {}
        if "sideload" in devs.values():
            break
        if time.time() >= deadline:
            say("Телефон так и не перешёл в режим ADB Sideload.")
            say("В рекавери (TWRP) нажмите «Advanced → ADB Sideload», проведите "
                "свайп и запустите эту кнопку снова.")
            return 2
        time.sleep(2)

    say("Телефон на связи в режиме sideload — отправляю прошивку.")
    say("Не отключайте кабель! Установка занимает несколько минут...")
    try:
        res = adb.run("sideload", zip_path, timeout=3600)
    except Exception as exc:
        say(f"Ошибка при отправке прошивки: {exc}")
        return 1
    out = (getattr(res, "stdout", "") or "") + (getattr(res, "stderr", "") or "")
    for line in out.splitlines():
        if line.strip():
            say("  " + line.strip())
    # старые adb возвращают код 1 даже при успешной передаче ("Total xfer")
    if res.returncode == 0 or "xfer" in out.lower():
        say("Прошивка установлена! ✓")
        return 0
    say(f"adb sideload завершился с ошибкой (код {res.returncode}).")
    return 1


def flash_gsi(fb, image: str, on_line=None) -> int:
    """Прошить GSI-образ (универсальную прошивку) прямо в раздел system.

    TWRP не нужен: телефон в fastboot, данные и кэш стираются (смена
    прошивки требует полного сброса), затем образ уходит в system.
    """
    def say(msg: str) -> None:
        if on_line:
            on_line(msg)

    suffix = fb.slot_suffix() if fb.is_ab() else ""
    target = "system" + suffix
    say(f"Раздел для прошивки: {target}")
    for part in ("userdata", "cache"):
        try:
            say(f"Стираю раздел {part} (обязательно при смене прошивки)...")
            fb.erase(part)
        except FastbootError as exc:
            say(f"  {part}: не удалось стереть ({exc}) — не критично")
    say("Отправляю образ в телефон. Не отключайте кабель, это надолго...")
    last = [-1]

    def progress(sent: int, total: int) -> None:
        pct = int(sent * 100 / total) if total else 0
        if pct // 10 != last[0]:
            last[0] = pct // 10
            say(f"  отправлено {pct}% ...")

    try:
        fb.flash_file(target, image, progress=progress)
    except FastbootError as exc:
        say(f"Не получилось: {exc}")
        say("Если телефон не принимает такой большой образ через fastboot, GSI "
            "можно поставить через TWRP: Install → Install Image → выберите "
            "образ → раздел System → свайп.")
        return 1
    say("GSI-прошивка установлена! ✓")
    return 0


BACKUP_PATTERNS = ("boot-stock-*.img", "init_boot-stock-*.img",
                   "vbmeta-stock-*.img", "system-stock-*.img")


def list_backups(workdir: str) -> list:
    """Все бэкапы разделов в папке данных: (имя, размер, время). Новые сверху."""
    import glob

    items = []
    for pattern in BACKUP_PATTERNS:
        for path in glob.glob(os.path.join(workdir, pattern)):
            try:
                st = os.stat(path)
                items.append((os.path.basename(path), st.st_size, st.st_mtime))
            except OSError:
                pass
    items.sort(key=lambda x: x[2], reverse=True)
    return items


def folder_size(path: str) -> int:
    """Сколько байт занимает папка (best effort)."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total

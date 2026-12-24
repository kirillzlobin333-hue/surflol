"""surflol (mtkkit) command-line interface."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from . import engine as engine_mod
from . import rootflow


def _int_auto(text: str) -> int:
    return int(text, 0)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mtkkit",
        description="Оркестратор для MediaTek-устройств: GUI/CLI поверх движка "
                    "mtkclient, adb и fastboot. Разблокировка загрузчика, прошивка, "
                    "рут через Magisk.",
        epilog="Используйте только на своих устройствах. Разблокировка/прошивка "
               "стирает данные и может привести телефон в нерабочее состояние — "
               "всегда храните копию стоковой прошивки.",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="отладочные логи")
    p.add_argument("--version", action="version", version=f"surflol {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # -- gui / setup --------------------------------------------------------
    g = sub.add_parser("gui", help="запуск графического интерфейса")
    g.add_argument("--verbose", action="store_true", help="отладочные логи")

    s = sub.add_parser("setup", help="установить движок mtkclient и зависимости")
    s.add_argument("--clone", action="store_true",
                   help="клонировать mtkclient в engine/mtkclient вместо pip")
    s.add_argument("--yes", action="store_true", help="без подтверждений")

    # -- monitor ------------------------------------------------------------
    m = sub.add_parser("monitor", help="следить за подключением устройств")
    m.add_argument("--timeout", type=float, default=None, help="остановиться через N сек")
    m.add_argument("--interval", type=float, default=1.0, help="период опроса")
    m.add_argument("--quiet", action="store_true", help="не опрашивать чип")

    # -- brom ---------------------------------------------------------------
    b = sub.add_parser("brom", help="доступ к BootROM/preloader")
    bsub = b.add_subparsers(dest="brom_cmd", required=True)

    bi = bsub.add_parser("info", help="определить чип и конфигурацию защиты")
    bi.add_argument("--timeout", type=float, default=30.0, help="таймаут поиска")
    bi.add_argument("--no-engine", action="store_true",
                    help="встроенный мини-драйвер вместо движка mtkclient")

    bp = bsub.add_parser("peek", help="чтение 32-битных слов из памяти")
    bp.add_argument("addr", type=_int_auto, help="адрес (например 0x80000000)")
    bp.add_argument("--count", type=int, default=1, help="сколько слов")
    bp.add_argument("--timeout", type=float, default=30.0)

    bk = bsub.add_parser("poke", help="запись 32-битных слов в память")
    bk.add_argument("addr", type=_int_auto, help="адрес")
    bk.add_argument("values", type=_int_auto, nargs="+", help="значения")
    bk.add_argument("--timeout", type=float, default=30.0)
    bk.add_argument("--yes", action="store_true", help="без подтверждения")

    # -- fastboot -----------------------------------------------------------
    f = sub.add_parser("fastboot", help="доступ к fastboot")
    fsub = f.add_subparsers(dest="fb_cmd", required=True)
    fsub.add_parser("devices", help="список fastboot-устройств")
    fsub.add_parser("info", help="переменные устройства")
    fg = fsub.add_parser("getvar", help="переменная (по умолчанию — все)")
    fg.add_argument("name", nargs="?", default="all")
    fr = fsub.add_parser("raw", help="произвольная команда fastboot")
    fr.add_argument("args", nargs=argparse.REMAINDER, help="например: flashing unlock")

    # -- unlock -------------------------------------------------------------
    u = sub.add_parser("unlock", help="разблокировать загрузчик/bootloader (СТИРАЕТ ДАННЫЕ)")
    u.add_argument("--yes", action="store_true", help="без подтверждения")
    u.add_argument("--via-brom", action="store_true",
                   help="через BROM-движок mtkclient (da seccfg unlock)")

    # -- flash / boot / reboot / fastboot-mode ------------------------------
    fl = sub.add_parser("flash", help="прошить образ в раздел")
    fl.add_argument("partition", help="имя раздела (boot, recovery, vbmeta, ...)")
    fl.add_argument("image", help="файл образа")
    fl.add_argument("--slot", choices=["a", "b"], default="", help="слот A/B")
    fl.add_argument("--both-slots", action="store_true", help="прошить оба слота")
    fl.add_argument("--yes", action="store_true", help="без подтверждения")
    fl.add_argument("--via-brom", action="store_true",
                    help="через движок mtkclient (телефон в BROM, не fastboot)")

    bt = sub.add_parser("boot", help="загрузить образ без прошивки (fastboot boot)")
    bt.add_argument("image", help="файл boot-образа")

    rb = sub.add_parser("reboot", help="перезагрузить устройство")
    rb.add_argument("target", nargs="?", default="",
                    choices=["", "bootloader", "recovery", "fastboot"],
                    help="куда перезагружаться")

    fm = sub.add_parser("fastboot-mode", help="перевести телефон в fastboot "
                                             "(из BROM или из системы)")
    fm.add_argument("--yes", action="store_true", help="без подтверждения")

    # -- root ---------------------------------------------------------------
    rt = sub.add_parser("root", help="рут через Magisk (автоматический сценарий)")
    rt.add_argument("--auto", action="store_true",
                    help="рут в один клик: разблокировка загрузчика + рут, "
                         "программа сама ведёт по шагам")
    rt.add_argument("--boot", default=None,
                    help="стоковый boot.img (для fastboot-сценария)")
    rt.add_argument("--patched", default=None, help="пропатченный Magisk-образ")
    rt.add_argument("--vbmeta", default="skip",
                    help="'disable', 'skip' или файл vbmeta")
    rt.add_argument("--both-slots", action="store_true")
    rt.add_argument("--no-reboot", action="store_true")
    rt.add_argument("--workdir", default=None,
                    help="папка для бэкапов (по умолчанию D:\\mtkkit на Windows "
                         "с диском D, иначе ~/mtkkit)")
    rt.add_argument("--yes", action="store_true", help="без подтверждения")
    rt.add_argument("--via-brom", action="store_true",
                    help="сценарий через BROM-движок (дамп boot → Magisk → прошивка)")

    mg = sub.add_parser("magisk", help="скачать Magisk APK в папку данных")
    mg.add_argument("--force", action="store_true", help="скачать заново")

    bk2 = sub.add_parser("backup", help="бэкап разделов телефона (boot/vbmeta) в папку данных")
    bk2.add_argument("--workdir", default=None, help="папка данных (по умолчанию из настроек)")

    rs2 = sub.add_parser("restore", help="вернуть стоковые разделы из бэкапа (откат)")
    rs2.add_argument("--workdir", default=None, help="папка данных (по умолчанию из настроек)")
    rs2.add_argument("--yes", action="store_true", help="без подтверждения")

    up = sub.add_parser("update", help="обновить программу до новой версии с GitHub")
    up.add_argument("--check", action="store_true", help="только проверить наличие")
    up.add_argument("--auto", action="store_true",
                    help="обновить молча, если есть новая версия (для run.bat)")

    au = sub.add_parser("audit", help="проверить телефон на дыры (adb, только чтение)")
    au.add_argument("--json", action="store_true", help="вывод в JSON")

    sub.add_parser("uninstall", help="удалить программу с компьютера")

    # -- engine / adb passthrough -------------------------------------------
    d = sub.add_parser("engine", help="прямой доступ к движку mtkclient")
    d.add_argument("args", nargs=argparse.REMAINDER, help="аргументы mtkclient (после --)")

    dd = sub.add_parser("deep", help=argparse.SUPPRESS)  # alias for engine
    dd.add_argument("args", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)

    a = sub.add_parser("adb", help="прямой доступ к adb")
    a.add_argument("args", nargs=argparse.REMAINDER, help="аргументы adb (после --)")

    return p


# ---------------------------------------------------------------------------
# command implementations
# ---------------------------------------------------------------------------


def cmd_gui(args) -> int:
    from .gui import run_gui

    return run_gui(verbose=args.verbose)


def cmd_setup(args) -> int:
    return engine_mod.setup(clone=args.clone, assume_yes=args.yes)


def cmd_monitor(args) -> int:
    return rootflow.monitor(poll_s=args.interval, timeout_s=args.timeout,
                            quiet=args.quiet)


def _open_brom(timeout: float):
    from .preloader import open_session

    return open_session(timeout_s=timeout)


def cmd_brom(args) -> int:
    if args.brom_cmd == "info":
        eng = None if args.no_engine else engine_mod.find_engine()
        if eng is not None:
            print(f"(движок: {eng.name})")
            print("Подключите телефон в BROM/preloader, если он ещё не подключён ...")
            return eng.get_target_config()
        with _open_brom(args.timeout) as session:
            info = session.identify()
            print(info.summary())
        return 0

    if args.brom_cmd == "peek":
        with _open_brom(args.timeout) as session:
            session.get_hw_code()
            vals = session.read32(args.addr, args.count)
            for i, v in enumerate(vals):
                print(f"{args.addr + i * 4:#010x}: {v:#010x}")
        return 0

    if args.brom_cmd == "poke":
        print(f"Запись {len(args.values)} слов(а) по адресу {args.addr:#x} — "
              f"это может испортить телефон.")
        if not args.yes:
            try:
                if input("Продолжить? [введите YES]: ").strip() != "YES":
                    print("Отменено.")
                    return 1
            except EOFError:
                print("Отменено.")
                return 1
        with _open_brom(args.timeout) as session:
            session.get_hw_code()
            session.write32(args.addr, args.values)
            print("Записано.")
        return 0

    return 1


def cmd_fastboot(args) -> int:
    from .fastboot import find_fastboot, open_fastboot

    if args.fb_cmd == "devices":
        fb = find_fastboot()
        if fb is None:
            print("fastboot-устройства не найдены")
            return 1
        with fb:
            serial = fb.getvar("serialno") or fb.getvar("product") or "unknown"
            product = fb.getvar("product") or "?"
            print(f"{serial}\tfastboot\t{product}")
        return 0

    with open_fastboot() as fb:
        if args.fb_cmd == "info":
            for k, v in fb.info_lines().items():
                print(f"{k}: {v}")
            return 0
        if args.fb_cmd == "getvar":
            if args.name == "all":
                for k, v in sorted(fb.getvar_all().items()):
                    print(f"{k}: {v}")
            else:
                v = fb.getvar(args.name)
                if v is None:
                    print(f"{args.name}: <не задано>")
                    return 1
                print(v)
            return 0
        if args.fb_cmd == "raw":
            raw = " ".join(a for a in args.args if a != "--").strip()
            if not raw:
                print("команда не указана")
                return 1
            fb.raw(raw, timeout_ms=180000)
            print("OKAY")
            return 0
    return 1


def cmd_unlock(args) -> int:
    if args.via_brom:
        return rootflow.cmd_unlock(None, assume_yes=args.yes, via_brom=True)
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        return rootflow.cmd_unlock(fb, assume_yes=args.yes)


def cmd_flash(args) -> int:
    if args.via_brom:
        eng = engine_mod.require_engine()
        print(f">> mtk w {args.partition} {args.image}")
        return 0 if eng.write_partition(args.partition, args.image) == 0 else 2
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        return rootflow.cmd_flash(fb, args.partition, args.image, slot=args.slot,
                                  both_slots=args.both_slots, assume_yes=args.yes)


def cmd_boot(args) -> int:
    from .fastboot import open_fastboot

    data = rootflow._load_image(args.image)
    with open_fastboot() as fb:
        print(f"Загружаю {args.image} ({len(data)} байт) — временная загрузка ...")
        fb.boot(data)
    return 0


def cmd_reboot(args) -> int:
    from .adb import AdbError, try_adb
    from .fastboot import FastbootError, open_fastboot

    adb = try_adb()
    if adb is not None and adb.is_ready():
        adb.reboot(args.target)
        print(f"adb: перезагрузка{(' → ' + args.target) if args.target else ''} ...")
        return 0
    try:
        with open_fastboot() as fb:
            fb.reboot(args.target)
            print(f"fastboot: перезагрузка{(' → ' + args.target) if args.target else ''} ...")
            return 0
    except FastbootError as exc:
        print(f"error: {exc} (adb state: {adb.state() if adb else 'нет adb'})")
        return 1
    except AdbError as exc:
        print(f"error: {exc}")
        return 1


def cmd_fastboot_mode(args) -> int:
    from .adb import try_adb

    eng = engine_mod.find_engine()
    if eng is not None:
        print("Перевожу в fastboot через BROM-payload (mtkclient) ...")
        print("(телефон должен быть подключён в BROM/preloader)")
        return 0 if eng.payload_fastboot() == 0 else 2
    adb = try_adb()
    if adb is not None and adb.is_ready():
        adb.reboot("bootloader")
        print("adb: перезагрузка в bootloader ...")
        return 0
    print("Ни движок mtkclient, ни adb не доступны.")
    print("Установите движок:  mtkkit setup")
    return 3


def cmd_root(args) -> int:
    if args.auto:
        return rootflow.oneclick_root(workdir=args.workdir)
    if not args.via_brom and not args.boot:
        print("для fastboot-сценария укажите --boot stock_boot.img")
        print("(для BROM-сценария используйте --via-brom)")
        return 1
    if args.via_brom:
        return rootflow.cmd_root(None, boot_img=args.boot or "",
                                 workdir=args.workdir, assume_yes=args.yes,
                                 via_brom=True)
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        return rootflow.cmd_root(
            fb,
            boot_img=args.boot,
            patched_img=args.patched,
            vbmeta=args.vbmeta,
            both_slots=args.both_slots,
            no_reboot=args.no_reboot,
            workdir=args.workdir,
            assume_yes=args.yes,
        )


def cmd_magisk(args) -> int:
    from .downloader import DownloadError, download_magisk

    last = [-1]

    def progress(got, total):
        pct = int(got * 100 / total) if total else 0
        if pct != last[0] and pct % 10 == 0:
            print(f"\rзагрузка: {pct}%", end="", flush=True)
            last[0] = pct

    try:
        path = download_magisk(progress=progress, force=args.force)
    except DownloadError as exc:
        print(f"error: {exc}")
        return 1
    print(f"\nMagisk APK: {path}")
    print("Установить на телефон: подключите его по USB и выполните "
          "mtkkit adb install <этот файл>")
    return 0


AUDIT_MARKS = {"ok": "[ OK ]", "warn": "[ ! ]", "fail": "[FAIL]", "info": "[ i ]"}


def cmd_audit(args) -> int:
    from .adb import AdbError, try_adb
    from . import phoneaudit

    adb = try_adb()
    if adb is None:
        print("adb не найден — установите platform-tools")
        return 3
    if not adb.is_ready():
        print(f"Телефон не готов (adb: {adb.state()}). Включите его и разрешите отладку по USB.")
        return 1
    try:
        results = phoneaudit.run_audit(adb)
    except AdbError as exc:
        print(f"error: {exc}")
        return 1

    if args.json:
        import dataclasses
        import json

        print(json.dumps([dataclasses.asdict(r) for r in results],
                         ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"{AUDIT_MARKS.get(r.status, '[?]')} {r.name}: {r.detail}")
            if r.advice:
                print(f"        → {r.advice}")
        print()
        print(phoneaudit.summarize(results))
    return 0 if not any(r.status == phoneaudit.FAIL for r in results) else 1


def cmd_backup(args) -> int:
    return rootflow.backup_partitions(workdir=args.workdir)


def cmd_restore(args) -> int:
    return rootflow.restore_stock(workdir=args.workdir, assume_yes=args.yes)


def cmd_update(args) -> int:
    from . import updater

    if args.auto:
        updated = updater.auto_update()
        if updated:
            print("Программа обновлена до новой версии.")
        return 0  # never block the launcher

    try:
        info = updater.check_for_update()
    except updater.UpdateError as exc:
        print(f"error: {exc}")
        return 1
    print(f"Ваша версия: {info['local']}  |  на GitHub: {info['remote']}")
    if not info["available"]:
        print("У вас последняя версия — обновление не нужно.")
        return 0
    if args.check:
        print("Доступно обновление! Запустите: mtkkit update")
        return 0
    try:
        updater.apply_update()
    except updater.UpdateError as exc:
        print(f"error: {exc}")
        return 1
    print("Готово! Перезапустите программу, чтобы обновление вступило в силу.")
    return 0


def cmd_uninstall(args) -> int:
    from . import selfdelete

    return selfdelete.uninstall()


def cmd_engine(args) -> int:
    extra = [a for a in args.args if a != "--"]
    eng = engine_mod.require_engine()
    return eng.run(extra)


def cmd_adb(args) -> int:
    from .adb import Adb, AdbError

    extra = [a for a in args.args if a != "--"]
    try:
        adb = Adb()
    except AdbError as exc:
        print(f"error: {exc}")
        return 3
    return adb.run(*extra, timeout=None).returncode


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.WARNING,
        format="%(name)s: %(levelname)s %(message)s",
    )

    handlers = {
        "gui": cmd_gui,
        "setup": cmd_setup,
        "monitor": cmd_monitor,
        "brom": cmd_brom,
        "fastboot": cmd_fastboot,
        "unlock": cmd_unlock,
        "flash": cmd_flash,
        "boot": cmd_boot,
        "reboot": cmd_reboot,
        "fastboot-mode": cmd_fastboot_mode,
        "magisk": cmd_magisk,
        "backup": cmd_backup,
        "restore": cmd_restore,
        "update": cmd_update,
        "audit": cmd_audit,
        "uninstall": cmd_uninstall,
        "root": cmd_root,
        "engine": cmd_engine,
        "deep": cmd_engine,
        "adb": cmd_adb,
    }
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        print("\nПрервано.")
        return 130
    except ImportError as exc:
        if "tkinter" in str(exc):
            print("GUI требует tkinter (входит в Python):")
            print("  Linux:  sudo apt install python3-tk")
            print("  Windows: поставьте Python с python.org (в составе есть tkinter)")
            return 3
        print(f"не хватает зависимости: {exc}")
        print("установите:  pip install -r requirements.txt")
        return 3
    except engine_mod.EngineError as exc:
        print(f"error: {exc}")
        return 3
    except Exception as exc:
        if getattr(args, "verbose", False):
            raise
        print(f"error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

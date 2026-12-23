"""mtkkit command-line interface."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from . import mtkeng
from . import rootflow


def _int_auto(text: str) -> int:
    return int(text, 0)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mtkkit",
        description="Toolkit for MediaTek Android devices: BROM/preloader "
                    "identification, fastboot flashing, bootloader unlock and rooting.",
        epilog="Use only on devices you own. Unlocking/flashing wipes data and "
               "can brick the device — always keep a stock firmware copy.",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument("--version", action="version", version=f"mtkkit {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # -- monitor ------------------------------------------------------------
    m = sub.add_parser("monitor", help="watch for devices connecting in any mode")
    m.add_argument("--timeout", type=float, default=None, help="stop after N seconds")
    m.add_argument("--interval", type=float, default=1.0, help="poll interval")
    m.add_argument("--quiet", action="store_true", help="do not probe chip info")

    # -- brom ---------------------------------------------------------------
    b = sub.add_parser("brom", help="BootROM/preloader protocol access")
    bsub = b.add_subparsers(dest="brom_cmd", required=True)

    bi = bsub.add_parser("info", help="identify the connected MTK device")
    bi.add_argument("--timeout", type=float, default=30.0, help="discovery timeout")

    bp = bsub.add_parser("peek", help="read 32-bit words from device memory")
    bp.add_argument("addr", type=_int_auto, help="address (e.g. 0x80000000)")
    bp.add_argument("--count", type=int, default=1, help="number of dwords")
    bp.add_argument("--timeout", type=float, default=30.0)

    bk = bsub.add_parser("poke", help="write 32-bit words to device memory")
    bk.add_argument("addr", type=_int_auto, help="address")
    bk.add_argument("values", type=_int_auto, nargs="+", help="dword values")
    bk.add_argument("--timeout", type=float, default=30.0)
    bk.add_argument("--yes", action="store_true", help="skip confirmation")

    # -- fastboot -----------------------------------------------------------
    f = sub.add_parser("fastboot", help="fastboot protocol access")
    fsub = f.add_subparsers(dest="fb_cmd", required=True)
    fsub.add_parser("devices", help="list fastboot devices")
    fsub.add_parser("info", help="show device variables")
    fg = fsub.add_parser("getvar", help="read one variable (default: all)")
    fg.add_argument("name", nargs="?", default="all")
    fr = fsub.add_parser("raw", help="send a raw fastboot command")
    fr.add_argument("args", nargs=argparse.REMAINDER, help="e.g. flashing unlock")

    # -- unlock -------------------------------------------------------------
    u = sub.add_parser("unlock", help="unlock the bootloader (WIPES DATA)")
    u.add_argument("--yes", action="store_true", help="skip confirmation")

    # -- flash / boot / reboot ---------------------------------------------
    fl = sub.add_parser("flash", help="flash an image to a partition")
    fl.add_argument("partition", help="partition name (boot, recovery, vbmeta, ...)")
    fl.add_argument("image", help="image file")
    fl.add_argument("--slot", choices=["a", "b"], default="", help="force slot suffix")
    fl.add_argument("--both-slots", action="store_true", help="flash slot a and b")
    fl.add_argument("--yes", action="store_true", help="skip confirmation")

    bt = sub.add_parser("boot", help="boot an image without flashing (fastboot boot)")
    bt.add_argument("image", help="boot image file")

    rb = sub.add_parser("reboot", help="reboot the device")
    rb.add_argument("target", nargs="?", default="",
                    choices=["", "bootloader", "recovery", "fastboot"],
                    help="reboot target")

    # -- root ---------------------------------------------------------------
    rt = sub.add_parser("root", help="root workflow (Magisk boot patch + flash)")
    rt.add_argument("--boot", required=True, help="stock boot.img of the device")
    rt.add_argument("--patched", default=None, help="Magisk-patched boot image")
    rt.add_argument("--vbmeta", default="skip",
                    help="'disable' (flash zeroed vbmeta), 'skip', or vbmeta image")
    rt.add_argument("--both-slots", action="store_true")
    rt.add_argument("--no-reboot", action="store_true")
    rt.add_argument("--workdir", default="mtkkit-backup", help="backup directory")
    rt.add_argument("--yes", action="store_true", help="skip confirmation")

    # -- deep ---------------------------------------------------------------
    d = sub.add_parser("deep", help="advanced ops via the mtkclient engine")
    d.add_argument("--install", action="store_true", help="install mtkclient engine")
    d.add_argument("args", nargs=argparse.REMAINDER,
                   help="arguments passed to mtkclient (after --)")

    return p


# ---------------------------------------------------------------------------
# command implementations
# ---------------------------------------------------------------------------


def cmd_monitor(args) -> int:
    return rootflow.monitor(poll_s=args.interval, timeout_s=args.timeout,
                            quiet=args.quiet)


def _open_brom(timeout: float):
    from .preloader import open_session

    return open_session(timeout_s=timeout)


def cmd_brom(args) -> int:
    if args.brom_cmd == "info":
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
        print(f"Write {len(args.values)} dword(s) to {args.addr:#x} — this can "
              f"brick the device.")
        if not args.yes:
            try:
                if input("Proceed? [type YES]: ").strip() != "YES":
                    print("Aborted.")
                    return 1
            except EOFError:
                print("Aborted.")
                return 1
        with _open_brom(args.timeout) as session:
            session.get_hw_code()
            session.write32(args.addr, args.values)
            print("Written.")
        return 0

    return 1


def cmd_fastboot(args) -> int:
    from .fastboot import find_fastboot, open_fastboot

    if args.fb_cmd == "devices":
        fb = find_fastboot()
        if fb is None:
            print("no fastboot devices found")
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
                    print(f"{args.name}: <not set>")
                    return 1
                print(v)
            return 0
        if args.fb_cmd == "raw":
            raw = " ".join(a for a in args.args if a != "--").strip()
            if not raw:
                print("no command given")
                return 1
            fb.raw(raw, timeout_ms=180000)
            print("OKAY")
            return 0
    return 1


def cmd_unlock(args) -> int:
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        return rootflow.cmd_unlock(fb, assume_yes=args.yes)


def cmd_flash(args) -> int:
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        return rootflow.cmd_flash(fb, args.partition, args.image, slot=args.slot,
                                  both_slots=args.both_slots, assume_yes=args.yes)


def cmd_boot(args) -> int:
    from .fastboot import open_fastboot

    data = rootflow._load_image(args.image)
    with open_fastboot() as fb:
        print(f"Booting {args.image} ({len(data)} bytes) — temporary boot only ...")
        fb.boot(data)
    return 0


def cmd_reboot(args) -> int:
    from .fastboot import open_fastboot

    with open_fastboot() as fb:
        fb.reboot(args.target)
        print(f"Rebooting{(' to ' + args.target) if args.target else ''} ...")
    return 0


def cmd_root(args) -> int:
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


def cmd_deep(args) -> int:
    if args.install:
        return mtkeng.install_interactive()
    extra = [a for a in args.args if a != "--"]
    return mtkeng.run(extra)


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(name)s: %(levelname)s %(message)s",
    )

    handlers = {
        "monitor": cmd_monitor,
        "brom": cmd_brom,
        "fastboot": cmd_fastboot,
        "unlock": cmd_unlock,
        "flash": cmd_flash,
        "boot": cmd_boot,
        "reboot": cmd_reboot,
        "root": cmd_root,
        "deep": cmd_deep,
    }
    try:
        return handlers[args.cmd](args)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return 130
    except ImportError as exc:
        print(f"missing dependency: {exc}")
        print("install with:  pip install -r requirements.txt")
        return 3
    except Exception as exc:
        if args.verbose:
            raise
        print(f"error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

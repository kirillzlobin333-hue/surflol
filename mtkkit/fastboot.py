"""Pure-Python fastboot client.

Talks the standard fastboot protocol (USB interface class 0xFF / subclass
0x42 / protocol 0x03): ASCII commands, OKAY/FAIL/INFO/DATA responses and the
download data phase. No fastboot binary required.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Callable, Optional

log = logging.getLogger("mtkkit.fastboot")

FINAL_STATUSES = ("OKAY", "FAIL")


class FastbootError(RuntimeError):
    pass


@dataclass
class Response:
    status: str  # OKAY | FAIL | DATA | INFO
    payload: str


def parse_response(buf: bytes) -> Response:
    """Parse one fastboot response packet: 4-byte status + text."""
    if len(buf) < 4:
        raise FastbootError(f"short response: {buf!r}")
    status = buf[:4].decode("ascii", "replace")
    if status not in ("OKAY", "FAIL", "DATA", "INFO"):
        raise FastbootError(f"unknown response status: {buf[:16]!r}")
    return Response(status=status, payload=buf[4:].decode("utf-8", "replace").rstrip("\x00"))


class Fastboot:
    """Session against a single fastboot device."""

    #: default transfer chunk for the download data phase
    CHUNK = 512 * 1024

    def __init__(self, dev, ep_in, ep_out, iface: int):
        self.dev = dev
        self.ep_in = ep_in
        self.ep_out = ep_out
        self.iface = iface
        self._max_download: Optional[int] = None

    # -- plumbing -----------------------------------------------------------

    def _write(self, data: bytes) -> None:
        self.ep_out.write(data, timeout=5000)

    def _read_msg(self, timeout_ms: int = 5000) -> Response:
        raw = self.ep_in.read(256, timeout=timeout_ms)
        return parse_response(bytes(raw))

    def command(self, cmd: str, timeout_ms: int = 30000,
                on_info: Optional[Callable[[str], None]] = None) -> Response:
        """Send one command, collect INFO lines, return the final response."""
        if len(cmd.encode("ascii", "replace")) > 64:
            raise FastbootError(f"command too long ({len(cmd)} bytes): {cmd!r}")
        self._write(cmd.encode("ascii"))
        deadline = time.monotonic() + timeout_ms / 1000.0
        while True:
            remain = int((deadline - time.monotonic()) * 1000)
            if remain <= 0:
                raise FastbootError(f"timeout waiting for response to {cmd!r}")
            resp = self._read_msg(timeout_ms=remain)
            if resp.status == "INFO":
                log.debug("INFO: %s", resp.payload)
                if on_info:
                    on_info(resp.payload)
                continue
            if resp.status in ("OKAY", "DATA"):
                return resp
            if resp.status == "FAIL":
                raise FastbootError(f"{cmd!r} failed: {resp.payload}")
            raise FastbootError(f"unexpected {resp.status} for {cmd!r}")

    # -- variables ----------------------------------------------------------

    def getvar(self, name: str) -> Optional[str]:
        try:
            resp = self.command(f"getvar:{name}", timeout_ms=5000)
        except FastbootError:
            return None
        return resp.payload

    def getvar_all(self) -> dict[str, str]:
        out: dict[str, str] = {}

        def collect(line: str) -> None:
            if ":" in line:
                k, _, v = line.partition(":")
                out[k.strip()] = v.strip()

        self.command("getvar:all", timeout_ms=10000, on_info=collect)
        return out

    def max_download_size(self) -> int:
        if self._max_download is None:
            raw = self.getvar("max-download-size") or "0x20000000"
            try:
                self._max_download = int(raw, 16) if raw else 0x20000000
            except ValueError:
                self._max_download = 0x20000000
            if self._max_download == 0:
                self._max_download = 0x20000000
        return self._max_download

    # -- data phase ---------------------------------------------------------

    def download(self, data: bytes,
                 progress: Optional[Callable[[int, int], None]] = None,
                 timeout_ms: int = 120000) -> None:
        """Transfer `data` to the device RAM (precedes flash/boot)."""
        size = len(data)
        if size > self.max_download_size():
            raise FastbootError(
                f"image is {size} bytes but device accepts max "
                f"{self.max_download_size()} bytes per download"
            )
        resp = self.command(f"download:{size:08x}", timeout_ms=10000)
        if resp.status != "DATA":
            raise FastbootError(f"device refused download: {resp.status} {resp.payload}")
        sent = 0
        deadline = time.monotonic() + timeout_ms / 1000.0
        while sent < size:
            if time.monotonic() > deadline:
                raise FastbootError("download data phase timed out")
            chunk = data[sent:sent + self.CHUNK]
            self._write(chunk)
            sent += len(chunk)
            if progress:
                progress(sent, size)
        final = self._read_msg(timeout_ms=timeout_ms)
        if final.status != "OKAY":
            raise FastbootError(f"download rejected: {final.status} {final.payload}")

    # -- high-level operations ----------------------------------------------

    def flash(self, partition: str, data: bytes,
              progress: Optional[Callable[[int, int], None]] = None) -> None:
        self.download(data, progress=progress)
        log.info("flashing %s (%d bytes)", partition, len(data))
        self.command(f"flash:{partition}", timeout_ms=300000)

    def download_file(self, path: str,
                      progress: Optional[Callable[[int, int], None]] = None,
                      timeout_ms: int = 600000) -> int:
        """Stream a file to the device without loading it into memory.

        GSI system images are 1-2 GB - they must be sent chunk by chunk.
        """
        size = os.path.getsize(path)
        if size > self.max_download_size():
            raise FastbootError(
                f"образ весит {size} байт, но телефон принимает максимум "
                f"{self.max_download_size()} байт за раз"
            )
        resp = self.command(f"download:{size:08x}", timeout_ms=10000)
        if resp.status != "DATA":
            raise FastbootError(f"device refused download: {resp.status} {resp.payload}")
        sent = 0
        deadline = time.monotonic() + timeout_ms / 1000.0
        with open(path, "rb") as fh:
            while True:
                if time.monotonic() > deadline:
                    raise FastbootError("передача образа прервана по времени")
                chunk = fh.read(self.CHUNK)
                if not chunk:
                    break
                self._write(chunk)
                sent += len(chunk)
                if progress:
                    progress(sent, size)
        final = self._read_msg(timeout_ms=timeout_ms)
        if final.status != "OKAY":
            raise FastbootError(f"download rejected: {final.status} {final.payload}")
        return sent

    def flash_file(self, partition: str, path: str,
                   progress: Optional[Callable[[int, int], None]] = None) -> None:
        """Flash a partition from a file on disk (big images, streamed)."""
        size = self.download_file(path, progress=progress)
        log.info("flashing %s (%d bytes from %s)", partition, size, path)
        self.command(f"flash:{partition}", timeout_ms=600000)

    def boot(self, data: bytes, progress: Optional[Callable[[int, int], None]] = None) -> None:
        self.download(data, progress=progress)
        self.command("boot", timeout_ms=120000)

    def erase(self, partition: str) -> None:
        self.command(f"erase:{partition}", timeout_ms=300000)

    def set_active(self, slot: str) -> None:
        self.command(f"set_active:{slot}", timeout_ms=30000)

    def reboot(self, target: str = "") -> None:
        cmd = {"": "reboot", "bootloader": "reboot-bootloader",
               "recovery": "reboot-recovery", "fastboot": "reboot-fastboot"}[target]
        try:
            self.command(cmd, timeout_ms=10000)
        except FastbootError:
            # some devices drop the USB link before replying; that is normal
            log.warning("no ACK for %s (device may already be rebooting)", cmd)

    def raw(self, args: str, timeout_ms: int = 30000) -> Response:
        """Pass a raw command (e.g. 'flashing unlock', 'oem device-info')."""
        return self.command(args, timeout_ms=timeout_ms)

    # -- helpers ------------------------------------------------------------

    def slot_suffix(self) -> str:
        """Return '_a' / '_b' for A/B devices, '' otherwise."""
        count = self.getvar("slot-count") or "0"
        if count not in ("2", "02"):
            return ""
        slot = self.getvar("current-slot") or "a"
        return f"_{slot.strip()}"

    def is_ab(self) -> bool:
        return bool(self.slot_suffix())

    def info_lines(self) -> dict[str, str]:
        """Common device facts for display."""
        keys = ["product", "device", "version-bootloader", "unlocked",
                "secure", "current-slot", "slot-count", "is-userspace",
                "max-download-size", "serialno"]
        out = {}
        for k in keys:
            v = self.getvar(k)
            if v is not None:
                out[k] = v
        return out

    def close(self) -> None:
        try:
            import usb.util

            usb.util.release_interface(self.dev, self.iface)
            usb.util.dispose_resources(self.dev)
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def find_fastboot() -> Optional[Fastboot]:
    """Open the first fastboot device on the USB bus."""
    try:
        import usb.core
        import usb.util
    except ImportError:
        raise FastbootError("pyusb is required for fastboot access")
    from .transport import get_usb_backend

    backend = get_usb_backend()
    if backend is None:
        raise FastbootError(
            "libusb-1.0 not found — install it (Debian/Ubuntu: libusb-1.0-0, "
            "Windows: WinUSB via Zadig) or `pip install libusb-package`"
        )
    try:
        devices = list(usb.core.find(find_all=True, backend=backend))
    except usb.core.NoBackendError:
        raise FastbootError(
            "libusb-1.0 not found — install it (Debian/Ubuntu: libusb-1.0-0, "
            "Windows: WinUSB via Zadig)"
        )
    except Exception:
        return None

    for dev in devices:
        try:
            cfg = dev.get_active_configuration()
        except Exception:
            try:
                dev.set_configuration()
                cfg = dev.get_active_configuration()
            except Exception:
                continue
        for itf in cfg:
            key = (itf.bInterfaceClass, itf.bInterfaceSubClass, itf.bInterfaceProtocol)
            if key != (0xFF, 0x42, 0x03):
                continue
            iface = itf.bInterfaceNumber
            try:
                if dev.is_kernel_driver_active(iface):
                    dev.detach_kernel_driver(iface)
            except Exception:
                pass
            usb.util.claim_interface(dev, iface)
            ep_in = ep_out = None
            for ep in itf:
                if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                    continue
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    ep_in = ep
                else:
                    ep_out = ep
            if ep_in is None or ep_out is None:
                usb.util.release_interface(dev, iface)
                continue
            return Fastboot(dev, ep_in, ep_out, iface)
    return None


def open_fastboot() -> Fastboot:
    fb = find_fastboot()
    if fb is None:
        raise FastbootError("no fastboot device found — reboot to bootloader first")
    return fb

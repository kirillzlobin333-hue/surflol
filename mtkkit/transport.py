"""Byte-level transport for MediaTek BROM / preloader devices.

Two backends are supported:

* USB bulk (pyusb) — used when the device enumerates with bulk endpoints
  (typical for BootROM mode, VID 0x0E8D PID 0x0003 and clones).
* Serial (pyserial) — used for the "MediaTek PreLoader USB VCOM" CDC port
  that shows up as a COM port on Windows or /dev/ttyACM* on Linux.

The wire protocol (handshake + command echo) is identical on both.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from struct import unpack
from typing import Optional

log = logging.getLogger("mtkkit.transport")

# ---------------------------------------------------------------------------
# USB identification
# ---------------------------------------------------------------------------

#: VID -> {PID -> mode}
USB_IDS: dict[int, dict[int, str]] = {
    0x0E8D: {  # MediaTek
        0x0003: "brom",
        0x2000: "preloader",
        0x2001: "preloader",
        0x201D: "preloader",
        0x20FF: "preloader",
        0x3000: "preloader",
        0x6000: "preloader",
    },
    0x1004: {0x6000: "preloader"},  # LG
    0x22D9: {0x0006: "preloader"},  # OPPO
    0x0FCE: {  # Sony
        0xF200: "brom",
        0xD1E9: "brom",
        0xD1E2: "brom",
        0xD1EC: "brom",
        0xD1DD: "brom",
    },
}

#: PID -> preferred interface number (-1 = auto-detect bulk endpoints)
INTERFACE_HINTS: dict[tuple[int, int], int] = {
    (0x0E8D, 0x6000): 2,
    (0x0E8D, 0x0003): -1,  # bulk endpoints live on the CDC data interface
}

FASTBOOT_INTERFACE = (0xFF, 0x42, 0x03)
ADB_INTERFACE = (0xFF, 0x42, 0x01)

# Handshake magic: device replies either with the bitwise complement
# (UART-style preloader) or with the same byte (USB BootROM on many SoCs).
HANDSHAKE_SEQ = b"\xA0\x0A\x50\x05"


def usb_mode(vid: int, pid: int) -> Optional[str]:
    return USB_IDS.get(vid, {}).get(pid)


def get_usb_backend():
    """Return a usable libusb backend.

    Tries the system libusb first; falls back to the bundled library from
    the optional `libusb-package` wheel (useful on Windows and minimal
    systems without a system-wide libusb-1.0).
    """
    import usb.backend.libusb1 as libusb1

    backend = libusb1.get_backend()
    if backend is not None:
        return backend
    try:
        import libusb_package  # optional dependency
    except ImportError:
        return None
    return libusb1.get_backend(find_library=lambda name: libusb_package.find_library(name))


def _fmt_id(vid: int, pid: int) -> str:
    return f"{vid:04x}:{pid:04x}"


# ---------------------------------------------------------------------------
# Candidates found on the bus
# ---------------------------------------------------------------------------


@dataclass
class Candidate:
    """A (possibly) MTK boot-mode endpoint discovered on the system."""

    kind: str  # "usb" | "serial"
    vid: int
    pid: int
    mode: str  # "brom" | "preloader" | "fastboot" | "adb"
    path: str  # human-readable locator (usb id / COM port)
    interface: Optional[int] = None
    serial_port: Optional[str] = None

    def describe(self) -> str:
        extra = ""
        if self.interface is not None:
            extra = f" iface {self.interface}"
        if self.serial_port:
            extra = f" port {self.serial_port}"
        return f"[{self.mode}] {_fmt_id(self.vid, self.pid)}{extra} ({self.path})"


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


class BackendError(RuntimeError):
    pass


class UsbBulkBackend:
    """Bulk-endpoint transport over pyusb/libusb."""

    def __init__(self, vid: int, pid: int, interface: int = -1):
        import usb.core  # lazy import: pyusb is optional for serial-only use

        backend = get_usb_backend()
        if backend is None:
            raise BackendError(
                "libusb-1.0 not found — install it (Debian/Ubuntu: libusb-1.0-0, "
                "Windows: WinUSB via Zadig) or `pip install libusb-package`"
            )
        self._usb = usb.core
        self.vid = vid
        self.pid = pid
        self.dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
        if self.dev is None:
            raise BackendError(f"USB device {_fmt_id(vid, pid)} not found")
        try:
            self.dev.set_configuration()
        except Exception:
            pass  # already configured
        self.iface = self._pick_interface(interface)
        self._detach_kernel_driver()
        usb.util.claim_interface(self.dev, self.iface)
        eps = self._endpoints(self.iface)
        self.ep_in, self.ep_out = eps

    def _pick_interface(self, hint: int) -> int:
        import usb.util

        cfg = self.dev.get_active_configuration()
        best = -1
        for itf in cfg:
            has_in = has_out = False
            for ep in itf:
                if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                    continue
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    has_in = True
                else:
                    has_out = True
            if has_in and has_out:
                best = itf.bInterfaceNumber
                if hint == -1 or best == hint:
                    return best
        if hint != -1:
            return hint
        if best == -1:
            raise BackendError("no interface with bulk IN+OUT endpoints found")
        return best

    def _endpoints(self, iface: int):
        import usb.util

        cfg = self.dev.get_active_configuration()
        itf = cfg[(iface, 0)]
        ep_in = ep_out = None
        for ep in itf:
            if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                continue
            if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                ep_in = ep
            else:
                ep_out = ep
        if ep_in is None or ep_out is None:
            raise BackendError(f"interface {iface} lacks bulk IN+OUT endpoints")
        return ep_in, ep_out

    def _detach_kernel_driver(self):
        try:
            if self.dev.is_kernel_driver_active(self.iface):
                self.dev.detach_kernel_driver(self.iface)
        except Exception:
            pass  # not supported on this platform / not attached

    def write(self, data: bytes) -> None:
        self.ep_out.write(data, timeout=5000)

    def read(self, size: int, timeout_ms: int = 5000) -> bytes:
        try:
            return bytes(self.ep_in.read(size, timeout=timeout_ms))
        except Exception as exc:  # usb.core.USBError: timeout etc.
            name = getattr(exc, "errno", None) or str(exc)
            if "timed out" in str(exc).lower() or name in (110, 60, 10060):
                return b""
            raise

    def close(self) -> None:
        try:
            import usb.util

            usb.util.release_interface(self.dev, self.iface)
            usb.util.dispose_resources(self.dev)
        except Exception:
            pass


class SerialBackend:
    """Transport for the preloader VCOM serial port (pyserial)."""

    def __init__(self, port: str, baudrate: int = 921600):
        import serial  # lazy import

        self.ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=1,
            write_timeout=5,
            exclusive=True,
        )

    def write(self, data: bytes) -> None:
        self.ser.write(data)

    def read(self, size: int, timeout_ms: int = 5000) -> bytes:
        deadline = time.monotonic() + timeout_ms / 1000.0
        buf = b""
        old_timeout = self.ser.timeout
        try:
            while len(buf) < size:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    break
                self.ser.timeout = min(old_timeout, remain)
                chunk = self.ser.read(size - len(buf))
                if not chunk:
                    break
                buf += chunk
        finally:
            self.ser.timeout = old_timeout
        return buf

    def close(self) -> None:
        try:
            self.ser.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Scanning
# ---------------------------------------------------------------------------


def scan_usb_candidates() -> list[Candidate]:
    """Enumerate USB devices that look like MTK boot ports / fastboot / adb."""
    out: list[Candidate] = []
    try:
        import usb.core
    except ImportError:
        log.debug("pyusb not installed; skipping USB scan")
        return out

    try:
        backend = get_usb_backend()
        if backend is None:
            log.error(
                "libusb-1.0 not found — install it (Debian/Ubuntu: libusb-1.0-0, "
                "Windows: WinUSB via Zadig) or `pip install libusb-package`"
            )
            return out
        devices = list(usb.core.find(find_all=True, backend=backend))
    except Exception as exc:
        log.debug("USB enumeration failed: %s", exc)
        return out

    for dev in devices:
        vid, pid = dev.idVendor, dev.idProduct
        mode = usb_mode(vid, pid)
        if mode:
            hint = INTERFACE_HINTS.get((vid, pid), -1)
            out.append(
                Candidate(
                    kind="usb",
                    vid=vid,
                    pid=pid,
                    mode=mode,
                    path=f"usb {_fmt_id(vid, pid)}",
                    interface=hint,
                )
            )
            continue
        # look for fastboot / adb interfaces on unknown devices
        try:
            cfg = dev.get_active_configuration()
        except Exception:
            continue
        for itf in cfg:
            key = (itf.bInterfaceClass, itf.bInterfaceSubClass, itf.bInterfaceProtocol)
            if key == FASTBOOT_INTERFACE:
                out.append(
                    Candidate(
                        kind="usb", vid=vid, pid=pid, mode="fastboot",
                        path=f"usb {_fmt_id(vid, pid)}", interface=itf.bInterfaceNumber,
                    )
                )
            elif key == ADB_INTERFACE:
                out.append(
                    Candidate(
                        kind="usb", vid=vid, pid=pid, mode="adb",
                        path=f"usb {_fmt_id(vid, pid)}", interface=itf.bInterfaceNumber,
                    )
                )
    return out


def scan_serial_candidates() -> list[Candidate]:
    """Enumerate serial ports that belong to an MTK preloader VID/PID."""
    out: list[Candidate] = []
    try:
        from serial.tools import list_ports
    except ImportError:
        log.debug("pyserial not installed; skipping serial scan")
        return out

    for p in list_ports.comports():
        if p.vid is None or p.pid is None:
            continue
        mode = usb_mode(p.vid, p.pid)
        if not mode:
            continue
        out.append(
            Candidate(
                kind="serial",
                vid=p.vid,
                pid=p.pid,
                mode="preloader",
                path=f"serial {p.device}",
                serial_port=p.device,
            )
        )
    return out


def scan() -> list[Candidate]:
    return scan_usb_candidates() + scan_serial_candidates()


# ---------------------------------------------------------------------------
# MTK byte transport
# ---------------------------------------------------------------------------


class MTKTransportError(RuntimeError):
    pass


class MTKTransport:
    """Handshake + framed byte I/O shared by BROM and preloader modes."""

    def __init__(self, backend):
        self.backend = backend

    # -- raw I/O ------------------------------------------------------------

    def write(self, data: bytes) -> None:
        self.backend.write(data)

    def read(self, size: int, timeout_ms: int = 5000) -> bytes:
        return self.backend.read(size, timeout_ms)

    def read_exact(self, size: int, timeout_ms: int = 5000) -> bytes:
        deadline = time.monotonic() + timeout_ms / 1000.0
        buf = b""
        while len(buf) < size:
            remain_ms = int((deadline - time.monotonic()) * 1000)
            if remain_ms <= 0:
                raise MTKTransportError(
                    f"timeout: wanted {size} bytes, got {len(buf)}"
                )
            chunk = self.read(size - len(buf), timeout_ms=max(remain_ms, 1))
            if not chunk:
                continue
            buf += chunk
        return buf

    # -- handshake ----------------------------------------------------------

    def handshake(self, tries: int = 100, timeout_ms: int = 500) -> bool:
        """Sync with the device using the A0 0A 50 05 ping sequence.

        The device echoes every byte either inverted (UART-style preloader)
        or unmodified (USB BootROM). Both dialects are accepted.
        """
        for attempt in range(tries):
            for b in HANDSHAKE_SEQ:
                self.write(bytes([b]))
                echo = self.read(1, timeout_ms=timeout_ms)
                if not echo:
                    break  # restart the sequence
                if echo[0] in (b, (~b) & 0xFF):
                    continue
                break  # garbage; restart
            else:
                log.debug("handshake OK on attempt %d", attempt + 1)
                return True
            time.sleep(0.01)
        return False

    # -- command framing ----------------------------------------------------

    def echo(self, data: bytes, timeout_ms: int = 5000) -> bool:
        """Write `data` and verify the device echoes it back unchanged."""
        self.write(data)
        got = self.read_exact(len(data), timeout_ms=timeout_ms)
        if got != data:
            raise MTKTransportError(
                f"echo mismatch: sent {data.hex()}, got {got.hex()}"
            )
        return True

    # -- typed reads (big-endian, per the bootrom protocol) -----------------

    def rbyte(self, count: int = 1) -> bytes:
        return self.read_exact(count)

    def rword(self, count: int = 1, little: bool = False) -> int | tuple:
        fmt = ("<" if little else ">") + "H" * count
        data = unpack(fmt, self.read_exact(2 * count))
        return data[0] if count == 1 else data

    def rdword(self, count: int = 1, little: bool = False) -> int | tuple:
        fmt = ("<" if little else ">") + "I" * count
        data = unpack(fmt, self.read_exact(4 * count))
        return data[0] if count == 1 else data

    def close(self) -> None:
        try:
            self.backend.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

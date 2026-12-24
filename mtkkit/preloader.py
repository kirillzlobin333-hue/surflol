"""MediaTek BootROM / preloader command layer.

Implements the documented bootrom serial command set (0xD0..0xFF family):
chip identification, security config query and 32-bit memory access.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from struct import pack, unpack
from typing import Optional

from .devices import describe as describe_chip
from .transport import MTKTransport

log = logging.getLogger("mtkkit.preloader")


class PreloaderError(RuntimeError):
    pass


# Command bytes (bootrom serial protocol)
class Cmd:
    READ16 = 0xD0
    READ32 = 0xD1
    WRITE16 = 0xD2
    WRITE32 = 0xD4
    JUMP_DA = 0xD5
    JUMP_BL = 0xD6
    SEND_DA = 0xD7
    GET_TARGET_CONFIG = 0xD8
    GET_ME_ID = 0xE1
    GET_SOC_ID = 0xE7
    GET_PL_CAP = 0xFB
    GET_HW_SW_VER = 0xFC
    GET_HW_CODE = 0xFD
    GET_BL_VER = 0xFE
    GET_VERSION = 0xFF


# target_config bits
TARGET_BITS = {
    0x001: "SBC (signed boot)",
    0x002: "SLA (serial link auth)",
    0x004: "DAA (download agent auth)",
    0x008: "SWJTAG",
    0x010: "EPP_PARAM",
    0x020: "root cert required",
    0x040: "mem read auth",
    0x080: "mem write auth",
    0x100: "cmd 0xC8 blocked",
}

# preloader capability bits (GET_PL_CAP)
PL_CAP_BITS = {
    0x1: "xflash",
    0x2: "meid",
    0x4: "socid",
}


@dataclass
class DeviceInfo:
    hwcode: int = 0
    hwver: int = 0
    hw_sub_code: int = 0
    swver: int = 0
    blver: int = -1
    bromver: int = -1
    is_brom: Optional[bool] = None
    target_config: int = 0
    pl_cap: tuple = ()
    meid: Optional[bytes] = None
    socid: Optional[bytes] = None

    @property
    def soc(self) -> str:
        return describe_chip(self.hwcode)

    @property
    def auth(self) -> dict:
        tc = self.target_config
        return {name: bool(tc & bit) for bit, name in TARGET_BITS.items()}

    def summary(self) -> str:
        lines = [
            f"SoC:            {self.soc}",
            f"HW version:     {self.hwver:#x} (subcode {self.hw_sub_code:#x})",
            f"SW version:     {self.swver:#x}",
        ]
        if self.blver >= 0:
            lines.append(f"BootROM ver:    {self.blver}" if self.is_brom else f"Bootloader ver: {self.blver}")
        if self.target_config:
            flags = ", ".join(n for n, on in self.auth.items() if on) or "none"
            lines.append(f"Target config:  {self.target_config:#x} [{flags}]")
        if self.pl_cap:
            cap0 = self.pl_cap[0]
            caps = ", ".join(name for bit, name in PL_CAP_BITS.items() if cap0 & bit) or "none"
            lines.append(f"Preloader caps: [{caps}]")
        if self.meid:
            lines.append(f"ME ID:          {self.meid.hex()}")
        if self.socid:
            lines.append(f"SoC ID:         {self.socid.hex()}")
        from .devices import popular_models

        models = popular_models(self.hwcode)
        if models:
            lines.append(f"Similar phones: {models}")
        return "\n".join(lines)


class Preloader:
    """High-level BROM/preloader session."""

    def __init__(self, transport: MTKTransport):
        self.t = transport
        self.info = DeviceInfo()

    # -- low level helpers --------------------------------------------------

    def _cmd(self, cmd: int, timeout_ms: int = 5000) -> None:
        self.t.echo(bytes([cmd]), timeout_ms=timeout_ms)

    def _echo_payload(self, payload: bytes) -> None:
        self.t.echo(payload)

    def _status(self, little: bool = False) -> int:
        st = self.t.rword(little=little)
        if st > 0xFF:
            raise PreloaderError(f"device returned error status {st:#06x}")
        return st

    # -- identification -----------------------------------------------------

    def get_hw_code(self) -> tuple[int, int]:
        """GET_HW_CODE (0xFD) -> (hwcode, hwver)."""
        self._cmd(Cmd.GET_HW_CODE)
        val = self.t.rdword()
        hwcode = (val >> 16) & 0xFFFF
        hwver = val & 0xFFFF
        self.info.hwcode, self.info.hwver = hwcode, hwver
        return hwcode, hwver

    def get_hw_sw_ver(self) -> tuple[int, int, int, int]:
        """GET_HW_SW_VER (0xFC) -> (hw_sub_code, hwver, swver, extra)."""
        self._cmd(Cmd.GET_HW_SW_VER)
        res = unpack(">HHHH", self.t.read_exact(8))
        self.info.hw_sub_code, self.info.hwver, self.info.swver = res[0], res[1], res[2]
        return res

    def get_target_config(self) -> int:
        """GET_TARGET_CONFIG (0xD8): 4-byte config + 2-byte status."""
        self._cmd(Cmd.GET_TARGET_CONFIG)
        raw = self.t.read_exact(6)
        target_config, status = unpack(">IH", raw)
        if status > 0xFF:
            raise PreloaderError(f"get_target_config failed: {status:#06x}")
        self.info.target_config = target_config
        return target_config

    def get_pl_cap(self) -> tuple[int, int]:
        """GET_PL_CAP (0xFB): preloader capability words."""
        self._cmd(Cmd.GET_PL_CAP)
        caps = unpack(">II", self.t.read_exact(8))
        self.info.pl_cap = caps
        return caps

    def get_bl_ver(self) -> int:
        """GET_BL_VER (0xFE). Echoed response byte means BootROM mode."""
        self.t.write(bytes([Cmd.GET_BL_VER]))
        res = self.t.read_exact(1)
        if res[0] == Cmd.GET_BL_VER:
            self.info.is_brom = True
        self.info.blver = res[0]
        return res[0]

    def get_brom_ver(self) -> int:
        """GET_VERSION (0xFF)."""
        self.t.write(bytes([Cmd.GET_VERSION]))
        res = self.t.read_exact(1)
        self.info.bromver = res[0]
        return res[0]

    def _get_id(self, cmd: int) -> Optional[bytes]:
        """GET_ME_ID (0xE1) / GET_SOC_ID (0xE7): u32be length, data, u16le status."""
        self.t.write(bytes([cmd]))
        echo = self.t.read_exact(1)
        if echo[0] != cmd:
            raise PreloaderError(f"id command {cmd:#04x} not accepted")
        length = unpack(">I", self.t.read_exact(4))[0]
        if length == 0 or length > 0x1000:
            raise PreloaderError(f"implausible id length {length}")
        data = self.t.read_exact(length)
        status = self.t.rword(little=True)
        if status != 0:
            raise PreloaderError(f"id read failed: {status:#06x}")
        return data

    def get_me_id(self) -> Optional[bytes]:
        try:
            self.info.meid = self._get_id(Cmd.GET_ME_ID)
        except PreloaderError as exc:
            log.debug("ME ID unavailable: %s", exc)
        return self.info.meid

    def get_soc_id(self) -> Optional[bytes]:
        try:
            self.info.socid = self._get_id(Cmd.GET_SOC_ID)
        except PreloaderError as exc:
            log.debug("SoC ID unavailable: %s", exc)
        return self.info.socid

    # -- memory access ------------------------------------------------------

    def read32(self, addr: int, count: int = 1) -> list[int]:
        """READ32 (0xD1): read `count` big-endian dwords from `addr`."""
        self._cmd(Cmd.READ32)
        self._echo_payload(pack(">I", addr))
        self._echo_payload(pack(">I", count))
        self._status()
        values = list(self.t.rdword(count=count)) if count > 1 else [self.t.rdword()]
        self._status()
        return values

    def write32(self, addr: int, values) -> bool:
        """WRITE32 (0xD4): write dwords to `addr`."""
        if isinstance(values, int):
            values = [values]
        self._cmd(Cmd.WRITE32)
        self._echo_payload(pack(">I", addr))
        self._echo_payload(pack(">I", len(values)))
        self._status()
        for v in values:
            self._echo_payload(pack(">I", v & 0xFFFFFFFF))
        self._status()
        return True

    # -- session management -------------------------------------------------

    def identify(self, deep: bool = True) -> DeviceInfo:
        """Run the identification sequence and fill in `self.info`."""
        self.get_hw_code()
        # A GET_BL_VER echo of the command byte identifies BootROM vs preloader.
        self.get_bl_ver()
        try:
            self.get_target_config()
        except PreloaderError as exc:
            log.debug("target config unavailable: %s", exc)
        if deep and self.info.is_brom is not False:
            self.get_hw_sw_ver()
            try:
                self.get_pl_cap()
            except PreloaderError as exc:
                log.debug("pl cap unavailable: %s", exc)
            self.get_me_id()
            self.get_soc_id()
        return self.info

    def close(self) -> None:
        self.t.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def open_session(candidate=None, timeout_s: float = 30.0) -> Preloader:
    """Find an MTK boot device, handshake and return a session.

    If `candidate` is None every known USB/serial MTK port is tried.
    """
    from . import transport as T

    if candidate is None:
        candidates = T.scan()
    else:
        candidates = [candidate]
    mtk_candidates = [c for c in candidates if c.mode in ("brom", "preloader")]
    if not mtk_candidates:
        raise PreloaderError(
            "no MediaTek boot device found — power off the phone and connect "
            "it over USB (hold Vol+ / Vol- for BROM mode)"
        )

    deadline = __import__("time").monotonic() + timeout_s
    last_err = None
    while __import__("time").monotonic() < deadline:
        for cand in mtk_candidates:
            backend = None
            try:
                if cand.kind == "usb":
                    backend = T.UsbBulkBackend(cand.vid, cand.pid, cand.interface or -1)
                else:
                    backend = T.SerialBackend(cand.serial_port)
                tr = T.MTKTransport(backend)
                if not tr.handshake():
                    tr.close()
                    continue
                log.info("handshake OK on %s", cand.describe())
                return Preloader(tr)
            except (T.BackendError, T.MTKTransportError, OSError) as exc:
                last_err = exc
                if backend is not None:
                    try:
                        backend.close()
                    except Exception:
                        pass
        __import__("time").sleep(0.5)
    raise PreloaderError(f"handshake failed: {last_err or 'no device responded'}")

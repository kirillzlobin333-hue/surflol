"""Unit tests for the preloader protocol layer (scripted transport)."""

import struct
import unittest

from mtkkit.preloader import Cmd, Preloader
from mtkkit.transport import HANDSHAKE_SEQ, MTKTransport


class ScriptedBackend:
    """Backend replaying a canned byte stream and recording writes."""

    def __init__(self, responses: bytes = b""):
        self.buf = bytearray(responses)
        self.written = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written += data

    def read(self, size: int, timeout_ms: int = 5000) -> bytes:
        out = bytes(self.buf[:size])
        del self.buf[:size]
        return out

    def close(self) -> None:
        self.closed = True


def be16(v):
    return struct.pack(">H", v)


def be32(v):
    return struct.pack(">I", v)


class HandshakeTests(unittest.TestCase):
    def test_handshake_complement_echo(self):
        # UART-style device: echoes the bitwise complement of each byte
        stream = bytes((~b) & 0xFF for b in HANDSHAKE_SEQ)
        tr = MTKTransport(ScriptedBackend(stream))
        self.assertTrue(tr.handshake(tries=1))

    def test_handshake_same_byte_echo(self):
        # USB BootROM style: echoes the identical byte
        tr = MTKTransport(ScriptedBackend(HANDSHAKE_SEQ))
        self.assertTrue(tr.handshake(tries=1))

    def test_handshake_garbage_fails(self):
        tr = MTKTransport(ScriptedBackend(b"\x00" * 32))
        self.assertFalse(tr.handshake(tries=2))

    def test_echo_verifies_payload(self):
        be = ScriptedBackend(b"\xd1\xfd")
        tr = MTKTransport(be)
        self.assertTrue(tr.echo(b"\xd1\xfd"))
        self.assertEqual(bytes(be.written), b"\xd1\xfd")

    def test_echo_mismatch_raises(self):
        tr = MTKTransport(ScriptedBackend(b"\xd1\xfe"))
        with self.assertRaises(Exception):
            tr.echo(b"\xd1\xfd")


class IdentTests(unittest.TestCase):
    def test_get_hw_code(self):
        stream = b"\xfd" + be32((0x0766 << 16) | 0x8A00)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        hwcode, hwver = pl.get_hw_code()
        self.assertEqual(hwcode, 0x0766)
        self.assertEqual(hwver, 0x8A00)

    def test_get_target_config(self):
        stream = b"\xd8" + be32(0x0045) + be16(0)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        tc = pl.get_target_config()
        self.assertEqual(tc, 0x0045)
        auth = pl.info.auth
        self.assertTrue(auth["SBC (signed boot)"])
        self.assertTrue(auth["DAA (download agent auth)"])
        self.assertFalse(auth["SLA (serial link auth)"])

    def test_get_hw_sw_ver(self):
        stream = b"\xfc" + be16(0x01) + be16(0xCA00) + be16(0x22) + be16(0)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        sub, hw, sw, extra = pl.get_hw_sw_ver()
        self.assertEqual((sub, hw, sw), (1, 0xCA00, 0x22))

    def test_get_me_id(self):
        meid = b"\x01\x02\x03\x04\x05\x06\x07\x08"
        stream = bytes([Cmd.GET_ME_ID]) + be32(len(meid)) + meid + struct.pack("<H", 0)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        self.assertEqual(pl.get_me_id(), meid)

    def test_get_me_id_error_status(self):
        stream = bytes([Cmd.GET_ME_ID]) + be32(4) + b"\x00" * 4 + struct.pack("<H", 0x703A)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        self.assertIsNone(pl.get_me_id())

    def test_bl_ver_detects_brom(self):
        pl = Preloader(MTKTransport(ScriptedBackend(b"\xfe")))
        self.assertEqual(pl.get_bl_ver(), 0xFE)
        self.assertTrue(pl.info.is_brom)


class MemoryTests(unittest.TestCase):
    def test_read32_framing(self):
        addr = 0x80000000
        value = 0xDEADBEEF
        stream = (
            bytes([Cmd.READ32])
            + be32(addr)        # echoed address
            + be32(1)           # echoed count
            + be16(0)           # status
            + be32(value)       # data
            + be16(0)           # trailing status
        )
        be = ScriptedBackend(stream)
        pl = Preloader(MTKTransport(be))
        self.assertEqual(pl.read32(addr), [value])
        # verify what actually went over the wire
        self.assertEqual(
            bytes(be.written),
            bytes([Cmd.READ32]) + be32(addr) + be32(1),
        )

    def test_read32_multi(self):
        stream = (
            bytes([Cmd.READ32]) + be32(0x1000) + be32(2)
            + be16(0) + be32(1) + be32(2) + be16(0)
        )
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        self.assertEqual(pl.read32(0x1000, 2), [1, 2])

    def test_read32_error_status_raises(self):
        stream = bytes([Cmd.READ32]) + be32(0x1000) + be32(1) + be16(0x703A)
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        with self.assertRaises(Exception):
            pl.read32(0x1000)

    def test_write32_framing(self):
        addr = 0xA01C0108
        stream = (
            bytes([Cmd.WRITE32]) + be32(addr) + be32(2)
            + be16(0)                # status
            + be32(0x11) + be32(0x22)  # echoed values
            + be16(0)                # trailing status
        )
        be = ScriptedBackend(stream)
        pl = Preloader(MTKTransport(be))
        self.assertTrue(pl.write32(addr, [0x11, 0x22]))
        self.assertEqual(
            bytes(be.written),
            bytes([Cmd.WRITE32]) + be32(addr) + be32(2) + be32(0x11) + be32(0x22),
        )


class IdentifyTests(unittest.TestCase):
    def test_identify_full(self):
        meid = b"\xAA" * 16
        socid = b"\xBB" * 8
        stream = b"".join([
            bytes([Cmd.GET_HW_CODE]) + be32((0x0707 << 16) | 0x8A00),
            b"\xfe",  # GET_BL_VER reply == cmd -> BootROM
            bytes([Cmd.GET_TARGET_CONFIG]) + be32(0x25) + be16(0),
            bytes([Cmd.GET_HW_SW_VER]) + be16(2) + be16(0x8A00) + be16(0x22) + be16(0),
            bytes([Cmd.GET_PL_CAP]) + be32(0x3) + be32(0),
            bytes([Cmd.GET_ME_ID]) + be32(len(meid)) + meid + struct.pack("<H", 0),
            bytes([Cmd.GET_SOC_ID]) + be32(len(socid)) + socid + struct.pack("<H", 0),
        ])
        pl = Preloader(MTKTransport(ScriptedBackend(stream)))
        info = pl.identify()
        self.assertEqual(info.hwcode, 0x0707)
        self.assertEqual(info.swver, 0x22)
        self.assertTrue(info.is_brom)
        self.assertEqual(info.meid, meid)
        self.assertEqual(info.socid, socid)
        self.assertIn("0x0707", info.summary())  # summary always names the hwcode


if __name__ == "__main__":
    unittest.main()

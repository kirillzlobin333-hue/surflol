"""Unit tests for the pure-Python fastboot client (fake endpoints)."""

import unittest

from mtkkit.fastboot import Fastboot, FastbootError, parse_response


class FakeEps:
    """Endpoints that replay one canned response packet per read call."""

    def __init__(self, responses):
        self.rx = list(responses)
        self.tx = []

    def write(self, data, timeout=None):
        self.tx.append(bytes(data))

    def read(self, size, timeout=None):
        if not self.rx:
            return b""
        msg = self.rx.pop(0)
        return msg[:size]


def make_fb(responses, cache_max_download=True):
    eps = FakeEps(responses)
    fb = Fastboot(dev=None, ep_in=eps, ep_out=eps, iface=0)
    if cache_max_download:
        fb._max_download = 0x20000000
    return fb, eps


class ParseTests(unittest.TestCase):
    def test_parse_okay(self):
        r = parse_response(b"OKAYhello")
        self.assertEqual(r.status, "OKAY")
        self.assertEqual(r.payload, "hello")

    def test_parse_fail(self):
        r = parse_response(b"FAILpermission denied")
        self.assertEqual(r.status, "FAIL")
        self.assertIn("permission", r.payload)

    def test_parse_data(self):
        r = parse_response(b"DATA00000100")
        self.assertEqual((r.status, r.payload), ("DATA", "00000100"))

    def test_short_response(self):
        with self.assertRaises(FastbootError):
            parse_response(b"OK")

    def test_unknown_status(self):
        with self.assertRaises(FastbootError):
            parse_response(b"WHATever")


class CommandTests(unittest.TestCase):
    def test_command_with_info_lines(self):
        fb, eps = make_fb([b"INFOline one", b"INFOline two", b"OKAYdone"])
        seen = []
        r = fb.command("getvar:all", on_info=seen.append)
        self.assertEqual(r.payload, "done")
        self.assertEqual(seen, ["line one", "line two"])
        self.assertEqual(eps.tx, [b"getvar:all"])

    def test_command_fail_raises(self):
        fb, _ = make_fb([b"FAILnope"])
        with self.assertRaises(FastbootError):
            fb.command("flash:boot")

    def test_command_too_long(self):
        fb, _ = make_fb([])
        with self.assertRaises(FastbootError):
            fb.command("x" * 100)

    def test_getvar(self):
        fb, _ = make_fb([b"OKAYredfin"])
        self.assertEqual(fb.getvar("product"), "redfin")

    def test_getvar_all(self):
        fb, _ = make_fb([b"INFOproduct: foo", b"INFOunlocked: yes", b"OKAY"])
        d = fb.getvar_all()
        self.assertEqual(d, {"product": "foo", "unlocked": "yes"})


class DownloadTests(unittest.TestCase):
    def test_download_flow(self):
        fb, eps = make_fb([b"DATA00000008", b"OKAY"])
        data = b"\x01\x02\x03\x04\x05\x06\x07\x08"
        fb.download(data)
        self.assertEqual(eps.tx[0], b"download:00000008")
        self.assertEqual(eps.tx[1], data)

    def test_download_refused(self):
        fb, _ = make_fb([b"FAILtoo large"])
        with self.assertRaises(FastbootError):
            fb.download(b"\x00" * 4)

    def test_download_too_big_for_device(self):
        fb, _ = make_fb([b"OKAY00000004"])
        fb._max_download = 4
        with self.assertRaises(FastbootError):
            fb.download(b"\x00" * 8)

    def test_flash_flow(self):
        fb, eps = make_fb([b"DATA00000004", b"OKAY", b"OKAY"])
        fb.flash("boot", b"\x11\x22\x33\x44")
        self.assertEqual(eps.tx[0], b"download:00000004")
        self.assertEqual(eps.tx[1], b"\x11\x22\x33\x44")
        self.assertEqual(eps.tx[2], b"flash:boot")

    def test_slot_suffix_ab(self):
        fb, _ = make_fb([b"OKAY2", b"OKAYb"])
        self.assertEqual(fb.slot_suffix(), "_b")

    def test_slot_suffix_non_ab(self):
        fb, _ = make_fb([b"OKAY0"])
        self.assertEqual(fb.slot_suffix(), "")

    def test_reboot_command_mapping(self):
        fb, eps = make_fb([b"OKAY"])
        fb.reboot("bootloader")
        self.assertEqual(eps.tx, [b"reboot-bootloader"])

    def test_max_download_size(self):
        fb, eps = make_fb([b"OKAY01000000"], cache_max_download=False)
        self.assertEqual(fb.max_download_size(), 0x01000000)
        self.assertEqual(eps.tx, [b"getvar:max-download-size"])


if __name__ == "__main__":
    unittest.main()

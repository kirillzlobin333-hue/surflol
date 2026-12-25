"""Tests for the device passport and compatibility check (read-only)."""

import unittest

from mtkkit import phoneinfo

BATTERY_OUT = """Current Battery Service state:
  AC powered: false
  USB powered: true
  status: 2
  health: 2
  level: 87
  scale: 100
"""


class FakeAdb:
    def __init__(self, props=None, battery=BATTERY_OUT, su=""):
        self.props = props or {}
        self.battery = battery
        self.su = su

    def getprop(self, name):
        return self.props.get(name, "")

    def shell(self, *args, **kw):
        if args[:2] == ("dumpsys", "battery"):
            return self.battery
        if args[:2] == ("wm", "size"):
            return "Physical size: 720x1520"
        if args[:2] == ("which", "su"):
            return self.su
        return ""


class BatteryTests(unittest.TestCase):
    def test_level_parsed(self):
        self.assertEqual(phoneinfo.battery_level(FakeAdb()), 87)

    def test_level_unknown_when_broken(self):
        class Broken:
            def shell(self, *a, **kw):
                raise RuntimeError("no adb")
        self.assertIsNone(phoneinfo.battery_level(Broken()))

    def test_status_wording(self):
        self.assertEqual(phoneinfo.battery_status(FakeAdb()), "заряжается")


class PassportTests(unittest.TestCase):
    def test_passport_has_key_rows(self):
        adb = FakeAdb(props={
            "ro.product.model": "KSA-LX2",
            "ro.product.brand": "HONOR",
            "ro.build.version.release": "9",
            "ro.build.version.security_patch": "2021-05-01",
            "ro.board.platform": "mt6761",
            "ro.product.cpu.abi": "arm64-v8a",
            "ro.boot.flash.locked": "0",
        })
        rows = dict(phoneinfo.device_passport(adb))
        self.assertIn("HONOR", rows["Модель"])
        self.assertEqual(rows["Android"], "9")
        self.assertEqual(rows["Процессор"], "mt6761")
        self.assertEqual(rows["Загрузчик"], "разблокирован ✓")
        self.assertIn("87%", rows["Заряд батареи"])
        self.assertEqual(rows["Экран"], "720x1520")


class CompatibilityTests(unittest.TestCase):
    def test_honor_8s_chip_is_supported(self):
        adb = FakeAdb(props={"ro.board.platform": "mt6761"})
        ok, text = phoneinfo.compatibility(adb)
        self.assertTrue(ok)
        self.assertIn("MT6761", text)
        self.assertIn("Honor 8S", text)

    def test_snapdragon_is_honestly_refused(self):
        adb = FakeAdb(props={"ro.board.platform": "sm6150"})
        ok, text = phoneinfo.compatibility(adb)
        self.assertFalse(ok)
        self.assertIn("не MediaTek", text)

    def test_unknown_chip_is_honest(self):
        adb = FakeAdb(props={"ro.board.platform": "mt9999"})
        ok, text = phoneinfo.compatibility(adb)
        self.assertFalse(ok)
        self.assertIn("не найден в базе", text)

    def test_no_phone_is_honest(self):
        ok, text = phoneinfo.compatibility(FakeAdb(props={}))
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()

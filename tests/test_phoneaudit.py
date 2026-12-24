"""Unit tests for the Android security audit (fake adb)."""

import unittest
from datetime import date, timedelta

from mtkkit import phoneaudit


class FakeAdb:
    """Scripted adb: getprop/shell answers from dictionaries."""

    def __init__(self, props=None, shells=None):
        self.props = props or {}
        self.shells = shells or {}

    def getprop(self, name):
        return self.props.get(name)

    def shell(self, *args):
        return self.shells.get(args)


def good_props():
    return {
        "ro.build.version.security_patch":
            (date.today() - timedelta(days=30)).isoformat(),
        "ro.build.version.release": "14",
        "ro.secure": "1",
        "ro.debuggable": "0",
        "ro.boot.verifiedbootstate": "green",
        "ro.crypto.state": "encrypted",
        "service.adb.tcp.port": "",
    }


def good_shells():
    return {
        ("getenforce",): "Enforcing",
        ("settings", "get", "global", "adb_enabled"): "0",
        ("settings", "get", "global", "development_settings_enabled"): "0",
        ("locksettings", "get-disabled"): "false",
        ("which", "su"): "",
    }


class AuditTests(unittest.TestCase):
    def _by_name(self, results):
        return {r.name: r for r in results}

    def test_healthy_phone(self):
        adb = FakeAdb(good_props(), good_shells())
        results = phoneaudit.run_audit(adb)
        by = self._by_name(results)
        self.assertEqual(by["Обновления безопасности"].status, "ok")
        self.assertEqual(by["Версия Android"].status, "ok")
        self.assertEqual(by["Защита системы (ro.secure)"].status, "ok")
        self.assertEqual(by["Отладка по USB"].status, "ok")
        self.assertEqual(by["Шифрование данных"].status, "ok")
        self.assertEqual(by["Блокировка экрана"].status, "ok")
        self.assertEqual(by["Root-доступ (su)"].status, "ok")
        self.assertNotIn("adb over TCP", " ".join(by))
        self.assertIn("Всё в порядке", phoneaudit.summarize(results))

    def test_old_patch_is_fail(self):
        props = good_props()
        props["ro.build.version.security_patch"] = \
            (date.today() - timedelta(days=500)).isoformat()
        results = phoneaudit.run_audit(FakeAdb(props, good_shells()))
        by = self._by_name(results)
        self.assertEqual(by["Обновления безопасности"].status, "fail")
        self.assertIn("серьёзных проблем", phoneaudit.summarize(results))

    def test_debuggable_build_is_fail(self):
        props = good_props()
        props["ro.debuggable"] = "1"
        results = phoneaudit.run_audit(FakeAdb(props, good_shells()))
        by = self._by_name(results)
        self.assertEqual(by["Отладочная сборка (ro.debuggable)"].status, "fail")

    def test_adb_over_tcp_is_fail(self):
        props = good_props()
        props["service.adb.tcp.port"] = "5555"
        results = phoneaudit.run_audit(FakeAdb(props, good_shells()))
        by = self._by_name(results)
        self.assertEqual(by["Отладка по сети (adb over TCP)"].status, "fail")

    def test_weak_things_are_warn(self):
        props = good_props()
        props["ro.build.version.release"] = "10"
        props["ro.boot.verifiedbootstate"] = "orange"
        props["ro.crypto.state"] = "unencrypted"
        shells = good_shells()
        shells[("getenforce",)] = "Permissive"
        shells[("settings", "get", "global", "adb_enabled")] = "1"
        shells[("locksettings", "get-disabled")] = "true"
        results = phoneaudit.run_audit(FakeAdb(props, shells))
        by = self._by_name(results)
        self.assertEqual(by["Версия Android"].status, "warn")
        self.assertEqual(by["Защита SELinux"].status, "warn")
        self.assertEqual(by["Отладка по USB"].status, "warn")
        self.assertEqual(by["Целостность прошивки (Verified Boot)"].status, "warn")
        self.assertEqual(by["Шифрование данных"].status, "warn")
        self.assertEqual(by["Блокировка экрана"].status, "warn")

    def test_missing_props_do_not_crash(self):
        adb = FakeAdb({}, {})
        results = phoneaudit.run_audit(adb)
        self.assertTrue(results)
        self.assertTrue(any(r.status == "info" for r in results))


if __name__ == "__main__":
    unittest.main()

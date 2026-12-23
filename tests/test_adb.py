"""Unit tests for the adb wrapper (fake process runner)."""

import subprocess
import unittest
from unittest import mock

from mtkkit.adb import Adb, AdbError, ADB_DOCS, try_adb


def fake_result(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["adb"], returncode, stdout, stderr)


class AdbDiscoveryTests(unittest.TestCase):
    def test_missing_adb_raises(self):
        with mock.patch("mtkkit.adb.shutil.which", return_value=None):
            with self.assertRaises(AdbError) as ctx:
                Adb()
        self.assertIn("platform-tools", str(ctx.exception))
        self.assertIsNone(try_adb())

    def test_adb_docs_link(self):
        self.assertIn("platform-tools", ADB_DOCS)


class AdbRunTests(unittest.TestCase):
    def setUp(self):
        with mock.patch("mtkkit.adb.shutil.which", return_value="/usr/bin/adb"):
            self.adb = Adb()

    def test_devices_parsing(self):
        out = "List of devices attached\nSERIAL1\tdevice\nSERIAL2\toffline\n"
        with mock.patch.object(self.adb, "run", return_value=fake_result(out)):
            self.assertEqual(self.adb.devices(),
                             {"SERIAL1": "device", "SERIAL2": "offline"})
            self.assertEqual(self.adb.state(), "device")

    def test_state_none(self):
        with mock.patch.object(self.adb, "run", return_value=fake_result(
                "List of devices attached\n")):
            self.assertEqual(self.adb.state(), "none")
            self.assertFalse(self.adb.is_ready())

    def test_reboot_target(self):
        with mock.patch.object(self.adb, "run", return_value=fake_result()) as run:
            self.adb.reboot("bootloader")
        self.assertEqual(run.call_args[0], ("reboot", "bootloader"))

    def test_reboot_failure_raises(self):
        with mock.patch.object(self.adb, "run",
                               return_value=fake_result(stderr="no device", returncode=1)):
            with self.assertRaises(AdbError):
                self.adb.reboot()

    def test_push_failure_raises(self):
        with mock.patch.object(self.adb, "run",
                               return_value=fake_result(stderr="boom", returncode=1)):
            with self.assertRaises(AdbError):
                self.adb.push("a", "b")

    def test_install_success(self):
        with mock.patch.object(self.adb, "run",
                               return_value=fake_result(stdout="Success\n")):
            self.adb.install("app.apk")

    def test_install_failure_raises(self):
        with mock.patch.object(self.adb, "run",
                               return_value=fake_result(stdout="Failure [x]\n")):
            with self.assertRaises(AdbError):
                self.adb.install("app.apk")


if __name__ == "__main__":
    unittest.main()

"""Tests for the desktop shortcut creator (mocked PowerShell)."""

import unittest
from unittest import mock

from mtkkit import shortcut


class ShortcutTests(unittest.TestCase):
    def test_refuses_non_windows(self):
        with mock.patch.object(shortcut.sys, "platform", "linux"):
            with self.assertRaises(OSError):
                shortcut.create_desktop_shortcut("/tmp/x")

    def test_target_depends_on_platform(self):
        with mock.patch.object(shortcut.sys, "platform", "win32"):
            self.assertTrue(shortcut.shortcut_target("D:\\p").endswith("surflol.exe"))
        with mock.patch.object(shortcut.sys, "platform", "linux"):
            self.assertTrue(shortcut.shortcut_target("/p").endswith("run.sh"))

    def test_builds_correct_powershell_command(self):
        fake = mock.Mock(returncode=0, stderr="",
                         stdout="C:\\Users\\X\\Desktop\\surflol.lnk\r\n")
        with mock.patch.object(shortcut.sys, "platform", "win32"), \
             mock.patch.object(shortcut.subprocess, "run", return_value=fake) as run:
            path = shortcut.create_desktop_shortcut("D:\\surflol-prog")
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[0], "powershell")
        script = cmd[-1]
        self.assertIn("CreateShortcut", script)
        self.assertIn("surflol.lnk", script)
        self.assertIn("surflol.exe", script)
        self.assertIn("IconLocation", script)      # kitten icon on the shortcut
        self.assertIn("WorkingDirectory", script)
        # desktop path comes from the OS (handles OneDrive redirection)
        self.assertIn("GetFolderPath('Desktop')", script)
        self.assertEqual(path, "C:\\Users\\X\\Desktop\\surflol.lnk")

    def test_powershell_failure_raises(self):
        fake = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(shortcut.sys, "platform", "win32"), \
             mock.patch.object(shortcut.subprocess, "run", return_value=fake):
            with self.assertRaises(OSError):
                shortcut.create_desktop_shortcut("D:\\p")


if __name__ == "__main__":
    unittest.main()

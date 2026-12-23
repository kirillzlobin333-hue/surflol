"""Unit tests for the safe self-delete module."""

import os
import tempfile
import unittest
from unittest import mock

from mtkkit import selfdelete


def make_program_dir(tmp):
    d = os.path.join(tmp, "prog")
    os.makedirs(os.path.join(d, "mtkkit"))
    open(os.path.join(d, "mtkkit", "gui.py"), "w").close()
    open(os.path.join(d, "run.bat"), "w").close()
    return d


class SafetyTests(unittest.TestCase):
    def test_valid_program_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = make_program_dir(tmp)
            self.assertTrue(selfdelete.is_safe_program_dir(d))

    def test_empty_dir_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(selfdelete.is_safe_program_dir(tmp))

    def test_missing_launcher_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = os.path.join(tmp, "prog")
            os.makedirs(os.path.join(d, "mtkkit"))
            open(os.path.join(d, "mtkkit", "gui.py"), "w").close()
            self.assertFalse(selfdelete.is_safe_program_dir(d))

    def test_system_dirs_refused(self):
        for bad in ("/", "C:\\", os.path.expanduser("~"), ""):
            self.assertFalse(selfdelete.is_safe_program_dir(bad), bad)

    def test_installed_via_pip_detects_site_packages(self):
        self.assertFalse(selfdelete.installed_via_pip())
        fake = os.path.join(os.sep, "usr", "lib", "site-packages", "mtkkit", "selfdelete.py")
        with mock.patch.object(selfdelete, "__file__", fake):
            self.assertTrue(selfdelete.installed_via_pip())


class ScheduleTests(unittest.TestCase):
    def test_refuses_unsafe_dir(self):
        with self.assertRaises(ValueError):
            selfdelete.schedule_delete("/")

    def test_spawns_detached_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = make_program_dir(tmp)
            with mock.patch.object(selfdelete.subprocess, "Popen") as popen:
                script = selfdelete.schedule_delete(d)
            popen.assert_called_once()
            self.assertTrue(os.path.isfile(script))
            content = open(script, encoding="cp866").read() \
                if script.endswith(".bat") else open(script, encoding="utf-8").read()
            self.assertIn("rm" if not script.endswith(".bat") else "rmdir", content)
            self.assertIn(os.path.realpath(d), content)


if __name__ == "__main__":
    unittest.main()

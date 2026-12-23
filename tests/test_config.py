"""Unit tests for the data-folder settings (drive D default)."""

import os
import tempfile
import unittest

from mtkkit import config


class DefaultWorkdirTests(unittest.TestCase):
    def test_windows_with_drive_d(self):
        got = config._default_workdir(platform="win32", exists=lambda p: p == "D:\\",
                                      home="C:\\Users\\me")
        self.assertEqual(got, "D:\\mtkkit")

    def test_windows_without_drive_d(self):
        got = config._default_workdir(platform="win32", exists=lambda p: False,
                                      home="C:\\Users\\me")
        self.assertEqual(got, os.path.join("C:\\Users\\me", "mtkkit"))

    def test_linux(self):
        got = config._default_workdir(platform="linux", exists=lambda p: True,
                                      home="/home/me")
        self.assertEqual(got, "/home/me/mtkkit")


class LoadSaveTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mtkkit.json")
            self.assertEqual(config.load(path), {})
            config.save({"workdir": "X:\\data"}, path)
            self.assertEqual(config.load(path), {"workdir": "X:\\data"})

    def test_corrupt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "mtkkit.json")
            with open(path, "w") as fh:
                fh.write("{not json")
            self.assertEqual(config.load(path), {})

    def test_set_workdir_creates_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "mtkkit.json")
            target = os.path.join(tmp, "data")
            config.set_workdir(target, cfg_path=cfg_path)
            self.assertTrue(os.path.isdir(target))
            self.assertEqual(config.load(cfg_path)["workdir"], os.path.abspath(target))

    def test_workdir_uses_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "mtkkit.json")
            target = os.path.join(tmp, "data")
            config.set_workdir(target, cfg_path=cfg_path)
            old = config._CONFIG_PATH
            config._CONFIG_PATH = cfg_path
            try:
                self.assertEqual(config.workdir(), os.path.abspath(target))
            finally:
                config._CONFIG_PATH = old


if __name__ == "__main__":
    unittest.main()

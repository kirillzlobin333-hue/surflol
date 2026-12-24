"""Regression guards for the Windows launchers.

run.bat once shipped with Unix (LF) line endings, which makes cmd.exe
misparse batch files (labels and blocks are not found): the console window
flashed and closed instantly, and the program never started.  These tests
make sure this can never happen again.
"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_bytes(name):
    with open(os.path.join(ROOT, name), "rb") as fh:
        return fh.read()


class LauncherTests(unittest.TestCase):
    def test_run_bat_uses_crlf_only(self):
        data = read_bytes("run.bat")
        self.assertTrue(data, "run.bat is empty")
        self.assertIn(b"\r\n", data,
                      "run.bat must use Windows CRLF line endings")
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                         "run.bat contains bare LF endings - cmd.exe would break")

    def test_russian_launcher_uses_crlf_only(self):
        data = read_bytes("ЗАПУСТИТЬ.bat")
        self.assertIn(b"\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_run_bat_keeps_window_open_on_errors(self):
        data = read_bytes("run.bat").decode("utf-8")
        # every error path must lead to :end which pauses, so the user can read it
        self.assertIn(":end", data)
        self.assertIn("pause", data)

    def test_run_bat_logs_steps(self):
        data = read_bytes("run.bat").decode("utf-8")
        self.assertIn("mtkkit-launch.log", data)

    def test_gitattributes_protects_bat_endings(self):
        data = read_bytes(".gitattributes").decode("utf-8")
        self.assertIn("*.bat -text", data)

    def test_run_sh_uses_lf(self):
        data = read_bytes("run.sh")
        self.assertNotIn(b"\r\n", data)


if __name__ == "__main__":
    unittest.main()

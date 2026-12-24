"""Regression guards for the Windows launchers.

History of bugs these tests protect against:
1) run.bat shipped with Unix (LF) line endings - cmd.exe cannot find
   labels/blocks in LF-only batch files, the window flashed and closed.
2) run.bat contained non-ASCII (UTF-8 Cyrillic) bytes and 'chcp 65001' -
   on some Windows versions that makes cmd.exe abort the batch instantly.
   Now both .bat files are strictly ASCII + CRLF, and all Russian text
   lives in surflol.exe / launch.py, where encodings are fully controlled.
"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_bytes(name):
    with open(os.path.join(ROOT, name), "rb") as fh:
        return fh.read()


class LauncherTests(unittest.TestCase):
    def _assert_safe_bat(self, name):
        data = read_bytes(name)
        self.assertTrue(data, name + " is empty")
        # CRLF line endings only - never a bare LF
        self.assertIn(b"\r\n", data, name + " must use Windows CRLF line endings")
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                         name + " contains bare LF endings - cmd.exe would break")
        # strictly ASCII - no codepage can ever break the parsing
        bad = [b for b in data if b > 127]
        self.assertFalse(bad, name + " must be ASCII-only (found non-ASCII bytes)")
        # and no 'chcp' - changing the codepage mid-batch is unsafe too
        self.assertNotIn(b"chcp", data.lower(),
                         name + " must not use chcp (unsafe inside batch files)")

    def test_run_bat_is_safe(self):
        self._assert_safe_bat("run.bat")

    def test_russian_launcher_is_safe(self):
        self._assert_safe_bat("ЗАПУСТИТЬ.bat")

    def test_run_bat_delegates_to_exe(self):
        data = read_bytes("run.bat")
        self.assertIn(b"surflol.exe", data)
        self.assertIn(b"launch.py", data)
        self.assertIn(b"pause", data, "the window must never close silently")

    def test_surflol_exe_is_real_windows_program(self):
        data = read_bytes("surflol.exe")
        self.assertGreater(len(data), 20000, "surflol.exe looks truncated")
        self.assertEqual(data[:2], b"MZ", "surflol.exe is not a Windows executable")
        pe_off = int.from_bytes(data[0x3c:0x40], "little")
        self.assertEqual(data[pe_off:pe_off + 4], b"PE\x00\x00",
                         "surflol.exe has no PE header")
        machine = int.from_bytes(data[pe_off + 4:pe_off + 6], "little")
        self.assertEqual(machine, 0x8664, "surflol.exe must be x64")

    def test_surflol_exe_has_the_kitten_icon(self):
        data = read_bytes("surflol.exe")
        self.assertIn(b"\x00\x00\x01\x00", data, "the kitten .ico is not embedded")

    def test_logo_assets_exist(self):
        png = read_bytes(os.path.join("mtkkit", "assets", "logo.png"))
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n", "logo.png is not a PNG")
        ico = read_bytes(os.path.join("mtkkit", "assets", "logo.ico"))
        self.assertEqual(ico[:4], b"\x00\x00\x01\x00", "logo.ico is not an ICO")

    def test_launch_py_exists_and_compiles(self):
        path = os.path.join(ROOT, "launch.py")
        self.assertTrue(os.path.exists(path))
        with open(path, "rb") as fh:
            source = fh.read()
        compile(source, path, "exec")  # raises SyntaxError if broken

    def test_launch_py_has_fast_start_and_shortcut(self):
        data = read_bytes("launch.py").decode("utf-8")
        self.assertIn(".setup-done", data, "instant-launch fast path missing")
        self.assertIn(".shortcut-done", data, "desktop shortcut creation missing")
        self.assertIn("update", data)  # updates still pulled after the GUI closes

    def test_launcher_source_is_kept(self):
        # the C source must stay in the repo so the exe can be rebuilt
        self.assertTrue(os.path.exists(os.path.join(ROOT, "launcher.c")))
        self.assertTrue(os.path.exists(os.path.join(ROOT, "launcher.rc")))

    def test_gitattributes_protects_bat_endings(self):
        data = read_bytes(".gitattributes").decode("utf-8")
        self.assertIn("*.bat -text", data)

    def test_run_sh_uses_lf_and_launch_py(self):
        data = read_bytes("run.sh")
        self.assertNotIn(b"\r\n", data)
        self.assertIn(b"launch.py", data)


if __name__ == "__main__":
    unittest.main()

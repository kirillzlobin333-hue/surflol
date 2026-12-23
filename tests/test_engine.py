"""Unit tests for the mtkclient engine wrapper (fake process runner)."""

import unittest
from unittest import mock

from mtkkit import engine


class FakeProc:
    def __init__(self, lines, returncode=0):
        self.stdout = iter(lines)
        self.returncode = returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        pass


class BuildTests(unittest.TestCase):
    def test_build_appends_args(self):
        e = engine.Engine(["python", "-m", "mtkclient.mtk"])
        self.assertEqual(e.build(["printgpt"]), ["python", "-m", "mtkclient.mtk", "printgpt"])

    def test_run_streams_lines(self):
        e = engine.Engine(["fake"])
        seen = []
        with mock.patch.object(engine.subprocess, "Popen",
                               return_value=FakeProc(["hello", "world"], returncode=7)) as popen:
            rc = e.run(["printgpt"], on_line=seen.append)
        self.assertEqual(rc, 7)
        self.assertEqual(seen, ["hello", "world"])
        args = popen.call_args[0][0]
        self.assertEqual(args, ["fake", "printgpt"])


class HelperArgvTests(unittest.TestCase):
    def setUp(self):
        self.e = engine.Engine(["fake"])
        self.calls = []
        self.e.run = lambda args, **kw: self.calls.append(args) or 0

    def test_seccfg(self):
        self.e.seccfg("unlock")
        self.assertEqual(self.calls[-1], ["da", "seccfg", "unlock"])

    def test_vbmeta_disable(self):
        self.e.vbmeta_disable()
        self.assertEqual(self.calls[-1], ["da", "vbmeta", "3"])

    def test_payload_fastboot(self):
        self.e.payload_fastboot()
        self.assertEqual(self.calls[-1], ["payload", "--metamode", "FASTBOOT"])

    def test_read_write(self):
        self.e.read_partition("boot", "boot.img")
        self.assertEqual(self.calls[-1], ["r", "boot", "boot.img"])
        self.e.write_partition("boot", "boot.img")
        self.assertEqual(self.calls[-1], ["w", "boot", "boot.img"])

    def test_erase_reset(self):
        self.e.erase("userdata,cache")
        self.assertEqual(self.calls[-1], ["e", "userdata,cache"])
        self.e.reset()
        self.assertEqual(self.calls[-1], ["reset"])


class DiscoveryTests(unittest.TestCase):
    def test_find_engine_returns_engine_or_none(self):
        e = engine.find_engine()
        self.assertTrue(e is None or isinstance(e, engine.Engine))

    def test_require_engine_message(self):
        with mock.patch.object(engine, "find_engine", return_value=None):
            with self.assertRaises(engine.EngineError) as ctx:
                engine.require_engine()
        self.assertIn("mtkkit setup", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

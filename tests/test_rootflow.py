"""Unit tests for the beginner flows: wait helpers and one-click root."""

import unittest
from unittest import mock

from mtkkit import rootflow
from mtkkit.transport import Candidate


def brom_candidate():
    return Candidate(kind="usb", vid=0x0E8D, pid=0x0003, mode="brom", path="usb test")


class WaitForBromTests(unittest.TestCase):
    def test_returns_when_device_appears(self):
        seq = [[], [brom_candidate()]]
        with mock.patch("mtkkit.transport.scan", side_effect=seq), \
             mock.patch("mtkkit.rootflow.time.sleep"):
            rootflow.wait_for_brom(timeout_s=10)  # no raise = success

    def test_times_out(self):
        with mock.patch("mtkkit.transport.scan", return_value=[]):
            with self.assertRaises(RuntimeError):
                rootflow.wait_for_brom(timeout_s=0)


class WaitForAdbTests(unittest.TestCase):
    def test_returns_when_ready(self):
        class FakeAdb:
            def __init__(self):
                self.calls = 0

            def state(self):
                self.calls += 1
                return "device" if self.calls > 1 else "unauthorized"

        adb = FakeAdb()
        with mock.patch("mtkkit.adb.try_adb", return_value=adb), \
             mock.patch("mtkkit.rootflow.time.sleep"):
            got = rootflow.wait_for_adb(timeout_s=10)
        self.assertIs(got, adb)
        self.assertGreaterEqual(adb.calls, 2)

    def test_times_out_without_adb(self):
        with mock.patch("mtkkit.adb.try_adb", return_value=None):
            with self.assertRaises(RuntimeError):
                rootflow.wait_for_adb(timeout_s=0)


class OneClickRootTests(unittest.TestCase):
    def test_full_sequence(self):
        calls = []

        class FakeEngine:
            def seccfg(self, action, **kw):
                calls.append(("seccfg", action))
                return 0

            def erase(self, parts, **kw):
                calls.append(("erase", parts))
                return 0

            def vbmeta_disable(self, **kw):
                calls.append(("vbmeta",))
                return 0

            def reset(self, **kw):
                calls.append(("reset",))
                return 0

        with mock.patch("mtkkit.engine.require_engine", return_value=FakeEngine()), \
             mock.patch.object(rootflow, "wait_for_brom") as wfb, \
             mock.patch.object(rootflow, "wait_no_brom"), \
             mock.patch.object(rootflow, "wait_for_adb"), \
             mock.patch.object(rootflow, "brom_dump_both",
                               return_value={"boot": "boot.img",
                                             "init_boot": "init_boot.img"}) as dump, \
             mock.patch.object(rootflow, "adb_patch_phase", return_value="patched.img") as patch, \
             mock.patch.object(rootflow, "load_state",
                               return_value={"patch_partition": "init_boot"}), \
             mock.patch.object(rootflow, "brom_flash_patched", return_value=0) as flash:
            rc = rootflow.oneclick_root(workdir="/tmp/x")

        self.assertEqual(rc, 0)
        self.assertEqual(calls, [
            ("seccfg", "unlock"),
            ("erase", rootflow.BROM_WIPE_PARTITIONS),
            ("vbmeta",),
            ("reset",),
        ])
        dump.assert_called_once()
        patch.assert_called_once_with("boot.img", "/tmp/x", on_line=None,
                                     init_boot_img="init_boot.img")
        flash.assert_called_once_with("patched.img", on_line=None, partition="init_boot")
        self.assertEqual(wfb.call_count, 2)  # ждём BROM дважды: в начале и в конце

    def test_stops_when_seccfg_fails(self):
        class FailEngine:
            def seccfg(self, action, **kw):
                return 1

        with mock.patch("mtkkit.engine.require_engine", return_value=FailEngine()), \
             mock.patch.object(rootflow, "wait_for_brom"):
            rc = rootflow.oneclick_root(workdir="/tmp/x")
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()

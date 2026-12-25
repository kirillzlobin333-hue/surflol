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


class BackupRestoreTests(unittest.TestCase):
    def test_backup_partitions(self):
        calls = []

        class FakeEngine:
            def read_partition(self, part, path, **kw):
                calls.append(("r", part))
                with open(path, "wb") as fh:
                    fh.write(b"x" * 100)
                return 0

        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("mtkkit.engine.require_engine", return_value=FakeEngine()):
                rc = rootflow.backup_partitions(workdir=tmp)
            self.assertEqual(rc, 0)
            self.assertEqual(calls, [("r", "boot"), ("r", "init_boot"), ("r", "vbmeta")])
            import os
            self.assertEqual(
                len([f for f in os.listdir(tmp) if f.endswith(".img")]), 3)

    def test_backup_fails_when_nothing_read(self):
        class FailEngine:
            def read_partition(self, part, path, **kw):
                return 1

        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("mtkkit.engine.require_engine", return_value=FailEngine()):
                rc = rootflow.backup_partitions(workdir=tmp)
        self.assertEqual(rc, 2)

    def test_restore_uses_latest_stock(self):
        import os
        import tempfile

        writes = []

        class FakeEngine:
            def write_partition(self, part, path, **kw):
                writes.append((part, os.path.basename(path)))
                return 0

            def reset(self, **kw):
                writes.append(("reset",))

        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "boot-stock-20260101-000000.img"), "wb").write(b"old")
            open(os.path.join(tmp, "boot-stock-20260202-000000.img"), "wb").write(b"new")
            open(os.path.join(tmp, "vbmeta-stock-20260202-000000.img"), "wb").write(b"vb")
            with mock.patch("mtkkit.engine.require_engine", return_value=FakeEngine()):
                rc = rootflow.restore_stock(workdir=tmp, assume_yes=True)
            self.assertEqual(rc, 0)
            self.assertEqual(writes[0], ("boot", "boot-stock-20260202-000000.img"))
            self.assertEqual(writes[1], ("vbmeta", "vbmeta-stock-20260202-000000.img"))
            self.assertEqual(writes[2], ("reset",))

    def test_restore_without_backups(self):
        import tempfile

        class NoEngine:
            pass

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("mtkkit.engine.require_engine", return_value=NoEngine()):
                rc = rootflow.restore_stock(workdir=tmp, assume_yes=True)
        self.assertEqual(rc, 2)


class FakeRebootAdb:
    def __init__(self, run_rc=0, run_exc=None, shell_exc=None):
        self.calls = []
        self.run_rc = run_rc
        self.run_exc = run_exc
        self.shell_exc = shell_exc

    def run(self, *args, timeout=None):
        self.calls.append(("run",) + args)
        if self.run_exc:
            raise self.run_exc
        import types
        return types.SimpleNamespace(returncode=self.run_rc, stdout="", stderr="")

    def shell(self, *args, timeout=None):
        self.calls.append(("shell",) + args)
        if self.shell_exc:
            raise self.shell_exc
        return ""


class RebootToBromTests(unittest.TestCase):
    def test_first_command_wins(self):
        adb = FakeRebootAdb(run_rc=0)
        lines = []
        ok = rootflow.adb_reboot_to_brom(adb, on_line=lines.append)
        self.assertTrue(ok)
        self.assertEqual(adb.calls[0][:3], ("run", "reboot", "brom"))
        self.assertTrue(any("принята" in l for l in lines))

    def test_falls_back_to_shell(self):
        adb = FakeRebootAdb(run_rc=1)
        lines = []
        ok = rootflow.adb_reboot_to_brom(adb, on_line=lines.append)
        self.assertTrue(ok)
        self.assertEqual(adb.calls[1][:3], ("shell", "reboot", "brom"))

    def test_honest_failure(self):
        adb = FakeRebootAdb(run_exc=RuntimeError("no"), shell_exc=RuntimeError("no"))
        lines = []
        ok = rootflow.adb_reboot_to_brom(adb, on_line=lines.append)
        self.assertFalse(ok)
        self.assertTrue(any("Не получилось" in l for l in lines))


if __name__ == "__main__":
    unittest.main()


class FakeSideloadAdb:
    def __init__(self, states, rc=0, out="Total xfer: 1.00x"):
        self.states = list(states)   # what devices() returns each call
        self.rc = rc
        self.out = out
        self.sent = []

    def devices(self):
        st = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"ABC123": st}

    def run(self, *args, timeout=None):
        self.sent.append(args)
        import types
        return types.SimpleNamespace(returncode=self.rc, stdout=self.out, stderr="")


class SideloadTests(unittest.TestCase):
    def test_installs_when_phone_in_sideload(self):
        adb = FakeSideloadAdb(["sideload"])
        lines = []
        rc = rootflow.adb_sideload_zip(adb, "rom.zip", on_line=lines.append, wait_s=1)
        self.assertEqual(rc, 0)
        self.assertEqual(adb.sent[0][:2], ("sideload", "rom.zip"))
        self.assertTrue(any("установлена" in l for l in lines))

    def test_waits_then_succeeds(self):
        adb = FakeSideloadAdb(["device", "sideload"])
        rc = rootflow.adb_sideload_zip(adb, "rom.zip", wait_s=10)
        self.assertEqual(rc, 0)

    def test_timeout_is_honest(self):
        adb = FakeSideloadAdb(["device"])
        lines = []
        rc = rootflow.adb_sideload_zip(adb, "rom.zip", on_line=lines.append, wait_s=0)
        self.assertEqual(rc, 2)
        self.assertTrue(any("ADB Sideload" in l for l in lines))

    def test_old_adb_xfer_output_counts_as_success(self):
        adb = FakeSideloadAdb(["sideload"], rc=1, out="Total xfer: 1.00x")
        rc = rootflow.adb_sideload_zip(adb, "rom.zip", wait_s=1)
        self.assertEqual(rc, 0)

    def test_real_failure_reported(self):
        adb = FakeSideloadAdb(["sideload"], rc=1, out="adb: failed")
        lines = []
        rc = rootflow.adb_sideload_zip(adb, "rom.zip", on_line=lines.append, wait_s=1)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()


class FakeFastbootForGsi:
    def __init__(self, erase_exc=None, flash_exc=None):
        self.calls = []
        self.erase_exc = erase_exc
        self.flash_exc = flash_exc

    def slot_suffix(self):
        return ""

    def is_ab(self):
        return False

    def erase(self, part):
        self.calls.append(("erase", part))
        if self.erase_exc:
            raise self.erase_exc

    def flash_file(self, part, path, progress=None):
        self.calls.append(("flash_file", part, path))
        if self.flash_exc:
            raise self.flash_exc
        if progress:
            progress(50, 100)
            progress(100, 100)


class GsiFlashTests(unittest.TestCase):
    def test_wipes_then_flashes_system(self):
        fb = FakeFastbootForGsi()
        lines = []
        rc = rootflow.flash_gsi(fb, "gsi.img", on_line=lines.append)
        self.assertEqual(rc, 0)
        self.assertIn(("erase", "userdata"), fb.calls)
        self.assertIn(("erase", "cache"), fb.calls)
        self.assertIn(("flash_file", "system", "gsi.img"), fb.calls)
        self.assertTrue(any("установлена" in l for l in lines))
        self.assertTrue(any("100%" in l for l in lines))

    def test_erase_failure_is_not_fatal(self):
        from mtkkit.fastboot import FastbootError
        fb = FakeFastbootForGsi(erase_exc=FastbootError("no such partition"))
        rc = rootflow.flash_gsi(fb, "gsi.img")
        self.assertEqual(rc, 0)

    def test_flash_failure_suggests_twrp(self):
        from mtkkit.fastboot import FastbootError
        fb = FakeFastbootForGsi(flash_exc=FastbootError("image too big"))
        lines = []
        rc = rootflow.flash_gsi(fb, "gsi.img", on_line=lines.append)
        self.assertEqual(rc, 1)
        self.assertTrue(any("TWRP" in l for l in lines))


if __name__ == "__main__":
    unittest.main()

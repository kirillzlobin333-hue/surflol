"""Unit tests for the automatic Magisk patching over adb (fake adb + fake APK)."""

import os
import tempfile
import unittest
import zipfile

from mtkkit import magiskpatch


def make_fake_apk(path, libdir="arm64-v8a"):
    """Build a minimal Magisk-APK-like zip with the official file layout."""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("assets/boot_patch.sh", "#!/system/bin/sh\necho patch\n")
        zf.writestr("assets/util_functions.sh", "# util\n")
        zf.writestr("assets/stub.apk", b"stub")
        zf.writestr(f"lib/{libdir}/libmagiskboot.so", b"mb")
        zf.writestr(f"lib/{libdir}/libmagiskinit.so", b"mi")
        zf.writestr(f"lib/{libdir}/libmagisk64.so", b"m64")
        zf.writestr(f"lib/{libdir}/libmagisk32.so", b"m32")
        zf.writestr(f"lib/{libdir}/libinit-ld.so", b"ild")


class FakeAdb:
    def __init__(self, listing="boot.img\nnew-boot.img\n"):
        self.props = {"ro.product.cpu.abi": "arm64-v8a"}
        self.listing = listing
        self.pushed = []
        self.commands = []

    def getprop(self, name):
        return self.props.get(name, "")

    def run(self, *args, timeout=30):
        import subprocess
        cmd = " ".join(args)
        self.commands.append(cmd)
        if args[:2] == ("shell", "sh") and "boot_patch.sh" in cmd:
            return subprocess.CompletedProcess(
                list(args), 0, "- Patching ramdisk\n- Repacking boot image\n", "")
        return subprocess.CompletedProcess(list(args), 0, "", "")

    def push(self, local, remote):
        self.pushed.append((local, remote))

    def pull(self, remote, local):
        with open(local, "wb") as fh:
            fh.write(b"P" * (2 * 1024 * 1024))  # 2MB fake patched image

    def shell(self, *args, timeout=30):
        return self.listing


class AbiTests(unittest.TestCase):
    def test_detect_abi(self):
        adb = FakeAdb()
        self.assertEqual(magiskpatch.detect_abi(adb), "arm64-v8a")

    def test_detect_abi_unknown_raises(self):
        adb = FakeAdb()
        adb.props = {"ro.product.cpu.abi": "mips", "ro.product.cpu.abilist": "mips"}
        with self.assertRaises(magiskpatch.PatchError):
            magiskpatch.detect_abi(adb)


class ExtractTests(unittest.TestCase):
    def test_extract_and_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, "Magisk.apk")
            make_fake_apk(apk)
            dest = os.path.join(tmp, "out")
            os.makedirs(dest)
            files = magiskpatch._extract(apk, dest, "arm64-v8a")
            for name in ("boot_patch.sh", "util_functions.sh", "magiskboot",
                         "magiskinit", "init-ld", "magisk"):
                self.assertIn(name, files)
                self.assertTrue(os.path.isfile(os.path.join(dest, name)))
            # 64-bit phone: 'magisk' must be the magisk64 payload
            with open(os.path.join(dest, "magisk"), "rb") as fh:
                self.assertEqual(fh.read(), b"m64")

    def test_missing_required_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, "broken.apk")
            with zipfile.ZipFile(apk, "w") as zf:
                zf.writestr("assets/boot_patch.sh", "x")
            dest = os.path.join(tmp, "out")
            os.makedirs(dest)
            with self.assertRaises(magiskpatch.PatchError):
                magiskpatch._extract(apk, dest, "arm64-v8a")


class PatchFlowTests(unittest.TestCase):
    def test_full_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, "Magisk.apk")
            make_fake_apk(apk)
            boot = os.path.join(tmp, "boot.img")
            open(boot, "wb").write(b"B" * (3 * 1024 * 1024))
            adb = FakeAdb()
            msgs = []
            patched = magiskpatch.patch_on_phone(adb, boot, apk, tmp,
                                                 on_line=msgs.append)
            self.assertTrue(os.path.isfile(patched))
            self.assertGreater(os.path.getsize(patched), 1024 * 1024)
            pushed_remotes = [r for _, r in adb.pushed]
            self.assertIn(f"{magiskpatch.REMOTE_DIR}/boot_patch.sh", pushed_remotes)
            self.assertIn(f"{magiskpatch.REMOTE_DIR}/magiskboot", pushed_remotes)
            self.assertIn(f"{magiskpatch.REMOTE_DIR}/boot.img", pushed_remotes)
            self.assertTrue(any("boot_patch.sh boot.img" in c for c in adb.commands))

    def test_missing_output_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = os.path.join(tmp, "Magisk.apk")
            make_fake_apk(apk)
            boot = os.path.join(tmp, "boot.img")
            open(boot, "wb").write(b"B" * 1024)
            adb = FakeAdb(listing="boot.img\n")  # no new-boot.img
            with self.assertRaises(magiskpatch.PatchError):
                magiskpatch.patch_on_phone(adb, boot, apk, tmp)

    def test_missing_files_raise(self):
        adb = FakeAdb()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(magiskpatch.PatchError):
                magiskpatch.patch_on_phone(adb, "/nope.img", "/nope.apk", tmp)


if __name__ == "__main__":
    unittest.main()

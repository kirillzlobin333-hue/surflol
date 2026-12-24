"""Unit tests for the self-update module (mocked network)."""

import io
import os
import tarfile
import tempfile
import unittest
from unittest import mock

from mtkkit import updater


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(updater.parse_version("0.4.0"), (0, 4, 0))
        self.assertEqual(updater.parse_version("1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_version("garbage"), (0,))

    def test_version_ordering(self):
        self.assertGreater(updater.parse_version("0.4.0"), updater.parse_version("0.3.0"))
        self.assertGreater(updater.parse_version("0.10.0"), updater.parse_version("0.9.9"))
        self.assertFalse(updater.parse_version("0.3.0") > updater.parse_version("0.3.0"))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FetchRemoteTests(unittest.TestCase):
    def test_fetch_remote_version(self):
        body = b'__version__ = "9.9.9"\n'
        with mock.patch.object(updater, "_open", return_value=FakeResponse(body)):
            self.assertEqual(updater.fetch_remote_version(), "9.9.9")

    def test_fetch_remote_version_network_error(self):
        with mock.patch.object(updater, "_open", side_effect=OSError("no net")), \
             mock.patch.object(updater.urllib.request, "urlopen",
                               side_effect=OSError("no net")):
            with self.assertRaises(updater.UpdateError):
                updater.fetch_remote_version()

    def test_check_for_update_available(self):
        with mock.patch.object(updater, "fetch_remote_version", return_value="99.0.0"):
            info = updater.check_for_update()
        self.assertTrue(info["available"])
        self.assertEqual(info["remote"], "99.0.0")

    def test_check_for_update_up_to_date(self):
        with mock.patch.object(updater, "fetch_remote_version",
                               return_value=updater.local_version()):
            info = updater.check_for_update()
        self.assertFalse(info["available"])


def make_fake_tarball(path, version="9.9.9"):
    """Build a tar.gz that looks like the repository archive."""
    src = tempfile.mkdtemp()
    root = os.path.join(src, "surflol-main")
    os.makedirs(os.path.join(root, "mtkkit"))
    with open(os.path.join(root, "mtkkit", "__init__.py"), "w") as fh:
        fh.write(f'__version__ = "{version}"\n')
    with open(os.path.join(root, "mtkkit", "gui.py"), "w") as fh:
        fh.write("# new gui\n")
    with open(os.path.join(root, "README.md"), "w") as fh:
        fh.write("new readme\n")
    with open(os.path.join(root, "run.bat"), "w") as fh:
        fh.write("new launcher\n")
    with tarfile.open(path, "w:gz") as tf:
        tf.add(root, arcname="surflol-main")


class ApplyTests(unittest.TestCase):
    def test_apply_update_replaces_program_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "prog")
            os.makedirs(os.path.join(prog, "mtkkit"))
            open(os.path.join(prog, "mtkkit", "gui.py"), "w").write("# old gui\n")
            open(os.path.join(prog, "mtkkit", "keep_me.py"), "w").write("# old extra\n")
            open(os.path.join(prog, "mtkkit.json"), "w").write('{"workdir": "D:\\\\x"}')
            open(os.path.join(prog, ".venv"), "w").write("precious")
            open(os.path.join(prog, "run.bat"), "w").write("old launcher\n")

            tarball = os.path.join(tmp, "update.tar.gz")
            make_fake_tarball(tarball)

            def fake_download(dest_dir, progress=None):
                import shutil
                dest = os.path.join(dest_dir, "update.tar.gz")
                shutil.copyfile(tarball, dest)
                return dest

            with mock.patch.object(updater, "_download_tarball", fake_download), \
                 mock.patch("mtkkit.selfdelete.program_dir", return_value=prog):
                changed = updater.apply_update()

            self.assertTrue(changed)
            # program files replaced
            self.assertIn("# new gui",
                          open(os.path.join(prog, "mtkkit", "gui.py")).read())
            self.assertIn("new readme", open(os.path.join(prog, "README.md")).read())
            # launcher replaced via .new (may be in use)
            self.assertIn("new launcher",
                          open(os.path.join(prog, "run.bat.new")).read())
            # protected files untouched
            self.assertIn("precious", open(os.path.join(prog, ".venv")).read())
            self.assertIn("workdir", open(os.path.join(prog, "mtkkit.json")).read())

    def test_requirements_change_resets_setup_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            prog = os.path.join(tmp, "prog")
            os.makedirs(os.path.join(prog, "mtkkit"))
            open(os.path.join(prog, "mtkkit", "gui.py"), "w").write("# old\n")
            open(os.path.join(prog, "requirements.txt"), "w").write("old-dep==1\n")
            marker = os.path.join(prog, ".setup-done")
            open(marker, "w").write("1")

            tarball = os.path.join(tmp, "update.tar.gz")
            src_dir = os.path.join(tmp, "src")
            root = os.path.join(src_dir, "surflol-main")
            os.makedirs(os.path.join(root, "mtkkit"))
            open(os.path.join(root, "mtkkit", "gui.py"), "w").write("# new\n")
            open(os.path.join(root, "requirements.txt"), "w").write("new-dep==2\n")
            with tarfile.open(tarball, "w:gz") as tf:
                tf.add(root, arcname="surflol-main")

            def fake_download(dest_dir, progress=None):
                import shutil
                dest = os.path.join(dest_dir, "update.tar.gz")
                shutil.copyfile(tarball, dest)
                return dest

            with mock.patch.object(updater, "_download_tarball", fake_download), \
                 mock.patch("mtkkit.selfdelete.program_dir", return_value=prog):
                updater.apply_update()

            self.assertFalse(os.path.exists(marker),
                             "marker must be removed when requirements change")
            self.assertIn("new-dep==2",
                          open(os.path.join(prog, "requirements.txt")).read())

    def test_auto_update_quiet_when_offline(self):
        with mock.patch.object(updater, "check_for_update",
                               side_effect=updater.UpdateError("no net")):
            self.assertFalse(updater.auto_update())


if __name__ == "__main__":
    unittest.main()

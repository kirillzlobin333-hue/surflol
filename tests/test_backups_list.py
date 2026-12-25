"""Tests for the backup manager helpers."""

import os
import tempfile
import unittest

from mtkkit import rootflow


class BackupsListTests(unittest.TestCase):
    def test_lists_stock_images_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.path.join(tmp, "boot-stock-20260101-101010.img")
            new = os.path.join(tmp, "boot-stock-20260202-202020.img")
            other = os.path.join(tmp, "whatever.txt")
            vb = os.path.join(tmp, "vbmeta-stock-20260115-121212.img")
            for path, size in ((old, 10), (new, 20), (vb, 30), (other, 40)):
                with open(path, "wb") as fh:
                    fh.write(b"x" * size)
            os.utime(old, (1000000000, 1000000000))
            os.utime(vb, (1000500000, 1000500000))
            os.utime(new, (1001000000, 1001000000))
            items = rootflow.list_backups(tmp)
            names = [i[0] for i in items]
            self.assertEqual(names, [os.path.basename(new),
                                     os.path.basename(vb),
                                     os.path.basename(old)])
            self.assertNotIn("whatever.txt", names)
            self.assertEqual(items[0][1], 20)

    def test_empty_folder_gives_empty_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(rootflow.list_backups(tmp), [])

    def test_folder_size_counts_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "a"), "wb") as fh:
                fh.write(b"x" * 100)
            os.makedirs(os.path.join(tmp, "sub"))
            with open(os.path.join(tmp, "sub", "b"), "wb") as fh:
                fh.write(b"x" * 50)
            self.assertEqual(rootflow.folder_size(tmp), 150)


class ChangelogTests(unittest.TestCase):
    def test_changelog_exists_and_is_current(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "CHANGELOG.md")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("0.9.1", text)
        self.assertIn("surflol", text)


if __name__ == "__main__":
    unittest.main()

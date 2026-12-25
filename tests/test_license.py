"""The proprietary LICENSE file must stay in the repository."""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LicenseTests(unittest.TestCase):
    def test_license_file_exists(self):
        path = os.path.join(ROOT, "LICENSE")
        self.assertTrue(os.path.isfile(path), "LICENSE file is missing")

    def test_license_asserts_copyright(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("kirillzlobin333-hue", text)
        self.assertIn("Все права защищены", text)
        self.assertIn("All rights reserved", text)
        self.assertIn("ЗАПРЕЩАЕТСЯ", text)

    def test_license_lists_third_party_components(self):
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            text = fh.read()
        for name in ("mtkclient", "Magisk", "adb", "GPL-3.0", "Apache-2.0"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()

import unittest

from mtkkit.devices import CHIPS, chip_name, describe


class DeviceTableTests(unittest.TestCase):
    def test_table_not_empty(self):
        self.assertGreater(len(CHIPS), 50)

    def test_known_chips(self):
        self.assertEqual(chip_name(0x321), "MT6735/T,MT8735A")
        self.assertEqual(chip_name(0x690), "MT6763")
        self.assertIn("MT6739", chip_name(0x699))

    def test_unknown_chip(self):
        self.assertIsNone(chip_name(0xFFFF))

    def test_describe(self):
        self.assertIn("MT6763", describe(0x690))
        self.assertIn("0xffff", describe(0xFFFF))


if __name__ == "__main__":
    unittest.main()

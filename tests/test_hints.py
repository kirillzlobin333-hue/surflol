"""Tests for the Russian translation of engine (mtkclient) messages."""

import unittest

from mtkkit import hints

# the exact block a user saw in the journal (English, from mtkclient)
PORT_HINT_BLOCK = [
    "Port - Hint:",
    "Power off the phone before connecting.",
    "For brom mode, press and hold vol up, vol dwn, or all hw buttons and connect usb.",
    "For preloader mode, don't press any hw button and connect usb.",
    "If it is already connected and on, hold power for 10 seconds to reset.",
]


class HintsTests(unittest.TestCase):
    def test_every_line_of_the_port_hint_block_is_translated(self):
        for line in PORT_HINT_BLOCK:
            ru = hints.translate(line)
            self.assertIsNotNone(ru, f"not translated: {line!r}")
            # the translation must actually be Russian
            self.assertTrue(any("а" <= ch.lower() <= "я" for ch in ru),
                            f"not Russian: {ru!r}")

    def test_case_insensitive(self):
        self.assertEqual(hints.translate("DEVICE DETECTED"),
                         "Телефон найден и подключён. ✓")

    def test_device_not_detected_wins_over_detected(self):
        ru = hints.translate("Port - Device not detected")
        self.assertIn("не найден", ru)

    def test_prefix_rules_keep_the_value(self):
        self.assertEqual(hints.translate("HW Code: 0x8768"), "Код железа: 0x8768")
        self.assertEqual(hints.translate("CPU: MT6768"), "Процессор: MT6768")

    def test_status_lines(self):
        ru = hints.translate(
            "Preloader - Status: Waiting for PreLoader VCOM, please reconnect mobile to brom mode")
        self.assertIn("BROM", ru)
        self.assertNotIn("Waiting", ru)

    def test_exploit_messages_are_translated(self):
        ru = hints.translate("Exploiting da")
        self.assertIn("уязвимость", ru)
        ru = hints.translate("Exploitation succeeded!")
        self.assertIn("обойдена", ru)
        ru = hints.translate("Exploit failed, retrying...")
        self.assertIn("другой", ru)
        ru = hints.translate("Uploading payload to device...")
        self.assertIn("Загружаю", ru)

    def test_unknown_lines_pass_through(self):
        self.assertIsNone(hints.translate("some completely unknown line 123"))
        self.assertIsNone(hints.translate(""))
        self.assertIsNone(hints.translate("   "))

    def test_already_russian_lines_are_not_touched(self):
        self.assertIsNone(hints.translate("Телефон найден — можно продолжать"))


if __name__ == "__main__":
    unittest.main()

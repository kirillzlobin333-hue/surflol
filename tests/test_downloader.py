"""Unit tests for the built-in downloader (mocked network)."""

import io
import json
import os
import tempfile
import unittest
from unittest import mock

from mtkkit import downloader


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, headers=None):
        super().__init__(payload)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


RELEASE_JSON = json.dumps({
    "tag_name": "v30.7",
    "assets": [
        {"name": "notes.txt", "browser_download_url": "https://x/notes.txt"},
        {"name": "Magisk-v30.7.apk",
         "browser_download_url": "https://x/Magisk-v30.7.apk"},
    ],
}).encode()


class LatestAssetTests(unittest.TestCase):
    def test_picks_apk_asset(self):
        with mock.patch.object(downloader, "_open",
                               return_value=FakeResponse(RELEASE_JSON)):
            tag, url, name = downloader.latest_magisk_asset()
        self.assertEqual(tag, "v30.7")
        self.assertEqual(url, "https://x/Magisk-v30.7.apk")
        self.assertEqual(name, "Magisk-v30.7.apk")

    def test_prefers_magisk_build_over_debug(self):
        # the real Magisk release lists app-debug.apk first — skip it
        payload = json.dumps({
            "tag_name": "v31.1",
            "assets": [
                {"name": "app-debug.apk",
                 "browser_download_url": "https://x/app-debug.apk"},
                {"name": "Magisk-v31.1.apk",
                 "browser_download_url": "https://x/Magisk-v31.1.apk"},
            ],
        }).encode()
        with mock.patch.object(downloader, "_open", return_value=FakeResponse(payload)):
            tag, url, name = downloader.latest_magisk_asset()
        self.assertEqual(name, "Magisk-v31.1.apk")

    def test_no_apk_raises(self):
        payload = json.dumps({"tag_name": "v1", "assets": []}).encode()
        with mock.patch.object(downloader, "_open", return_value=FakeResponse(payload)):
            with self.assertRaises(downloader.DownloadError):
                downloader.latest_magisk_asset()

    def test_network_error_raises(self):
        with mock.patch.object(downloader, "_open", side_effect=OSError("no net")):
            with self.assertRaises(downloader.DownloadError):
                downloader.latest_magisk_asset()


class DownloadTests(unittest.TestCase):
    def test_download_writes_file_and_progress(self):
        data = b"A" * 300000
        calls = []

        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "f.bin")
            with mock.patch.object(downloader, "_open",
                                   return_value=FakeResponse(data, {"Content-Length": str(len(data))})):
                downloader.download("https://x/f.bin", dest,
                                   progress=lambda got, total: calls.append((got, total)))
            with open(dest, "rb") as fh:
                self.assertEqual(fh.read(), data)
        self.assertTrue(calls)
        self.assertEqual(calls[-1][0], len(data))
        self.assertEqual(calls[-1][1], len(data))

    def test_download_error_cleans_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, "f.bin")
            with mock.patch.object(downloader, "_open", side_effect=OSError("boom")):
                with self.assertRaises(downloader.DownloadError):
                    downloader.download("https://x/f.bin", dest)
            self.assertFalse(os.path.exists(dest))


class MagiskFlowTests(unittest.TestCase):
    def test_download_magisk_skips_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = os.path.join(tmp, "Magisk-v29.0.apk")
            open(existing, "wb").write(b"old")
            with mock.patch.object(downloader, "_open") as net:
                path = downloader.download_magisk(dest_dir=tmp)
            self.assertEqual(path, existing)
            net.assert_not_called()

    def test_download_magisk_force_redownloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.path.join(tmp, "Magisk-v29.0.apk")
            open(old, "wb").write(b"old")
            payload = b"new-apk-bytes"

            def fake_open(url, timeout=60):
                if url == downloader.MAGISK_API:
                    return FakeResponse(RELEASE_JSON)
                return FakeResponse(payload, {"Content-Length": str(len(payload))})

            with mock.patch.object(downloader, "_open", side_effect=fake_open):
                path = downloader.download_magisk(dest_dir=tmp, force=True)
            self.assertTrue(path.endswith("Magisk-v30.7.apk"))
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), payload)

    def test_find_magisk_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "Magisk-v28.0.apk"), "wb").write(b"")
            newest = os.path.join(tmp, "Magisk-v30.7.apk")
            open(newest, "wb").write(b"")
            self.assertEqual(downloader.find_magisk_apk(tmp), newest)

    def test_find_magisk_apk_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(downloader.find_magisk_apk(tmp))


if __name__ == "__main__":
    unittest.main()

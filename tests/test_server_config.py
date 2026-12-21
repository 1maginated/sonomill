"""Server config editor must reject stale full-file edits."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.covers import settings as cover_settings  # noqa: E402
import sonopaths  # noqa: E402
from panels import server_config  # noqa: E402


class Ctx:
    is_local = True
    proxied = False

    def need_confirm(self, body, message):
        return None

    def log(self, message):
        return None


class ServerConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        self.path.write_text(json.dumps({"music": "C:/Music"}), encoding="utf-8")

    def test_stale_editor_save_does_not_overwrite_other_settings(self):
        with mock.patch.object(sonopaths, "CONFIG_FILE", self.path), \
                mock.patch.object(cover_settings, "CONFIG", self.path):
            loaded = server_config.get()["data"]
            cover_settings.save({"preset": "best"})
            code, result = server_config.act("save", {
                "text": json.dumps({"music": "C:/Edited"}),
                "revision": loaded["revision"],
            }, Ctx())

        self.assertEqual(code, 409)
        self.assertTrue(result["conflict"])
        current = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(current["music"], "C:/Music")
        self.assertEqual(current["cover_processing"]["preset"], "best")
        self.assertFalse(list(self.path.parent.glob("config.json.bak-server-config-*")))

    def test_current_revision_can_save_and_returns_new_revision(self):
        with mock.patch.object(sonopaths, "CONFIG_FILE", self.path):
            loaded = server_config.get()["data"]
            code, result = server_config.act("save", {
                "text": json.dumps({"music": "C:/NewMusic"}),
                "revision": loaded["revision"],
            }, Ctx())
            current = server_config.get()["data"]

        self.assertEqual(code, 200)
        self.assertEqual(json.loads(current["text"])["music"], "C:/NewMusic")
        self.assertEqual(current["revision"], result["revision"])

    def test_malformed_shared_config_is_reported(self):
        self.path.write_text("{ broken", encoding="utf-8")
        with mock.patch.object(sonopaths, "CONFIG_FILE", self.path):
            with self.assertRaisesRegex(ValueError, "Invalid Sonomill config"):
                sonopaths._load()

    def test_non_object_shared_config_is_reported(self):
        self.path.write_text("[]", encoding="utf-8")
        with mock.patch.object(sonopaths, "CONFIG_FILE", self.path):
            with self.assertRaisesRegex(ValueError, "expected a JSON object"):
                sonopaths._load()


if __name__ == "__main__":
    unittest.main()

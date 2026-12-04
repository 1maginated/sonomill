"""Legacy cover flags migrate safely when path casing changes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))

import cover_audit  # noqa: E402


class CoverAuditFlagMigrationTest(unittest.TestCase):
    def test_unique_casefolded_path_rekeys_legacy_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            flags = Path(tmp) / "flags.json"
            flags.write_text(json.dumps({"old-id": {"relative": "Artist/Album/Song.mp3", "issues": ["crop"]}}), encoding="utf-8")
            current = [{"id": "new-id", "relative": "artist/album/song.mp3"}]
            with mock.patch.object(cover_audit, "_FLAGS", flags), mock.patch.object(cover_audit, "_scan", return_value=current):
                result = cover_audit._read_flags()
        self.assertEqual(result, {"new-id": {"relative": "Artist/Album/Song.mp3", "issues": ["crop"]}})

    def test_ambiguous_casefolded_paths_keep_legacy_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            flags = Path(tmp) / "flags.json"
            flag = {"relative": "ARTIST/Song.mp3", "issues": ["crop"]}
            flags.write_text(json.dumps({"old-id": flag}), encoding="utf-8")
            current = [
                {"id": "upper-id", "relative": "Artist/Song.mp3"},
                {"id": "lower-id", "relative": "artist/song.mp3"},
            ]
            with mock.patch.object(cover_audit, "_FLAGS", flags), mock.patch.object(cover_audit, "_scan", return_value=current):
                result = cover_audit._read_flags()
        self.assertEqual(result, {"old-id": flag})


if __name__ == "__main__":
    unittest.main()

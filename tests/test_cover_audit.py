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


class CoverAuditUpkeepTest(unittest.TestCase):
    """BUG-10 (7 Dec 2026): flag backups are bounded and folder art is read once per folder per scan."""
    def test_flag_backups_are_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            flags = Path(tmp) / "flags.json"
            with mock.patch.object(cover_audit, "_FLAGS", flags):
                for i in range(12):
                    cover_audit._flag_write({"n": i})
            backups = list(Path(tmp).glob("flags.json.bak-cover-audit-*"))
            self.assertEqual(len(backups), cover_audit._FLAG_BACKUPS)
            self.assertEqual(json.loads(flags.read_text(encoding="utf-8")), {"n": 11})

    def test_folder_art_read_once_per_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            album = Path(tmp) / "album"
            album.mkdir()
            (album / "cover.jpg").write_bytes(b"jpg")
            for i in range(5):
                (album / ("%d.mp3" % i)).write_bytes(b"x")
            reads = []
            with mock.patch.object(cover_audit, "_ROOT", Path(tmp)), \
                    mock.patch.object(cover_audit, "_metadata", return_value=({"title": "", "artist": "", "album": ""}, None)), \
                    mock.patch.object(cover_audit, "_art_info", side_effect=lambda raw: None if raw is None else (reads.append(raw) or (600, 600))):
                items = cover_audit._scan(force=True)
            self.assertEqual(len(items), 5)
            self.assertEqual({i["state"] for i in items}, {"folder art"})
            self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()

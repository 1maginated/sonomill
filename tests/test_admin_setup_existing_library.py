"""Roadmap 65, finding A1 (20 Dec 2026): Get started for an admin who brought their own music library. The playlist step is
optional when the music folder already holds songs Sonomill didn't add, and the guide still opens by itself on a fresh
install pointed at such a library. Report: docs/designs/onboarding-review-65.md."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sonomill.settings import admin_setup as A  # noqa: E402
from tests.test_admin_setup import FRESH, READY, by_id  # noqa: E402

LIBRARY = dict(FRESH, songs=True, sono_songs=False, own_songs=1000)     # a fresh install pointed at an existing library


class ExistingLibrary(unittest.TestCase):
    def test_playlist_is_optional_with_a_library_of_your_own(self):
        s = by_id(A.evaluate(LIBRARY, {}))
        self.assertEqual(s["playlist"]["kind"], A.RECOMMENDED)
        self.assertEqual(s["playlist"]["status"], "todo")
        self.assertIn("Optional", s["playlist"]["text"])
        self.assertEqual(s["sync"]["status"], "done")
        self.assertEqual(A.summary(list(s.values()))["required_total"], 3)

    def test_setup_can_finish_without_a_playlist(self):
        f = dict(READY, playlist_link=False, own_songs=1000, sono_songs=False)
        steps = A.evaluate(f, {"kept_password": 1, "alert_seen": 1})
        self.assertTrue(A.summary(steps)["done"])

    def test_playlist_stays_required_on_an_empty_folder(self):
        s = by_id(A.evaluate(FRESH, {}))
        self.assertEqual(s["playlist"]["kind"], A.REQUIRED)
        self.assertEqual(s["playlist"]["text"], "No playlist link yet.")

    def test_a_saved_link_is_done_either_way(self):
        s = by_id(A.evaluate(dict(LIBRARY, playlist_link=True), {}))
        self.assertEqual((s["playlist"]["kind"], s["playlist"]["status"]), (A.REQUIRED, "done"))

    def test_the_optional_playlist_can_be_skipped(self):
        st = A.apply({}, "skip", "playlist")
        self.assertEqual(by_id(A.evaluate(LIBRARY, st))["playlist"]["status"], "skipped")
        # on an empty folder the same skip doesn't count: the playlist is the only way songs arrive
        self.assertEqual(by_id(A.evaluate(FRESH, st))["playlist"]["status"], "todo")

    def test_other_required_steps_still_refuse_a_skip(self):
        for sid in ("me", "music", "sync"):
            with self.assertRaises(ValueError):
                A.apply({}, "skip", sid)

    def test_guide_opens_for_a_fresh_install_with_a_library(self):
        self.assertTrue(A.is_new(LIBRARY, {}))
        self.assertFalse(A.is_new(dict(LIBRARY, sono_songs=True), {}))
        self.assertFalse(A.is_new(dict(LIBRARY, sono_songs=None), {}))      # can't tell: never pushed into it

    def test_sono_songs_looks_only_in_sonomills_folders(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "My Albums").mkdir()
            (root / "My Albums" / "a.flac").write_bytes(b"x")
            with mock.patch("sonomill.tags.ownership.folders", return_value={"sonomill"}):
                self.assertFalse(A._sono_songs(root))
                (root / "Sonomill").mkdir()
                self.assertFalse(A._sono_songs(root))
                (root / "Sonomill" / "b.mp3").write_bytes(b"x")
                self.assertTrue(A._sono_songs(root))


if __name__ == "__main__":
    unittest.main()

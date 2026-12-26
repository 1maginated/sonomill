"""26 Dec 2026: the end of the welcome steps says when the first songs wait for an admin (the setting a new install starts with)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sonoweb import onboarding as O, reqqueue  # noqa: E402

LENA = {"id": "nd-lena", "uid": "u2", "username": "lena"}


class TheEnd(unittest.TestCase):
    def finish(self, states):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        answers = [(s != "refused", {"state": s} if s != "refused" else {"message": "no"}) for s in states]
        with mock.patch.object(reqqueue, "db_path", lambda: Path(d.name) / "requests.db"), mock.patch.object(reqqueue, "submit", side_effect=answers), \
                mock.patch.object(O, "pool", return_value=([], True)):
            con = O.connect()
            try:
                return O.finish(LENA, {"online_artists": ["A"]}, starter_requests=[{}] * len(states), con=con, writer=lambda *a: 0, publisher=lambda *a: None)
            finally:
                con.close()

    def test_all_wait_for_an_admin(self):
        r = self.finish(["waiting"] * 12)
        self.assertEqual((r["requests"], r["waiting"]), (12, 12))
        self.assertIn("Your first 12 songs wait for an admin's OK.", r["message"])
        self.assertNotIn("on the way", r["message"])

    def test_none_wait(self):
        r = self.finish(["queued", "queued", "refused"])
        self.assertEqual((r["requests"], r["waiting"]), (2, 0))
        self.assertIn("Your first 2 songs are on the way.", r["message"])

    def test_some_wait(self):
        self.assertIn("1 of them waits for an admin's OK.", self.finish(["ready", "queued", "waiting"])["message"])


class Find(unittest.TestCase):
    def test_a_song_without_an_album_shows_none(self):
        from sonoweb import songsearch
        sub = mock.Mock()
        sub.search.return_value = {"song": [{"id": "1", "title": "A", "artist": "B", "album": "[Unknown Album]"}, {"id": "2", "title": "C", "artist": "D", "album": "E"}]}
        self.assertEqual([r["album"] for r in songsearch.server_songs(sub, "x")], ["", "E"])


if __name__ == "__main__":
    unittest.main()

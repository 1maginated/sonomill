"""Roadmap 90 (24 Dec 2026): a song is the same song in any alphabet, so a song turned down in Discovery stays away when
another upload of it comes along."""
import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.discovery import newsongs as N  # noqa: E402
from sonomill.tags import songid  # noqa: E402

NOW = datetime.datetime(2026, 12, 28, 3, 5, tzinfo=datetime.timezone.utc)
SAME = ("same", "ambiguous", "id")


def how(a, b):
    """How song b matches when only song a is known. Each is (artist, title)."""
    return songid.Library([("a", a[1], a[0], "a", 0, 0)]).match(b[1], b[0])["how"]


class AnyAlphabet(unittest.TestCase):
    def test_one_song_two_uploads(self):
        for a, b in (("geass - губам", "geass - Губам (Official Audio)"),              # the owner's server, 21 Dec 2026
                     ("𝔤𝔢𝔞𝔰𝔰 - губам", "geass - губам"),
                     ("IU - 좋은 날", "IU - 좋은 날 [MV]"),
                     ("Bodyslam - แสงสุดท้าย", "Bodyslam - แสงสุดท้าย (Official Video)"),
                     ("Amr Diab - تملي معاك", "Amr Diab - تملي معاك (Lyrics)"),
                     ("Antent, HAIX - Strangers (Slowed)", "HAIХ - Strangers (Slowed)"),   # the second one ends in a Cyrillic letter
                     ("Noname - VISION (SLOWED)", "Noname - ᴠɪꜱɪᴏɴ (ꜱʟᴏᴡᴇᴅ)")):
            with self.subTest(b):
                self.assertIn(how(songid.split_title(a, "One Channel"), songid.split_title(b, "Another")), SAME)

    def test_two_songs_of_one_artist_stay_two(self):
        for a, b in ((("Molchat Doma", "Судно"), ("Molchat Doma", "Клетка")),          # both were "molchat doma" before
                     (("Red Velvet", "빨간 맛"), ("Red Velvet", "행복")),
                     (("Bodyslam", "แสงสุดท้าย"), ("Bodyslam", "ความเชื่อ"))):
            with self.subTest(b):
                self.assertNotIn(how(a, b), SAME)

    def test_the_title_is_not_lost(self):
        self.assertEqual(songid.split_title("geass - губам", "Some Uploads"), ("geass", "губам"))
        self.assertEqual(songid.parse("губам", "geass")["title"], ["губам"])

    def test_a_version_is_still_a_version(self):
        self.assertEqual(how(("geass", "губам"), ("geass", "губам (slowed)")), "version")

    def test_a_russian_word_keeps_its_letters(self):
        self.assertEqual(songid.words(songid.fold("Сон и космос")), ["сон", "и", "космос"])


class TurnedDown(unittest.TestCase):
    def filter(self, tracks=None, cooldown=()):
        with mock.patch.object(songid, "load_library", return_value=[]):
            return N.Filter({"tracks": tracks or {}, "cooldown": list(cooldown)}, [], [], NOW)

    def test_another_upload_of_a_removed_song(self):
        f = self.filter(cooldown=[{"video_id": "WumxN1tfcg8", "artist": "𝔤𝔢𝔞𝔰𝔰", "title": "губам", "until": "2027-12-21T03:05:00+00:00"}])
        self.assertEqual(f.known_song("𝔤𝔢𝔞𝔰𝔰", "губам"), "held")
        self.assertEqual(f.why_not("BBBBBBBBBBB", "geass", "губам", "geass - губам", 150), "same song as one you have, on trial or cooling down")
        self.assertEqual(f.why_not("CCCCCCCCCCC", "geass", "другая песня", "geass - другая песня", 150), "")

    def test_another_upload_of_a_song_on_trial(self):
        f = self.filter(tracks={"K8cq38uZRnU": {"artist": "𝔤𝔢𝔞𝔰𝔰", "title": "губам", "status": "trial"}})
        self.assertEqual(f.known_song("geass", "губам"), "held")


if __name__ == "__main__":
    unittest.main()

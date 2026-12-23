r"""MusicBrainz matching with a featured artist in the title (server check of Find a cover, 21 Dec 2026: "Wish feat.
Trippie Redd" by Diplo got "no close match" though MusicBrainz has it as "Wish" by "Diplo feat. Trippie Redd").
    python -m unittest tests.test_mb_match_feat -v
"""
import os, sys, unittest, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_extsources import Base, mb_rec  # noqa: E402


def feat_rec(title, credit, length_ms, score=100):
    r = mb_rec(title, credit[0][0], length_ms, score)
    r["artist-credit"] = [{"name": n, "joinphrase": j, "artist": {"id": "art-" + n, "name": n}} for n, j in credit]
    return r


DIPLO = [("Diplo", " feat. "), ("Trippie Redd", "")]


class FeatTitles(Base):
    def cfg(self):
        return dict(self.es.SOURCE_DEFAULTS)

    def test_core_title(self):
        ct = self.es.core_title
        self.assertEqual(ct("Wish feat. Trippie Redd"), "Wish")
        self.assertEqual(ct("Wish (feat. Trippie Redd)"), "Wish")
        self.assertEqual(ct("Wish [ft Trippie Redd]"), "Wish")
        self.assertEqual(ct("Song (with Ann)"), "Song")
        self.assertEqual(ct("Stay With Me"), "Stay With Me")          # "with" outside brackets is part of the title
        self.assertEqual(ct("Featuring Me"), "Featuring Me")

    def test_feat_in_the_title_matches_and_is_left_out_of_the_search(self):
        self.answers["recording"] = {"recordings": [feat_rec("Wish", DIPLO, 180000)]}
        m = self.es.mb_match("Wish feat. Trippie Redd", "Diplo", 181, self.cfg())
        self.assertEqual(m["status"], "matched")
        q = urllib.parse.unquote_plus(self.calls[0][0])
        self.assertIn('recording:"Wish"', q)
        self.assertNotIn("Trippie", q.split(" AND ")[0])

    def test_artist_tag_with_both_names_matches_the_first_credit(self):
        self.answers["recording"] = {"recordings": [feat_rec("Wish", DIPLO, 180000)]}
        self.assertEqual(self.es.mb_match("Wish", "Diplo, Trippie Redd", 181, self.cfg())["status"], "matched")

    def test_still_strict_on_another_song_or_artist(self):
        self.answers["recording"] = {"recordings": [feat_rec("Wish You Were Here", DIPLO, 180000),
                                                    feat_rec("Wish", [("Someone Else", "")], 180000)]}
        self.assertEqual(self.es.mb_match("Wish feat. Trippie Redd", "Diplo", 181, self.cfg())["status"], "review")


if __name__ == "__main__":
    unittest.main()

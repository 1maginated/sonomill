r"""Similar artists for the weekly discovery (22 Dec 2026): Deezer first and free, Last.fm only as an extra. No network.
    python -m unittest tests.test_neighbours -v
"""
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sonomill.discovery import neighbours as N  # noqa: E402

PRO = {"error": 33, "message": "Pro Required"}


class Web:
    """A made-up Deezer and Last.fm; counts what was asked."""
    def __init__(self, lastfm=PRO, deezer=None):
        self.asked, self.lastfm, self.deezer = [], lastfm, deezer

    def __call__(self, url):
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        self.asked.append((u.hostname, u.path, q.get("q") or q.get("artist") or ""))
        if u.hostname == "ws.audioscrobbler.com":
            return self.lastfm(q) if callable(self.lastfm) else self.lastfm
        if self.deezer is not None:
            return self.deezer
        return {"/search/artist": {"data": [{"id": 9, "name": "Tide Tribute"}, {"id": 1, "name": "TIDÉ"}]},
                "/artist/1/related": {"data": [{"id": 2, "name": "Moth"}, {"id": 3, "name": "Echo"}]},
                "/artist/2/top": {"data": [{"title": "Far Out"}, {"title": "Lamp"}]},
                "/artist/3/top": {"data": []}}[u.path]

    def hosts(self):
        return [a[0] for a in self.asked]


def lastfm_pro(q):
    if q["method"] == "artist.getSimilar":
        return {"similarartists": {"artist": {"name": "Only One"}}}         # Last.fm sends a lone row without a list
    return {"toptracks": {"track": [{"name": "Hit"}]}}


class Case(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name) / "discovery"
        self.now = 1_800_000_000.0

    def near(self, web, key=""):
        return N.Neighbours(self.dir, key, get=web, sleep=lambda s: None, clock=lambda: self.now)

    def test_deezer_answers_without_a_key(self):
        web = Web()
        self.assertEqual(list(self.near(web).around("Tide")), [("Moth", ["Far Out", "Lamp"]), ("Echo", [])])
        self.assertEqual(set(web.hosts()), {"api.deezer.com"})

    def test_an_artist_with_another_name_is_not_taken(self):
        self.assertEqual(list(self.near(Web()).around("Tides")), [])

    def test_answers_are_kept_a_week_and_hold_no_key(self):
        list(self.near(Web(lastfm_pro), "secret-key").around("Unknown"))
        list(self.near(Web()).around("Tide"))
        again = Web()
        list(self.near(again).around("Tide"))
        self.assertEqual(again.asked, [])
        self.assertNotIn("secret-key", "".join(p.read_text(encoding="utf-8") for p in self.dir.glob("*.json")))
        self.now += 8 * 86400
        list(self.near(again).around("Tide"))
        self.assertTrue(again.asked)

    def test_lastfm_is_asked_only_about_an_artist_deezer_does_not_know(self):
        web = Web(lastfm_pro)
        n = self.near(web, "k")
        self.assertEqual(len(list(n.around("Tide"))), 2)
        self.assertNotIn("ws.audioscrobbler.com", web.hosts())
        self.assertEqual(list(n.around("Unknown")), [("Only One", ["Hit"])])

    def test_a_key_without_pro_is_asked_once_and_never_again_in_the_run(self):
        web = Web(PRO)
        n = self.near(web, "k")
        with mock.patch("builtins.print") as said:
            for a in ("Unknown", "Unknown Too", "Nobody"):
                self.assertEqual(list(n.around(a)), [])
        self.assertEqual(web.hosts().count("ws.audioscrobbler.com"), 1)
        self.assertIn("Pro subscription", said.call_args[0][0])

    def test_a_service_that_is_down_is_left_alone_for_the_rest_of_the_run(self):
        def down(url):
            web.asked.append(url)
            raise TimeoutError()
        web = Web()
        n = self.near(down)
        with mock.patch("builtins.print"):
            for a in ("Tide", "Moth", "Echo"):
                self.assertEqual(list(n.around(a)), [])
        self.assertEqual(len(web.asked), 3, "three tries for the first artist, then none")
        self.assertFalse(any(self.dir.glob("*.json")), "a failure is never kept")

    def test_deezers_own_errors(self):
        web = Web(deezer={"error": {"code": 4, "message": "Quota limit exceeded"}})
        self.assertEqual(list(self.near(web).around("Tide")), [])
        self.assertEqual(len(web.asked), 3)
        web = Web(deezer={"error": {"code": 800, "message": "no data"}})
        self.assertEqual(list(self.near(web).around("Tide")), [])
        self.assertEqual(len(web.asked), 1)

    def test_the_switch(self):
        with mock.patch.dict(os.environ, {"SONO_SOURCES_DISCOVERY_SIMILAR_ARTISTS": "off"}):
            self.assertFalse(N.wanted())
        with mock.patch.dict(os.environ, {"SONO_SOURCES_DISCOVERY_SIMILAR_ARTISTS": ""}), \
                mock.patch.dict(N.sonopaths.CFG, {"sources": {"discovery_similar_artists": False}}):
            self.assertFalse(N.wanted())
        example = json.loads((Path(__file__).resolve().parents[1] / "config.example.json").read_text(encoding="utf-8"))
        self.assertIs(example["sources"]["discovery_similar_artists"], True)


if __name__ == "__main__":
    unittest.main()

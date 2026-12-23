r"""Spotify playlists through a copy on YouTube Music (roadmap item 52 step 2, 23 Dec 2026).

Covered: the Spotify choice stores the copy as a YouTube playlist and its card says where it comes from; a pasted Spotify link
gets the way that works; a playlist that can't be read says why on its card until a read is accepted; the page's steps.
    python -m unittest tests.test_spotify_copy -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonomill.fetch import sources  # noqa: E402
from sonoweb import mydash  # noqa: E402
import test_mydash  # noqa: E402

SPOTIFY = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=x"
PRIVATE = "no ids (exit 1): ERROR: [youtube:tab] PLx: YouTube said: The playlist does not exist."


class ListenerForm(test_mydash.HomeTemp):
    def meta(self, m):
        sm = test_mydash.fake_sources()
        sm.meta = lambda uid, sid: m
        return mock.patch.object(mydash, "_srcmod", lambda: sm)

    def test_the_copy_is_a_youtube_playlist_that_says_spotify(self):
        mydash.add_source("u7", "spotify", test_mydash.YT, "Road trip")
        rec = self.rec("u7")["sources"][-1]
        self.assertEqual((rec["platform"], rec["via"], rec["cookies"]), ("youtube", "spotify", False))
        card = mydash.sources("u7")[-1]
        self.assertEqual(card["platform_name"], "Spotify, through YouTube")

    def test_a_spotify_link_gets_the_way_that_works(self):
        with self.assertRaisesRegex(ValueError, "link of the copy on YouTube Music"):
            mydash.add_source("u7", "spotify", SPOTIFY, "x")
        with self.assertRaisesRegex(ValueError, "Pick Spotify under Where from"):
            mydash.add_source("u7", "youtube", SPOTIFY, "x")

    def test_spotify_is_offered_after_youtube(self):
        ids = [p["id"] for p in mydash.overview(dict(test_mydash.USER))["platforms"]]
        self.assertEqual(ids[:2], ["youtube", "spotify"])

    def test_the_card_says_why_a_read_failed(self):
        mydash.add_source("u7", "spotify", test_mydash.YT, "Road trip")
        with self.meta({"problem": {"at": 1, "why": PRIVATE}}):
            card = mydash.sources("u7")[-1]
        self.assertEqual(card["state"], "bad")
        self.assertIn("Set it to Unlisted or Public", card["text"])

    def test_one_failed_read_after_a_good_one_stays_quiet(self):
        m = {"accepted": time.time() - 600, "count": 5, "problem": {"at": 1, "why": PRIVATE}}
        with self.meta(m):
            self.assertEqual(mydash.sources("u7")[0]["state"], "ok")
            m["accepted"] -= 8 * 3600
            self.assertIn("Unlisted", mydash.sources("u7")[0]["text"])


class ReadProblems(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(sources, "_paths", lambda uid, sid: (self.tmp / (sid + ".ids"), self.tmp / (sid + ".meta.json")))
        p.start(); self.addCleanup(p.stop)

    def refresh(self, answer, dry=False):
        obj = mock.Mock(read=lambda: answer)
        with mock.patch.object(sources, "own_sources", lambda uid: [{"id": "p2", "platform": "youtube"}]), \
                mock.patch.object(sources, "source_obj", lambda uid, src: obj):
            return sources.refresh("u7", dry=dry, log=lambda m: None)

    def test_a_failed_read_is_kept_and_a_good_one_clears_it(self):
        self.refresh(([], [], PRIVATE), dry=True)
        self.assertEqual(sources.meta("u7", "p2"), {})
        self.refresh(([], [], PRIVATE))
        self.assertEqual(sources.meta("u7", "p2")["problem"]["why"], PRIVATE)
        self.refresh(([], [], PRIVATE.replace("PLx", "PLabcdefghijkl")))
        self.assertNotIn("PLabc", sources.meta("u7", "p2")["problem"]["why"])       # no playlist id outside the secrets file
        self.refresh((["abcdefghijk"], ["abcdefghijk"], "ok"))
        self.assertNotIn("problem", sources.meta("u7", "p2"))
        self.refresh(([], [], PRIVATE))                         # a later failure never touches the songs already accepted
        self.assertEqual(sources.membership("u7", "p2"), ["abcdefghijk"])

    def test_plain_words(self):
        self.assertIn("Unlisted", sources.problem_text(PRIVATE))
        self.assertIn("refusing this server", sources.problem_text("ERROR: Sign in to confirm you're not a bot"))
        self.assertIn("empty", sources.problem_text("no ids (exit 0)"))
        self.assertEqual(sources.problem_text("Deezer can't find that playlist. Check that it's public."),
                         "Deezer can't find that playlist. Check that it's public.")
        self.assertNotIn("Timeout", sources.problem_text("read failed: TimeoutExpired"))


class Page(unittest.TestCase):
    def test_steps_and_limits_are_on_the_page(self):
        js = (ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8")
        for words in ("one playlist of up to 200 songs", "Unlisted", "Discover Weekly", "without Premium"):
            self.assertIn(words, js)
        self.assertIn("My playlist is on Spotify",
                      (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "setupguide.js").read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_scripts_parse(self):
        for f in ("sonoweb/static/home.js",):
            r = subprocess.run(["node", "--check", str(ROOT / f)], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()

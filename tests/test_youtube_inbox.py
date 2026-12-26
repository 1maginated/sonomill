r"""One YouTube playlist as the inbox (roadmap 84a, 26 Dec 2026): save a song to it in the YouTube app and it arrives.

Covered: the links a phone's Share gives, YouTube's own private lists, the look at YouTube before a playlist is added (yt-dlp is
a fake), and what the page says with and without a YouTube playlist. No network.
    python -m unittest tests.test_youtube_inbox -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sonomill.fetch import sources, ytwait  # noqa: E402
from sonoweb import mydash  # noqa: E402
import test_mydash  # noqa: E402

ID = "PLabcdefghijkl"
OWN = "https://www.youtube.com/playlist?list=" + ID
GONE = "ERROR: [youtube:tab] PLx: YouTube said: The playlist does not exist."


class Links(unittest.TestCase):
    def test_a_song_opened_inside_a_playlist_counts_as_the_playlist(self):
        for link in ("https://www.youtube.com/watch?v=abcdefghijk&list=" + ID, "https://youtu.be/abcdefghijk?list=%s&si=x" % ID,
                     "https://music.youtube.com/watch?v=abcdefghijk&list=" + ID, "https://youtube.com/playlist?si=x-1&list=" + ID):
            self.assertEqual(mydash.youtube_link(link), OWN, link)

    def test_other_links_stay_as_they_were(self):
        for link in (OWN, OWN + "&si=x", "https://music.youtube.com/playlist?list=RDCLAK5uy_abcdef", "https://youtu.be/abcdefghijk",
                     "https://evil.example/watch?v=abcdefghijk&list=" + ID, "https://evilyoutube.com/playlist?list=WL", ""):
            self.assertEqual(mydash.youtube_link(link), link)
        self.assertEqual(mydash.youtube_link("https://music.youtube.com/watch?v=abcdefghijk&list=RDCLAK5uy_abcdef"),
                         "https://www.youtube.com/playlist?list=RDCLAK5uy_abcdef")

    def test_lists_nobody_else_can_open_say_so(self):
        for lid, name in (("WL", "Watch later"), ("LL", "Liked videos"), ("LM", "Liked music")):
            with self.assertRaisesRegex(ValueError, name + " can't be added.*playlist of your own"):
                mydash.youtube_link("https://www.youtube.com/playlist?list=" + lid)
        with self.assertRaisesRegex(ValueError, "a mix YouTube makes up"):
            mydash.youtube_link("https://www.youtube.com/watch?v=abcdefghijk&list=RDabcdefghijk")


class LookFirst(unittest.TestCase):
    """What yt-dlp answers when a playlist is about to be added."""
    def look(self, out="", err="", wait=0, **kw):
        run = mock.Mock(return_value=mock.Mock(stdout=out, stderr=err, returncode=1 if err else 0), **kw)
        with mock.patch.object(sources.subprocess, "run", run), mock.patch.object(ytwait, "left", lambda c=False, now=None: wait):
            return sources.YouTubePlaylist(OWN, cookies=True).hidden(), run

    def test_a_private_playlist_is_told_at_once(self):
        why, run = self.look(err=GONE)
        self.assertEqual(why, sources.HIDDEN)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[-1], OWN)
        self.assertNotIn("--cookies-from-browser", cmd)                  # never the owner's sign-in for somebody else's playlist
        self.assertEqual(cmd[cmd.index("--playlist-items") + 1], "1")

    def test_anything_else_lets_the_playlist_through(self):
        self.assertEqual(self.look(out="abcdefghijk|A song\n")[0], "")
        self.assertEqual(self.look()[0], "")                             # empty so far
        self.assertEqual(self.look(err="ERROR: Unable to download API page: HTTP Error 500")[0], "")
        self.assertEqual(self.look(err="ERROR: Sign in to confirm you're not a bot. This playlist is private")[0], "")
        self.assertEqual(self.look(side_effect=subprocess.TimeoutExpired("yt-dlp", 20))[0], "")
        why, run = self.look(err=GONE, wait=60)
        self.assertEqual((why, run.called), ("", False))                 # YouTube asked this server to wait


class Adding(test_mydash.HomeTemp):
    def with_look(self, answer):
        sm = test_mydash.fake_sources()
        made = mock.Mock(side_effect=lambda link: mock.Mock(hidden=answer))
        made.hidden = True
        sm.PLATFORMS["youtube"], sm.WHERE_UNLISTED = made, sources.WHERE_UNLISTED
        return mock.patch.object(mydash, "_srcmod", lambda: sm), made

    def test_the_question_waits_for_the_look_and_the_yes_does_not(self):
        p, made = self.with_look(lambda: sources.HIDDEN)
        with p:
            with self.assertRaisesRegex(ValueError, "Set it to Unlisted, then add it again.*Edit"):
                mydash.add_source("u7", "youtube", test_mydash.YT, "Saved", dry=True)
            self.assertEqual(len(self.rec("u7")["sources"]), 1)
            mydash.add_source("u7", "youtube", test_mydash.YT, "Saved")
            self.assertEqual(made.call_count, 1)

    def test_a_look_that_breaks_or_is_busy_never_stops_an_add(self):
        p, made = self.with_look(mock.Mock(side_effect=OSError("no yt-dlp")))
        with p:
            self.assertIn("Add 'Saved'?", mydash.add_source("u7", "youtube", test_mydash.YT, "Saved", dry=True))
            held = [mydash._CHECKING.acquire(blocking=False) for _ in range(2)]
            try:
                self.assertEqual(held, [True, True])                     # the one before gave its place back
                self.assertIn("Add 'Saved'?", mydash.add_source("u7", "youtube", test_mydash.YT, "Saved", dry=True))
            finally:
                for _ in held:
                    mydash._CHECKING.release()
            self.assertEqual(made.call_count, 1)

    def test_a_shared_song_link_saves_the_playlist(self):
        mydash.add_source("u7", "youtube", "https://youtu.be/abcdefghijk?list=%s&si=x" % ID, "Saved")
        rec = self.rec("u7")["sources"][-1]
        self.assertEqual((rec["role"], rec["name"]), ("extra", "Saved"))  # a playlist like any other
        self.assertEqual(json.loads(self.usec.read_text(encoding="utf-8"))["u7"]["sources"][rec["id"]], OWN)
        with self.assertRaisesRegex(ValueError, "already added"):
            mydash.add_source("u7", "youtube", OWN, "Again")


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Page(unittest.TestCase):
    def draw(self, sources_):
        js = (ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8")
        part = js[js.index("  const onYouTube ="):js.index("  // 23 Dec 2026 (roadmap 52 step 2): a Spotify playlist comes in")]
        r = subprocess.run(["node", "-e", "const h=(s)=>String(s).replace(/</g,'&lt;');" + part +
                            "const l=%s;console.log(JSON.stringify([saveTip(l),youtubeSteps(l)]))" % json.dumps(sources_)],
                           capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_steps_open_until_there_is_a_playlist_then_the_tip_names_it(self):
        yt = {"platform": "youtube", "platform_name": "YouTube", "name": "Gym <3", "state": "ok"}
        for none in ([], None, {"loading": True}, [dict(yt, platform_name="Spotify, through YouTube")], [dict(yt, state="bad")],
                     [{"platform": "deezer", "platform_name": "Deezer", "name": "x", "state": "ok"}]):
            tip, steps = self.draw(none)
            self.assertEqual(tip, "", none)
            self.assertIn(" open>", steps)
        tip, steps = self.draw([yt])
        self.assertIn("<b>Gym &lt;3</b>", tip)
        self.assertNotIn(" open>", steps)
        self.assertIn("one of your YouTube playlists", self.draw([yt, dict(yt, name="Main")])[0])

    def test_nothing_about_tiktok_until_it_is_tried(self):
        self.assertNotRegex((ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8"), re.compile("tiktok", re.I))


if __name__ == "__main__":
    unittest.main()

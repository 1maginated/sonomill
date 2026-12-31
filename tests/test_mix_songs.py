r"""Roadmap 48i step 3 (22 Dec 2026): the songs inside a chaptered video mix.

A mix you play counts toward the library songs its chapters name (sonomill/listening/mixsongs.py), a chapter's song that isn't in
the library can reach Discovery, and a talk file with chapters never counts.
    python -m unittest tests.test_mix_songs -v
"""
import json
import os
import sqlite3
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402
from sonomill.mixes import video_mixes as mixlist  # noqa: E402
from sonomill.tags import songid  # noqa: E402
from sonomill.core import ndread, users  # noqa: E402,F401  (ndread loaded, so a test can put a stand-in in its place)
from sonomill.listening import mixsongs, skipdata, taste, ytlistens  # noqa: E402

T0 = 1_797_000_000.0
MIX, TALK = "mixvid00001", "talkvid0001"
CHAPTERS = [[0, "Intro"], [60, "01. Alpha Band - First Light"], [260, "2) Beta Crew – Second Wind (Slowed)"],
            [460, "Gamma Kid - Third Rail 7:40"], [660, "Track 4"], [860, "Outro"]]
LIB = [("n1", "First Light", "Alpha Band", "aaaaaaaaaaa", 3, 0, 200), ("n2", "Second Wind", "Beta Crew", "bbbbbbbbbbb", 1, 1, 190),
       ("n9", "Chill evening mix", "Uploader", MIX, 1, 2, 1000)]


class Titles(unittest.TestCase):
    def test_numbers_and_times_are_not_part_of_a_title(self):
        for raw, want in (("01. Alpha - Song", "Alpha - Song"), ("[00:00] Alpha - Song", "Alpha - Song"),
                          ("1:02:03 Alpha – Song", "Alpha - Song"), ("#3 Alpha - Song", "Alpha - Song"),
                          ("Alpha - Song (3:45)", "Alpha - Song"), ("12) 04:10 Alpha - Song", "Alpha - Song"),
                          ("7 Rings", "7 Rings"), ("99 Problems", "99 Problems"), ("Ariana Grande - 7 rings", "Ariana Grande - 7 rings"),
                          ("Mix Master Mike - Song", "Mix Master Mike - Song"), ("1.5 Million", "1.5 Million"),
                          ("Intro To Love", "Intro To Love"), ("Track Star", "Track Star")):
            self.assertEqual(mixsongs.clean_title(raw), want, raw)

    def test_chapters_that_name_no_song(self):
        for raw in ("Intro", "outro", "Track 4", "<Untitled Chapter 1>", "Chapter 12", "03", "ID - ID", "Part II", "", None, "00:00",
                    "The End", "Song #5"):
            self.assertEqual(mixsongs.clean_title(raw), "", raw)


class Segments(unittest.TestCase):
    def test_segments_skip_vague_short_and_long_chapters(self):
        item = {"seconds": 3000, "chapters": [[0, "Intro"], [30, "A - One"], [230, "B - Jingle"], [260, "C - Two"], [500, "D - Whole Set"]]}
        self.assertEqual(mixsongs.segments(item), [(30.0, 230.0, "A", "One"), (260.0, 500.0, "C", "Two")])

    def test_heard(self):
        segs = [(0, 200, "A", "One"), (200, 400, "B", "Two"), (400, 1400, "C", "Three")]
        self.assertEqual(mixsongs.heard_chapters(segs, 299), segs[:1])
        self.assertEqual(mixsongs.heard_chapters(segs, 300), segs[:2])
        self.assertEqual(mixsongs.heard_chapters(segs, 640), segs)          # 4 minutes of a long one are enough

    def test_how_far(self):
        h = mixsongs.heard_seconds
        self.assertEqual(h(1000, 3600, 9999, stop=500), 500)
        self.assertEqual(h(1000, 3600, 99999), 3600)
        self.assertEqual(h(1000, 3600, 99999, following=1700), 700)
        self.assertEqual(h(1000, 3600, 1900), 900)                          # still playing
        self.assertEqual(h(1000, 3600, 99999, stop=5), 240)                 # a counted play is at least 4 minutes
        self.assertEqual(h(1000, 400, 99999, following=1010), 200)          # or half


class Parts(unittest.TestCase):
    """What the player's progress bar shows: every part, also those that name no song."""

    def test_every_chapter_keeps_its_place(self):
        got = mixsongs.parts({"seconds": 600, "chapters": [[200, "02. Beta Crew \u2013 Second Wind"], [0, "Intro"], [100, "00:01:40 Alpha Band - First Light"], [900, "after the end"], ["x", "bad"]]})
        self.assertEqual(got, [(0.0, "", "Intro"), (100.0, "", "Alpha Band - First Light"), (200.0, "", "Beta Crew - Second Wind")])

    def test_a_nameless_chapter_gets_the_name_its_sound_gave(self):
        got = mixsongs.parts({"seconds": 300, "chapters": [[0, "Track 1"], [100, "Track 2"], [200, "3"]], "found": [[105.0, 190.0, "Xan", "Two"]]})
        self.assertEqual(got, [(0.0, "", "Track 1"), (100.0, "Xan", "Two"), (200.0, "", "3")])

    def test_a_mix_without_chapters_has_what_was_recognised(self):
        got = mixsongs.parts({"seconds": 900, "chapters": [], "found": [[200.0, 410.0, "Xan", "Two"], [5.0, 195.0, "Ada", "One"]]})
        self.assertEqual(got, [(0.0, "Ada", "One"), (200.0, "Xan", "Two"), (410.0, "", "")])

    def test_one_part_is_no_mix(self):
        self.assertEqual(mixsongs.parts({"seconds": 300, "chapters": [[0, "Alpha Band - First Light"]]}), [])
        self.assertEqual(mixsongs.parts({"seconds": 300, "chapters": []}), [])

    def test_read_again_when_the_file_changed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "mix-chapters.json"
            self.assertEqual(mixsongs.parts_of("a", f), [])
            f.write_text(json.dumps({"items": {"a": {"seconds": 300, "chapters": [[0, "One thing"], [90, "Another"]]}}}), encoding="utf-8")
            self.assertEqual([p[2] for p in mixsongs.parts_of("a", f)], ["One thing", "Another"])
            self.assertEqual(mixsongs.parts_of("b", f), [])


class Match(unittest.TestCase):
    def setUp(self):
        for name in ("load_tiers", "load_measured"):
            p = mock.patch.object(songid, name, return_value={})
            p.start()
            self.addCleanup(p.stop)
        self.lib = songid.Library(LIB + [("n3", "Home", "Delta", "ddddddddddd", 0, 3, 200)])

    def test_same_song_same_version_only(self):
        self.assertEqual(mixsongs.match_chapter(self.lib, "Alpha Band", "First Light")["stem"], "aaaaaaaaaaa")
        self.assertIsNone(mixsongs.match_chapter(self.lib, "Beta Crew", "Second Wind (Slowed)"))
        self.assertIsNone(mixsongs.match_chapter(self.lib, "Alpha Band", "First Light", skip={"aaaaaaaaaaa"}))

    def test_a_title_alone_uses_the_mixs_artist(self):
        self.assertIsNone(mixsongs.match_chapter(self.lib, "", "Home"))
        self.assertEqual(mixsongs.match_chapter(self.lib, "", "Home", "Delta")["stem"], "ddddddddddd")
        self.assertIsNone(mixsongs.match_chapter(self.lib, "", "Home", "Someone Else"))


class Heard(TempCase):
    """One listener's plays, from a stand-in Navidrome database to the songs they count for."""

    def setUp(self):
        super().setUp()
        self.digest = Path(self.t("digest"))
        self.digest.mkdir()
        self.db = self.t("nd.db")
        con = sqlite3.connect(self.db)
        con.execute("create table media_file (id, path, title, artist)")
        con.execute("create table scrobbles (submission_time, media_file_id, user_id)")
        con.executemany("insert into media_file values (?,?,?,?)", [("n9", "x/%s.mp3" % MIX, "Chill evening mix", "Uploader"),
                                                                    ("n8", "x/%s.mp3" % TALK, "A podcast", "Host"),
                                                                    ("n1", "x/aaaaaaaaaaa.mp3", "First Light", "Alpha Band")])
        con.commit()
        con.close()
        item = {"title": "Chill evening mix", "artist": "Uploader", "seconds": 1000, "chapters": CHAPTERS}
        self.chapters = self.digest / "mix-chapters.json"
        self.chapters.write_text(json.dumps({"items": {MIX: item, TALK: item}}), encoding="utf-8")
        nd = types.ModuleType("ndread")
        nd.connect = lambda *a, **k: sqlite3.connect(self.db)
        nd.user_id = lambda uid=None, con=None: "me"
        self.events, self.starts, self.listens = self.digest / "events.jsonl", [], []
        mixsongs._cache.clear()
        self.addCleanup(mixsongs._cache.clear)
        for p in (mock.patch("sonomill.core.ndread", nd), mock.patch.object(mixsongs, "CHAPTERS", self.chapters),
                  mock.patch.object(mixlist, "video_mix_stems", return_value={MIX}),
                  mock.patch.object(mixlist, "stems", return_value={MIX, TALK}),
                  mock.patch.object(songid, "load_library", return_value=LIB),
                  mock.patch.object(songid, "load_tiers", return_value={}), mock.patch.object(songid, "load_measured", return_value={}),
                  mock.patch.object(users, "feed_filter", return_value=lambda r: r.get("user") == "me"),
                  mock.patch.object(skipdata, "read_starts", side_effect=lambda: list(self.starts)),
                  mock.patch.object(ytlistens, "read_listens", side_effect=lambda *a, **k: list(self.listens)),
                  mock.patch.object(taste, "PLAYBACK_EVENTS", self.events)):
            p.start()
            self.addCleanup(p.stop)

    def played(self, *rows):
        con = sqlite3.connect(self.db)
        con.executemany("insert into scrobbles values (?,?,'me')", rows)
        con.commit()
        con.close()

    def heard(self, now=T0 + 90000):
        mixsongs._cache.clear()
        return mixsongs.plays(now, "u1"), [(r["artist"], r["title"]) for r in mixsongs.candidates(now, "u1")]

    def test_the_whole_mix(self):
        self.played((T0, "n9"))
        plays, new = self.heard()
        self.assertEqual(plays, [(T0 + 60, "aaaaaaaaaaa")])
        self.assertEqual(new, [("Beta Crew", "Second Wind (Slowed)"), ("Gamma Kid", "Third Rail")])

    def test_only_what_was_heard_before_the_next_song(self):
        self.played((T0, "n9"), (T0 + 370, "n1"))
        self.assertEqual(self.heard(), ([(T0 + 60, "aaaaaaaaaaa")], [("Beta Crew", "Second Wind (Slowed)")]))

    def test_the_plugins_stop_point_wins(self):
        self.played((T0, "n9"))
        self.events.write_text(json.dumps({"received": T0 + 250, "user": "me", "ended": {"navidrome_id": "n9", "position_ms": 250000,
                                                                                          "skipped": True}}) + "\nnot json\n"
                               + json.dumps({"received": T0 + 200, "user": "other", "ended": {"navidrome_id": "n9", "position_ms": 1000}}),
                               encoding="utf-8")
        self.assertEqual(self.heard(), ([(T0 + 60, "aaaaaaaaaaa")], []))

    def test_a_play_counted_part_way_starts_at_the_players_own_start(self):
        self.starts = [{"t": T0 - 240, "title": "Chill evening mix", "artist": "Uploader", "user": "me"}]
        self.played((T0, "n9"))
        self.assertEqual(self.heard()[0], [(T0 - 180, "aaaaaaaaaaa")])

    def test_talk_never_counts(self):
        self.played((T0, "n8"))
        self.assertEqual(self.heard(), ([], []))

    def test_a_browser_listen_of_the_mix(self):
        row = {"listened_at": int(T0), "title": "Chill evening mix", "artist": "Uploader", "origin_url": "https://youtu.be/" + MIX}
        self.listens = [row]
        self.assertEqual(self.heard()[0], [(T0 + 60, "aaaaaaaaaaa")])
        self.played((T0 + 5, "n9"))                                         # the same play seen twice is one play
        self.assertEqual(self.heard()[0], [(T0 + 65, "aaaaaaaaaaa")])
        self.listens = [row, dict(row, title="First Light", artist="Alpha Band")]     # its chapters already arrive one by one
        self.assertEqual(self.heard()[0], [(T0 + 65, "aaaaaaaaaaa")])

    def test_nothing_played_reads_no_library(self):
        self.assertEqual(self.heard(), ([], []))
        songid.load_library.assert_not_called()

    def test_a_missing_or_broken_file_means_no_songs(self):
        self.played((T0, "n9"))
        self.chapters.write_text("{", encoding="utf-8")
        self.assertEqual(self.heard(), ([], []))
        self.chapters.unlink()
        self.assertEqual(self.heard(), ([], []))


class ToDiscovery(TempCase):
    def test_a_song_heard_in_mixes_on_two_days_is_a_candidate_marked_mix(self):
        row = {"artist": "Gamma Kid", "title": "Third Rail", "origin_url": "", "duration_ms": None, "mix": MIX}
        once = ytlistens.candidates([dict(row, listened_at=int(T0))])
        self.assertEqual(once, [])
        two = [dict(row, listened_at=int(T0)), dict(row, listened_at=int(T0 + 2 * 86400))]
        out = self.t("c.tsv")
        ytlistens.write_tsv(ytlistens.candidates(two), out)
        lines = Path(out).read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0].split("\t")[-1], "from")
        self.assertEqual((lines[1].split("\t")[:3], lines[1].split("\t")[-1]), (["Gamma Kid", "Third Rail", "2"], "mix"))
        browser = dict(two[1], mix=None)
        self.assertFalse(ytlistens.candidates([two[0], browser])[0]["mix"])


class PluginEvents(TempCase):
    def test_events_have_no_t_and_are_still_read(self):
        p = self.t("e.jsonl")
        Path(p).write_text('{"received": 5, "title": "A", "ended": {"skipped": true}}\n\n[1]\nbroken\n', encoding="utf-8")
        self.assertEqual([r["received"] for r in skipdata.read_events(p)], [5])
        self.assertEqual(skipdata.read_events(self.t("none.jsonl")), [])


if __name__ == "__main__":
    unittest.main()

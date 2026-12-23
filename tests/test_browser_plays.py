r"""Browser plays and chapter scrobbles (30 Nov 2026, known issues 9 and 10). Pure logic on made-up listens: nothing here reads
or writes the live database, the listen file, music files or the network.
    python -m unittest tests.test_browser_plays -v
"""
import sys, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.tags import songid      # noqa: E402
from sonomill.listening import ytlistens   # noqa: E402

MIX, SINGLE, NEW = "MIXmixMIX01", "SNGsngSNG01", "NEWnewNEW01"     # 11-character video ids
SONGS = [("n1", "Blackhole Sun", "Nova", "s_blackhole", 0, 0, 200.0),
         ("n2", "Paper Lanterns", "Kito", "s_lanterns", 0, 1, 190.0),
         ("n3", "Two Hour Night Drive Mix", "Mixer", MIX, 0, 2, 7200.0),     # a whole mix kept as one file
         ("n4", "Glass Garden", "Ivy", SINGLE, 0, 3, 210.0)]                # a single song kept under its video id


def _lib(rows=SONGS):
    with mock.patch.object(songid, "load_tiers", return_value={}), mock.patch.object(songid, "load_measured", return_value={}):
        sl = songid.Library(rows)
    by_vid = {r[3]: (r[0], r[3]) for r in rows}
    return (by_vid, {}), sl


def row(t, artist, title, vid, dur=None):
    return {"listened_at": t, "artist": artist, "title": title, "duration_ms": dur, "origin_url": "https://youtu.be/" + vid}


class ChapterVideos(unittest.TestCase):
    def test_two_songs_under_one_link_is_chaptered(self):
        rows = [row(1, "Nova", "Blackhole Sun", MIX), row(2, "Kito", "Paper Lanterns", MIX)]
        self.assertEqual(ytlistens.chapter_videos(rows), {MIX})

    def test_spelling_variants_of_one_song_are_not_chapters(self):
        rows = [row(1, "Ivy", "Glass Garden (Official Video)", SINGLE), row(2, "Ivy", "Glass Garden", SINGLE),
                row(3, "", "Ivy - Glass Garden [4K]", SINGLE)]
        self.assertEqual(ytlistens.chapter_videos(rows), set())


class ChapterMatching(unittest.TestCase):
    def setUp(self):
        self.lib, self.sl = _lib()

    def match(self, rows):
        return ytlistens.match(rows, self.lib, self.sl)

    def test_chapter_of_a_library_mix_is_a_play_of_that_song(self):
        rows = [row(10, "Nova", "Blackhole Sun", MIX, 200_000), row(20, "Kito", "Paper Lanterns", MIX)]
        m, u = self.match(rows)
        self.assertEqual(sorted((t, s) for t, s, _h in m), [(10, "s_blackhole"), (20, "s_lanterns")])
        self.assertEqual(u, [])

    def test_unmatched_chapter_of_a_library_mix_is_not_a_play_of_the_mix(self):
        rows = [row(10, "Nova", "Blackhole Sun", MIX), row(20, "Zed", "Unknown Tune", MIX)]
        m, u = self.match(rows)
        self.assertEqual([s for _t, s, _h in m], ["s_blackhole"])
        self.assertEqual([r["title"] for r in u], ["Unknown Tune"])

    def test_whole_mix_play_still_counts_by_id(self):
        m, u = self.match([row(10, "Mixer", "Two Hour Night Drive Mix", MIX, 7_200_000)])
        self.assertEqual([(s, h) for _t, s, h in m], [(MIX, "id")])

    def test_chaptered_single_song_file_keeps_the_id_match(self):
        rows = [row(10, "Ivy", "Glass Garden", SINGLE), row(20, "Ivy feat. Bo", "Glass Garden live talk", SINGLE)]
        m, _u = self.match(rows)
        self.assertEqual([s for _t, s, _h in m], [SINGLE, SINGLE])

    def test_chapter_with_the_whole_video_length_is_not_dropped(self):
        rows = [row(10, "Nova", "Blackhole Sun", NEW, 3_600_000), row(20, "Zed", "Unknown Tune", NEW, 3_600_000)]
        m, u = self.match(rows)
        self.assertEqual([s for _t, s, _h in m], ["s_blackhole"])
        self.assertEqual([r["title"] for r in u], ["Unknown Tune"])

    def test_long_video_that_is_not_chaptered_is_still_dropped(self):
        m, u = self.match([row(10, "Nova", "Blackhole Sun", NEW, 3_600_000)])
        self.assertEqual((m, u), ([], []))


class ChapterCandidates(unittest.TestCase):
    def test_each_unmatched_chapter_is_its_own_candidate_without_the_mix_link(self):
        rows = [row(t, "Zed", "Unknown Tune", NEW) for t in (1, 2, 3)] + [row(t, "Quil", "Other Song", NEW) for t in (4, 5, 6)]
        c = ytlistens.candidates(rows)
        self.assertEqual(sorted(e["title"] for e in c), ["Other Song", "Unknown Tune"])
        self.assertTrue(all(e["n"] == 3 and e["url"] == "" for e in c))

    def test_lone_leftover_chapter_uses_the_chapter_set_given(self):
        rows = [row(t, "Zed", "Unknown Tune", NEW) for t in (1, 2, 3)]
        self.assertEqual(ytlistens.candidates(rows)[0]["url"], "https://youtu.be/" + NEW)   # not known to be a chapter
        self.assertEqual(ytlistens.candidates(rows, {NEW})[0]["url"], "")

    def test_one_video_with_spelling_variants_stays_one_candidate(self):
        rows = [row(1, "Ivy", "Glass Garden (Official Video)", NEW), row(2, "Ivy", "Glass Garden", NEW), row(3, "Ivy", "Glass Garden", NEW)]
        c = ytlistens.candidates(rows)
        self.assertEqual([(e["n"], e["url"]) for e in c], [(3, "https://youtu.be/" + NEW)])


class BrowserPlaysInDigest(unittest.TestCase):
    def setUp(self):
        try:
            from sonomill.listening import digest
        except ImportError as e:       # digest.py needs numpy
            self.skipTest(str(e))
        self.digest = digest

    def test_merge_adds_browser_plays_without_double_counting(self):
        S = {"a": {}, "b": {}}
        server = [(1000.0, "a"), (5000.0, "b")]
        browser = [(1100, "a"),         # same listen as the Navidrome scrobble at 1000 (within 10 min): not counted again
                   (3000, "a"),         # a separate listen
                   (5000, "x"),         # not a library song of this user
                   (200, "b")]          # far from the Navidrome play of b
        plays, added = self.digest.merge_browser_plays(server, browser, S)
        self.assertEqual(added, 2)
        self.assertEqual(plays, [(200.0, "b"), (1000.0, "a"), (3000.0, "a"), (5000.0, "b")])

    def test_merge_with_no_browser_plays_is_unchanged(self):
        self.assertEqual(self.digest.merge_browser_plays([(1.0, "a")], [], {"a": {}}), ([(1.0, "a")], 0))


if __name__ == "__main__":
    unittest.main()

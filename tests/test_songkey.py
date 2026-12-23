"""songkey.py (roadmap 48a, 17 Dec 2026): one key per song for every format, with every MP3's key unchanged."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.core import songkey  # noqa: E402

OWNER_STYLE = ["FULL PLAYLIST V2/dQw4w9WgXcQ.mp3", "Main Playlist/abc_DEF-123.mp3", "_store/u2/x1y2z3a4b5c.mp3",
               "Sources/SoundCloud/sc-12345.mp3", "Sources/Bandcamp/bc-artist-song.mp3", "Discovery Trial/aaaaaaaaaaa.mp3",
               "dQw4w9WgXcQ.mp3", "dQw4w9WgXcQ", "Some Album/01 Intro.mp3", "C:\\Music\\Library\\FULL PLAYLIST V2\\k.mp3",
               "notes.txt", "", "playlist.m3u8"]


def old_rule(path):
    s = str(path).replace("\\", "/").rsplit("/", 1)[-1]
    return s[:-4] if s.lower().endswith(".mp3") else s


class SongKeyTest(unittest.TestCase):
    def test_every_mp3_and_other_name_keeps_its_old_key(self):
        for p in OWNER_STYLE:
            self.assertEqual(songkey.of(p), old_rule(p), p)

    def test_other_formats_named_by_a_sonomill_id_use_the_id(self):
        self.assertEqual(songkey.of("Sources/SoundCloud/sc-12345.m4a"), "sc-12345")
        self.assertEqual(songkey.of("x/dQw4w9WgXcQ.opus"), "dQw4w9WgXcQ")
        self.assertEqual(songkey.of("bcp-thing.flac"), "bcp-thing")

    def test_same_name_in_two_folders_is_two_songs(self):
        a, b = songkey.of("Album A/01 Intro.flac"), songkey.of("Album B/01 Intro.flac")
        self.assertNotEqual(a, b)
        self.assertRegex(a, r"^f-[0-9a-f]{16}$")

    def test_windows_posix_absolute_and_relative_paths_agree(self):
        rel = songkey.of("Album A/01 Intro.flac")
        self.assertEqual(songkey.of("Album A\\01 Intro.flac"), rel)
        self.assertEqual(songkey.of("album a/01 intro.FLAC"), rel)
        self.assertEqual(songkey.of("D:\\Music\\Library\\Album A\\01 Intro.flac", root="D:\\Music\\Library"), rel)
        self.assertEqual(songkey.of("/music/Album A/01 Intro.flac", root="/music/"), rel)

    def test_a_path_outside_the_library_still_gets_a_stable_key(self):
        k = songkey.of("/elsewhere/Album A/01 Intro.flac", root="/music")
        self.assertEqual(k, songkey.of("/elsewhere/Album A/01 Intro.flac", root="/music"))
        self.assertNotEqual(k, songkey.of("Album A/01 Intro.flac"))

    def test_sonomill_ids(self):
        self.assertTrue(songkey.is_sonomill_id("dQw4w9WgXcQ"))
        self.assertTrue(songkey.is_sonomill_id("sc-1"))
        self.assertFalse(songkey.is_sonomill_id("01 Intro"))
        self.assertFalse(songkey.is_sonomill_id(""))


class CallersTest(unittest.TestCase):
    """The helpers that used to strip '.mp3' themselves now give songkey's answer."""
    def test_helpers_match_songkey(self):
        from _fixtures import load_script
        from sonomill.listening import digest
        from sonomill.tags import activity_tags
        skew = load_script("sonomill/mixes/skew_report.py", "skew_report_songkey_test")
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_songkey_test")
        for p in OWNER_STYLE + ["Album A/01 Intro.flac", "Sources/SoundCloud/sc-1.m4a"]:
            want = songkey.of(p)
            self.assertEqual(digest.vid_of(p), want, p)
            self.assertEqual(activity_tags.stem(p), want, p)
            self.assertEqual(skew.stem(p), want, p)
        self.assertEqual(gt.video_id(Path("FULL PLAYLIST V2/dQw4w9WgXcQ.mp3")), "dQw4w9WgXcQ")
        self.assertEqual(gt.video_id(Path("Album A/01 Intro.flac")), songkey.of("Album A/01 Intro.flac"))


if __name__ == "__main__":
    unittest.main()

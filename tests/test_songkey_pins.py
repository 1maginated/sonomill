"""songkey pins (roadmap 48g step 2, 18 Dec 2026): a song Sonomill renames keeps its key, so no store is rewritten."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sonomill.core import songkey  # noqa: E402

LIB = "/music/lib"


class Pins(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.pinfile = self.tmp / "nav" / "song-key-pins.json"
        env = mock.patch.dict(os.environ, {"SONO_KEY_PINS": str(self.pinfile)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(songkey.pins, True)
        songkey.pins(force=True)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, text):
        self.pinfile.parent.mkdir(parents=True, exist_ok=True)
        self.pinfile.write_text(text)

    def test_no_pin_file_changes_nothing(self):
        self.assertFalse(self.pinfile.exists())
        self.assertEqual(songkey.of("A/B/01 Song.mp3"), "01 Song")
        self.assertTrue(songkey.of("x/abc.flac").startswith("f-"))
        self.assertEqual(songkey.pins(), {})

    def test_a_renamed_flac_keeps_its_key(self):
        old_key = songkey.of("Downloads/track1.flac")
        out = songkey.pin({"Downloads/track1.flac": "Artist/Album/01 Song.flac"})
        self.assertEqual(out, {"artist/album/01 song.flac": old_key})
        self.assertEqual(songkey.of("Artist/Album/01 Song.flac"), old_key)
        self.assertEqual(songkey.of("artist/album/01 song.FLAC"), old_key)       # case does not matter
        saved = json.loads(self.pinfile.read_text())
        self.assertEqual(saved, {"version": 1, "pins": {"artist/album/01 song.flac": old_key}})

    def test_a_renamed_mp3_keeps_its_file_name_key(self):
        songkey.pin({"misc/Song (1).mp3": "Artist/Singles/Song.mp3"})
        self.assertEqual(songkey.of("Artist/Singles/Song.mp3"), "Song (1)")
        self.assertEqual(songkey.of("Artist\\Singles\\Song.mp3"), "Song (1)")

    def test_absolute_paths_under_the_library(self):
        songkey.pin({LIB + "/in/a.ogg": LIB + "/X/Y/a.ogg"}, root=LIB)
        want = songkey.of("in/a.ogg", root=LIB)
        self.assertEqual(songkey.of(LIB + "/X/Y/a.ogg", root=LIB), want)
        self.assertEqual(songkey.of("X/Y/a.ogg", root=LIB), want)

    def test_renamed_twice_keeps_the_first_key(self):
        first = songkey.of("a/one.flac")
        songkey.pin({"a/one.flac": "b/two.flac"})
        songkey.pin({"b/two.flac": "c/three.flac"})
        self.assertEqual(songkey.of("c/three.flac"), first)
        self.assertNotIn("b/two.flac", songkey.pins())

    def test_undo_by_pinning_the_reverse_moves(self):
        first = songkey.of("a/one.flac")
        songkey.pin({"a/one.flac": "b/two.flac"})
        songkey.pin({"b/two.flac": "c/three.flac"})
        songkey.pin({"c/three.flac": "b/two.flac"})       # undo the second rename
        self.assertEqual(songkey.of("b/two.flac"), first)
        songkey.pin({"b/two.flac": "a/one.flac"})         # and the first: back where it started, no pin needed
        self.assertEqual(songkey.pins(), {})
        self.assertEqual(songkey.of("a/one.flac"), first)

    def test_unpin(self):
        songkey.pin({"a/x.flac": "b/x.flac", "a/y.flac": "b/y.flac"})
        self.assertEqual(songkey.unpin(["B/X.flac", "nope.flac"]), 1)
        self.assertEqual(list(songkey.pins()), ["b/y.flac"])
        self.assertEqual(songkey.unpin([]), 0)

    def test_sonomill_ids_bare_keys_and_other_files_are_untouched(self):
        songkey.pin({"a/x.flac": "b/x.flac"})
        self.assertEqual(songkey.of("Main Playlist/dQw4w9WgXcQ.mp3"), "dQw4w9WgXcQ")
        self.assertEqual(songkey.of("dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(songkey.of("b/x.lrc"), "x.lrc")                     # not audio: not pinned

    def test_another_process_writing_the_file_is_seen(self):
        self.write(json.dumps({"pins": {"z/z.flac": "f-0123456789abcdef"}}))
        with mock.patch.object(songkey, "RECHECK", 0):
            self.assertEqual(songkey.of("Z/Z.flac"), "f-0123456789abcdef")

    def test_a_broken_pin_file_means_no_pins(self):
        for text in ("not json", "[]", '{"pins": []}', '{"pins": {"": "k", "a.flac": ""}}'):
            with self.subTest(text=text):
                self.write(text)
                self.assertEqual(songkey.pins(force=True), {})
                self.assertTrue(songkey.of("a.flac").startswith("f-"))

    def test_songs_for_vectors_lists_a_renamed_song_under_its_old_key(self):
        lib = self.tmp / "lib"
        (lib / "Main Playlist").mkdir(parents=True)
        old = songkey.of("in/a.flac", root=str(lib))
        (lib / "X" / "Y").mkdir(parents=True)
        (lib / "X" / "Y" / "a.flac").write_bytes(b"x")
        songkey.pin({"in/a.flac": "X/Y/a.flac"}, root=str(lib))
        self.assertEqual(list(songkey.songs_for_vectors(lib / "Main Playlist", str(lib))), [old])


class Place(unittest.TestCase):
    def test_no_place_to_keep_pins(self):
        with mock.patch.object(songkey, "_pins_file", lambda: ""):
            with self.assertRaises(RuntimeError):
                songkey.pin({"a.flac": "b.flac"})
            self.assertEqual(songkey.unpin(["a.flac"]), 0)

    def test_default_place_is_next_to_the_app(self):
        env = {k: v for k, v in os.environ.items() if k != "SONO_KEY_PINS"}
        with mock.patch.dict(os.environ, env, clear=True):
            import sonopaths
            self.assertEqual(songkey._pins_file(), os.path.join(str(sonopaths.NAV), "song-key-pins.json"))


if __name__ == "__main__":
    unittest.main()

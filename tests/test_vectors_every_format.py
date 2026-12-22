r"""Roadmap 48a (18 Dec 2026): the song vectors (embed-songs.py, embed-opening.py) and similar.py's coverage count work on
every audio format and on the whole library, through songkey.songs_for_vectors: Sonomill's own songs first (main
playlist folder, _store, Sources), then every other song; Sonomill's trial, quarantine and playlist folders stay out.
    python -m unittest tests.test_vectors_every_format -v
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.core import songkey  # noqa: E402
import sonopaths  # noqa: E402

MAIN = sonopaths.MAIN_NAME


class SongsForVectors(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.lib = Path(self.td.name) / "library"
        self.main = self.lib / MAIN
        self.main.mkdir(parents=True)

    def tearDown(self):
        self.td.cleanup()

    def song(self, *parts):
        p = self.lib.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p

    def keys(self):
        return songkey.songs_for_vectors(self.main, root=str(self.lib))

    def test_order_formats_and_folders(self):
        a = self.song(MAIN, "aaaaaaaaaa1.mp3")
        b = self.song(MAIN, "bbbbbbbbbb1.flac")
        s = self.song("_store", "cccccccccc1.mp3")
        sc = self.song("Sources", "soundcloud", "sc-123.opus")
        mine = self.song("Albums", "Band", "01 Intro.flac")
        mine2 = self.song("Albums", "Other", "01 Intro.flac")
        top = self.song("loose.m4a")
        self.song("_trials", "dddddddddd1.mp3")
        self.song("_quarantine", "eeeeeeeeee1.mp3")
        self.song("Discovery Trial", "ffffffffff1.mp3")
        self.song("Albums", "Band", "cover.jpg")
        self.song("Albums", "Band", "._01 Intro.flac")
        self.song(".cache", "x.mp3")
        got = self.keys()
        paths = list(got.values())
        self.assertEqual(paths[:4], [s, a, b, sc])            # Sonomill's own songs first
        self.assertEqual(set(paths[4:]), {mine, mine2, top})
        self.assertEqual(got["aaaaaaaaaa1"], a)
        self.assertEqual(got["bbbbbbbbbb1"], b)                 # a Sonomill id keeps its id in any format
        self.assertEqual(got["sc-123"], sc)
        self.assertNotEqual(songkey.of(mine, str(self.lib)), songkey.of(mine2, str(self.lib)))
        self.assertEqual(got[songkey.of(mine, str(self.lib))], mine)
        self.assertEqual(len(got), 7)

    def test_a_song_in_main_and_store_is_listed_once(self):
        self.song("_store", "aaaaaaaaaa1.mp3")
        self.song(MAIN, "aaaaaaaaaa1.mp3")
        self.assertEqual(list(self.keys()), ["aaaaaaaaaa1"])

    def test_empty_library(self):
        self.assertEqual(self.keys(), {})


class Callers(unittest.TestCase):
    def test_scripts_use_the_shared_list(self):
        for name in ("sonomill/audio/embed_songs.py", "sonomill/audio/embed_opening.py", "sonomill/discovery/similar.py"):
            src = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("songkey.songs_for_vectors(", src, name)
            self.assertNotIn('glob("*.mp3")', src, name)


if __name__ == "__main__":
    unittest.main()

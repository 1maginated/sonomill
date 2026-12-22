r"""Daily Mixes read every format (roadmap 48a, 17 Dec 2026).

Until now Daily Mixes listed only *.mp3 files. They now read FLAC, Ogg, Opus and M4A genres too (through
sonomill/tags/formats.py, read only), key a song with songkey.py, and find a song's synced lyrics next to it.
Every MP3 is handled exactly as before. Temp folders only; tag reading is replaced by a stand-in.
"""
import importlib.util, json, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("daily_mixes_formats_test", ROOT / "sonomill" / "mixes" / "daily.py")
DM = importlib.util.module_from_spec(_spec)
try:
    _spec.loader.exec_module(DM)
except (Exception, SystemExit):  # pragma: no cover  (mutagen missing on a bare machine)
    DM = None

TAGS = {"FULL PLAYLIST V2/dQw4w9WgXcQ.mp3": ["Pop"], "Albums/One/01 Intro.flac": ["Jazz"],
        "Albums/Two/01 Intro.flac": ["Rock", "Rock"], "Albums/Two/02 Song.m4a": ["Soul"], "Albums/Two/03 Old.wma": ["X"]}


@unittest.skipIf(DM is None, "daily-mixes.py needs its packages")
class FormatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lib = Path(self.tmp.name) / "library"
        for rel in TAGS:
            p = self.lib / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"audio")
        (self.lib / "Albums/One/cover.jpg").write_bytes(b"jpg")
        self.read = []
        fake = mock.Mock(EXTS={".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4"},
                         read_genres=lambda p: (self.read.append(Path(p).name), TAGS[Path(p).relative_to(self.lib).as_posix()])[1])
        for p in (mock.patch.object(DM, "_formats", lambda: fake),
                  mock.patch.object(DM, "read_genres", lambda p: TAGS[Path(p).relative_to(self.lib).as_posix()])):
            p.start(); self.addCleanup(p.stop)
        self.cache = str(Path(self.tmp.name) / "cache.json")

    def test_scan_reads_every_format_it_can(self):
        songs = DM.scan(self.lib, self.cache, dry=False)
        self.assertEqual(songs, {"FULL PLAYLIST V2/dQw4w9WgXcQ.mp3": ["Pop"], "Albums/One/01 Intro.flac": ["Jazz"],
                                 "Albums/Two/01 Intro.flac": ["Rock"], "Albums/Two/02 Song.m4a": ["Soul"]},
                         "no WMA, no covers, a repeated genre once")
        self.assertNotIn("dQw4w9WgXcQ.mp3", self.read, "an MP3 is still read by the old ID3 reader")
        n = len(self.read)
        DM.scan(self.lib, self.cache, dry=False)
        self.assertEqual(len(self.read), n, "unchanged files come from the cache")
        cache = json.loads(Path(self.cache).read_text(encoding="utf-8"))
        self.assertEqual(cache["FULL PLAYLIST V2/dQw4w9WgXcQ.mp3"][2], ["Pop"], "an MP3's cache entry is as before")

    def test_without_the_formats_module_only_mp3s(self):
        with mock.patch.object(DM, "_formats", lambda: None):
            self.assertEqual(list(DM.scan(self.lib, self.cache, dry=True)), ["FULL PLAYLIST V2/dQw4w9WgXcQ.mp3"])

    def test_song_keys(self):
        self.assertEqual(DM.song_key("FULL PLAYLIST V2/dQw4w9WgXcQ.mp3"), "dQw4w9WgXcQ")
        a, b = DM.song_key("Albums/One/01 Intro.flac"), DM.song_key("Albums/Two/01 Intro.flac")
        self.assertTrue(a.startswith("f-") and b.startswith("f-") and a != b, "same name, two albums, two songs")

    def test_lyrics_next_to_any_song(self):
        (self.lib / "FULL PLAYLIST V2/dQw4w9WgXcQ.lrc").write_text("[00:01.00] a", encoding="utf-8")
        (self.lib / "Albums/One/01 Intro.lrc").write_text("[00:01.00] b", encoding="utf-8")
        lrc = DM.lrc_index(self.lib)
        self.assertTrue(DM.has_lrc("FULL PLAYLIST V2/dQw4w9WgXcQ.mp3", lrc))
        self.assertTrue(DM.has_lrc("_store/dQw4w9WgXcQ.mp3", lrc), "an MP3 finds lyrics by its id, as before")
        self.assertTrue(DM.has_lrc("Albums/One/01 Intro.flac", lrc))
        self.assertFalse(DM.has_lrc("Albums/Two/01 Intro.flac", lrc), "another album's lyrics are not this song's")

    def test_theme_pool_lyrics(self):
        (self.lib / "Albums/One/01 Intro.lrc").write_text("[00:01.00] b", encoding="utf-8")
        songs = DM.scan(self.lib, self.cache, dry=True)
        counts, _sp = DM.genre_index(songs)
        pool = DM.theme_pool({"lyrics": True}, songs, counts, None, DM.lrc_index(self.lib))
        self.assertEqual(set(pool), {"Albums/One/01 Intro.flac"})


if __name__ == "__main__":
    unittest.main()

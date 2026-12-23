r"""Roadmap 55 step 1 (21 Dec 2026): the health report's "Same song in two files" items list each file's quality and
name the clearly better copy (lossless over lossy, or a much higher bitrate). Read only.
    python -m unittest tests.test_better_copies -v
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import library_health as lh  # noqa: E402
from test_library_health import MAIN, Health  # noqa: E402


def reader_for(rates, codecs=None):
    codecs = codecs or {}

    def read(path):
        name = Path(path).name
        if name not in rates:
            raise OSError("unreadable")
        return SimpleNamespace(info=SimpleNamespace(bitrate=rates[name] * 1000, codec=codecs.get(name, "")))
    return read


class Quality(unittest.TestCase):
    def test_labels(self):
        r = reader_for({"a.mp3": 320, "b.flac": 900, "c.m4a": 700}, {"c.m4a": "alac"})
        self.assertEqual(lh.quality("x/a.mp3", r)["label"], "MP3, 320 kbps")
        self.assertEqual(lh.quality("x/b.flac", r)["label"], "FLAC, lossless")
        self.assertEqual(lh.quality("x/c.m4a", r)["label"], "ALAC, lossless")
        self.assertEqual(lh.quality("x/d.opus", r)["label"], "Opus, bitrate unknown")

    def test_what_counts_as_clearly_better(self):
        q = lambda fmt, kbps, lossless=False: {"fmt": fmt, "kbps": kbps, "lossless": lossless}   # noqa: E731
        self.assertEqual(lh.better(q("FLAC", 900, True), q("MP3", 320)), 1)
        self.assertEqual(lh.better(q("MP3", 128), q("MP3", 320)), -1)
        self.assertEqual(lh.better(q("MP3", 256), q("MP3", 320)), 0)          # close: no pick
        self.assertEqual(lh.better(q("Opus", 96), q("MP3", 128)), 0)          # not 64 kbps apart
        self.assertEqual(lh.better(q("MP3", None), q("MP3", 320)), 0)         # unknown: no pick
        self.assertEqual(lh.better(q("FLAC", 900, True), q("WAV", 1411, True)), 0)
        self.assertEqual(lh.best_of({"a": q("FLAC", 900, True), "b": q("MP3", 320), "c": q("MP3", 128)}), "a")
        self.assertIsNone(lh.best_of({"a": q("MP3", 320), "b": q("MP3", 300), "c": q("MP3", 128)}))


class InTheReport(Health):
    def same(self, reader):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, title="Blackhole Sunrise", artist="Nova Band", seconds=200)
        self.put("Albums/x/03 Blackhole Sunrise.flac", b"2" * 20, title="Blackhole Sunrise", artist="Nova Band",
                 seconds=201)
        items = [it for it in self.run_scan(reader=reader)["items"] if it["kind"] == "same_song"]
        self.assertEqual(len(items), 1)
        return items[0]

    def test_the_lossless_copy_is_named(self):
        it = self.same(reader_for({"aaaaaaaaaa1.mp3": 128, "03 Blackhole Sunrise.flac": 950}))
        self.assertEqual(it["better"], "Albums/x/03 Blackhole Sunrise.flac")
        self.assertEqual(it["quality"], {MAIN + "/aaaaaaaaaa1.mp3": "MP3, 128 kbps",
                                         "Albums/x/03 Blackhole Sunrise.flac": "FLAC, lossless"})
        self.assertIn("the FLAC copy is the better one (lossless)", it["detail"])
        self.assertEqual(it["fix"], "same_song")                              # still nothing changes by itself
        self.assertEqual(it["fix_text"], lh.FIX["same_song_better"])

    def test_lossless_is_known_from_the_file_type_alone(self):
        it = self.same(reader_for({}))
        self.assertEqual(it["better"], "Albums/x/03 Blackhole Sunrise.flac")
        self.assertEqual(it["quality"][MAIN + "/aaaaaaaaaa1.mp3"], "MP3, bitrate unknown")

    def test_no_pick_between_two_close_copies(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, title="Blackhole Sunrise", artist="Nova Band", seconds=200)
        self.put(MAIN + "/aaaaaaaaaa2.mp3", b"2" * 20, title="Blackhole Sunrise", artist="Nova Band", seconds=201)
        rd = reader_for({"aaaaaaaaaa1.mp3": 256, "aaaaaaaaaa2.mp3": 320})
        it = [i for i in self.run_scan(reader=rd)["items"] if i["kind"] == "same_song"][0]
        self.assertNotIn("better", it)
        self.assertEqual(it["fix_text"], lh.FIX["same_song"])


if __name__ == "__main__":
    unittest.main()

r"""Roadmap 48a (18 Dec 2026): ReplayGain measures and tags FLAC, Ogg, Opus and M4A songs as well as MP3s.

sonomill/tags/formats.py keeps the two values in each format's own place (ID3 TXXX frames, Vorbis comments, iTunes
freeform atoms); replaygain_scan.py lists every format, keys MP3s by file name as before and other formats by songkey,
and marks a silent or unreadable song it can't download again as "kept" so repair-bad-audio leaves it alone.
    python -m unittest tests.test_replaygain_every_format -v
"""
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase, load_script, make_mp3  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402

try:
    import mutagen  # noqa: F401
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False

GAIN, PEAK = formats.RG_KEYS


class FakeFile:
    def __init__(self, tags=None):
        self.tags = tags
        self.saved = 0

    def add_tags(self):
        self.tags = {}

    def save(self):
        self.saved += 1


class _FreeForm(bytes):
    pass


class FormatsFakeFiles(unittest.TestCase):
    def test_vorbis_write_read_and_remove(self):
        f = FakeFile({"title": ["Song"]})
        with mock.patch.object(formats, "_open", return_value=f):
            formats.write_replaygain("a.flac", {GAIN: ["-3.20 dB"], PEAK: ["0.891251"]})
            self.assertEqual(f.tags["title"], ["Song"])
            self.assertEqual(formats.read_replaygain("a.flac"), {GAIN: ["-3.20 dB"], PEAK: ["0.891251"]})
            formats.write_replaygain("a.flac", {GAIN: None, PEAK: []})
            self.assertEqual(formats.read_replaygain("a.flac"), {GAIN: None, PEAK: None})
        self.assertEqual(f.tags, {"title": ["Song"]})
        self.assertEqual(f.saved, 2)

    def test_opus_and_ogg_use_vorbis_comments(self):
        for name in ("a.opus", "a.ogg"):
            f = FakeFile(None)
            with mock.patch.object(formats, "_open", return_value=f):
                formats.write_replaygain(name, {GAIN: ["+1.00 dB"], PEAK: ["0.5"]})
            self.assertEqual(f.tags, {GAIN: ["+1.00 dB"], PEAK: ["0.5"]})

    def test_m4a_uses_itunes_freeform_atoms(self):
        fake_mp4 = types.ModuleType("mutagen.mp4")
        fake_mp4.MP4FreeForm = _FreeForm
        f = FakeFile({"\xa9nam": ["Song"]})
        with mock.patch.dict(sys.modules, {"mutagen.mp4": fake_mp4}), mock.patch.object(formats, "_open", return_value=f):
            formats.write_replaygain("a.m4a", {GAIN: ["-6.50 dB"], PEAK: ["1.000000"]})
            self.assertEqual(f.tags["----:com.apple.iTunes:replaygain_track_gain"], [b"-6.50 dB"])
            self.assertIsInstance(f.tags["----:com.apple.iTunes:replaygain_track_peak"][0], _FreeForm)
            self.assertEqual(formats.read_replaygain("a.m4a"), {GAIN: ["-6.50 dB"], PEAK: ["1.000000"]})

    def test_untagged_file_reads_none(self):
        with mock.patch.object(formats, "_open", return_value=FakeFile(None)):
            self.assertEqual(formats.read_replaygain("a.flac"), {GAIN: None, PEAK: None})

    def test_unknown_format_refused(self):
        with self.assertRaises(ValueError):
            formats.write_replaygain("a.wav", {GAIN: ["1"]})
        with self.assertRaises(ValueError):
            formats.read_replaygain("a.wav")


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class RealFiles(TempCase):
    def test_mp3_round_trip(self):
        p = self.t("a.mp3")
        make_mp3(p)
        formats.write_replaygain(p, {GAIN: ["-2.00 dB"], PEAK: ["0.700000"]})
        self.assertEqual(formats.read_replaygain(p), {GAIN: ["-2.00 dB"], PEAK: ["0.700000"]})
        formats.write_replaygain(p, {GAIN: None, PEAK: None})
        self.assertEqual(formats.read_replaygain(p), {GAIN: None, PEAK: None})

    def test_flac_round_trip_keeps_other_comments(self):
        from mutagen.flac import FLAC
        from test_tag_formats import make_flac
        p = self.t("a.flac")
        make_flac(p)
        self.assertEqual(formats.read_replaygain(p), {GAIN: None, PEAK: None})
        f = FLAC(p)
        f.add_tags()
        f.tags["genre"] = ["Rock"]
        f.save()
        formats.write_replaygain(p, {GAIN: ["+1.50 dB"], PEAK: ["0.400000"]})
        self.assertEqual(formats.read_replaygain(p), {GAIN: ["+1.50 dB"], PEAK: ["0.400000"]})
        self.assertEqual(formats.read_genres(p), ["Rock"])


class Scanner(TempCase):
    def setUp(self):
        super().setUp()
        self.rg = load_script("sonomill/audio/replaygain_scan.py", "replaygain_every_format")
        self.lib = Path(self.t("library"))
        cfg = Path(self.t("config.json"))
        cfg.write_text(json.dumps({"tag_others": True}), encoding="utf-8")
        for p in (mock.patch.object(ownership, "_config_file", return_value=cfg),
                  mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": ""}),
                  mock.patch.object(self.rg, "LIB", self.lib)):
            p.start()
            self.addCleanup(p.stop)

    def song(self, *parts):
        p = self.lib.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
        return p

    def test_song_files_lists_every_format(self):
        keep = [self.song("aaaaaaaaaa1.mp3"), self.song("Albums", "01.flac"), self.song("Albums", "02.m4a"),
                self.song("Albums", "03.opus")]
        self.song("Albums", "04.wav")
        self.song("Albums", "._01.flac")
        self.song(".hidden", "x.mp3")
        self.assertEqual(self.rg.song_files(), sorted(keep))

    def test_keys(self):
        from sonomill.core import songkey
        flac = self.song("Albums", "01.flac")
        self.assertEqual(self.rg.key(self.song("aaaaaaaaaa1.mp3")), "aaaaaaaaaa1")
        self.assertEqual(self.rg.key(flac), songkey.of(flac))
        self.assertTrue(self.rg.repairable(self.lib / "aaaaaaaaaa1.mp3"))
        self.assertFalse(self.rg.repairable(flac))
        self.assertFalse(self.rg.repairable(self.lib / "Artist - Song.mp3"))

    def test_scan_marks_songs_it_cannot_download_again_as_kept(self):
        mp3, flac = self.song("aaaaaaaaaa1.mp3"), self.song("Albums", "01.flac")
        saved = {}
        with mock.patch.object(self.rg, "measure_ex", return_value=(None, "silent")), \
                mock.patch.object(self.rg, "load_cache", return_value={}), \
                mock.patch.object(self.rg, "load_bad", return_value={}), \
                mock.patch.object(self.rg, "save_cache"), \
                mock.patch.object(self.rg, "save_bad", side_effect=saved.update), \
                mock.patch("builtins.print"):
            self.rg.scan([mp3, flac], 1)
        self.assertEqual(saved["aaaaaaaaaa1"]["status"], "pending")
        self.assertEqual(saved[self.rg.key(flac)]["status"], "kept")

    def test_apply_and_rollback_a_flac(self):
        flac = self.song("Albums", "01.flac")
        k = self.rg.key(flac)
        store = {str(flac): {GAIN: ["+0.50 dB"], PEAK: None}}
        cache = {k: {"lufs": -12.0, "tp_db": -1.0}}
        with mock.patch.object(self.rg, "read_old", side_effect=lambda p: dict(store[str(p)])), \
                mock.patch.object(self.rg, "write_tags", side_effect=lambda p, v: store.__setitem__(str(p), dict(v))), \
                mock.patch.object(self.rg, "BACKUP", Path(self.t("rg-backup.jsonl"))), \
                mock.patch.object(self.rg, "busy", return_value=[]), \
                mock.patch.object(self.rg, "load_cache", return_value=cache), \
                mock.patch.object(self.rg, "load_gym", return_value=set()), mock.patch("builtins.print"):
            self.assertEqual(self.rg.apply(0, set(), False), 0)
            self.assertEqual(store[str(flac)], {GAIN: ["-6.00 dB"], PEAK: ["0.891251"]})
            self.rg.rollback()
        self.assertEqual(store[str(flac)], {GAIN: ["+0.50 dB"], PEAK: None})


if __name__ == "__main__":
    unittest.main()

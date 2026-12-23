"""sonomill/tags/formats.py (roadmap 48b, 17 Dec 2026): the Genre, Title and Artist fields of MP3, FLAC, Ogg, Opus and M4A.

MP3 and FLAC are real files written on temporary copies. Ogg, Opus and M4A use a stand-in for mutagen's file object, because
a real one needs an encoder; the stand-in checks that each format's own field name is used."""
import os
import struct
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _fixtures import TempCase, make_mp3  # noqa: E402
from sonomill.tags import formats  # noqa: E402

try:
    import mutagen  # noqa: F401
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False


def make_flac(path):
    """The smallest FLAC mutagen opens: the marker and one STREAMINFO block (44.1 kHz, stereo, 16 bit, no audio)."""
    info = struct.pack(">HH", 4096, 4096) + b"\x00" * 6
    info += ((44100 << 44) | (1 << 41) | (15 << 36)).to_bytes(8, "big") + b"\x00" * 16
    Path(path).write_bytes(b"fLaC" + bytes([0x80, 0, 0, len(info)]) + info)


class FakeTags(dict):
    pass


class FakeFile:
    def __init__(self, tags=None):
        self.tags = tags
        self.saved = 0

    def add_tags(self):
        self.tags = FakeTags()

    def save(self):
        self.saved += 1


def fake_mutagen(f):
    return mock.patch.dict(sys.modules, {"mutagen": types.SimpleNamespace(File=lambda p: f)})


class KindTest(unittest.TestCase):
    def test_each_extension_maps_to_its_field_family(self):
        self.assertEqual(formats.kind("a.mp3"), "id3")
        self.assertEqual(formats.kind("A.MP3"), "id3")
        for ext in (".flac", ".ogg", ".oga", ".opus"):
            self.assertEqual(formats.kind("song" + ext), "vorbis")
        for ext in (".m4a", ".mp4"):
            self.assertEqual(formats.kind("song" + ext), "mp4")
        self.assertEqual(formats.kind("cover.jpg"), "")
        self.assertFalse(formats.supported("notes.txt"))

    def test_unknown_files_read_empty_and_refuse_writes(self):
        self.assertEqual(formats.read("song.wav"), {"title": "", "artist": "", "genre": []})
        with self.assertRaises(ValueError):
            formats.write_genres("song.wav", ["Pop"])


class VorbisAndMp4Test(unittest.TestCase):
    def test_vorbis_comments_use_genre_title_artist(self):
        f = FakeFile(FakeTags(title=["Song"], artist=["Band"], genre=["Rock", "Indie"]))
        with fake_mutagen(f):
            self.assertEqual(formats.read("x.opus"), {"title": "Song", "artist": "Band", "genre": ["Rock", "Indie"]})
            formats.write_genres("x.ogg", ["Pop", "Gym"])
        self.assertEqual(f.tags["genre"], ["Pop", "Gym"])
        self.assertEqual(f.tags["title"], ["Song"])
        self.assertEqual(f.saved, 1)

    def test_empty_list_removes_the_vorbis_genre(self):
        f = FakeFile(FakeTags(genre=["Rock"], title=["Song"]))
        with fake_mutagen(f):
            formats.write_genres("x.flac", [])
        self.assertNotIn("genre", f.tags)
        self.assertEqual(f.tags["title"], ["Song"])

    def test_untagged_file_gets_tags_added(self):
        f = FakeFile(None)
        with fake_mutagen(f):
            self.assertEqual(formats.read("x.m4a")["genre"], [])
            formats.write_genres("x.m4a", ["Phonk"])
        self.assertEqual(f.tags["\xa9gen"], ["Phonk"])

    def test_mp4_uses_its_atoms_and_drops_the_numbered_genre(self):
        f = FakeFile(FakeTags({"\xa9nam": ["Song"], "\xa9ART": ["Band"], "\xa9gen": ["Rock"], "gnre": [17]}))
        with fake_mutagen(f):
            self.assertEqual(formats.read("x.m4a"), {"title": "Song", "artist": "Band", "genre": ["Rock"]})
            formats.write_genres("x.mp4", ["Hip Hop"])
        self.assertEqual(f.tags["\xa9gen"], ["Hip Hop"])
        self.assertNotIn("gnre", f.tags)
        self.assertEqual(f.tags["\xa9nam"], ["Song"])

    def test_a_file_mutagen_cannot_read_is_an_error_not_a_silent_skip(self):
        with fake_mutagen(None):
            with self.assertRaises(ValueError):
                formats.write_genres("broken.flac", ["Pop"])


@unittest.skipUnless(HAVE_MUTAGEN, "needs mutagen")
class RealFilesTest(TempCase):
    def test_mp3_multi_valued_genre_round_trip(self):
        p = self.t("a.mp3")
        make_mp3(p)
        formats.write_genres(p, ["Hip Hop", "Phonk", "Gym"])
        self.assertEqual(formats.read_genres(p), ["Hip Hop", "Phonk", "Gym"])
        formats.write_genres(p, [])
        self.assertEqual(formats.read_genres(p), [])

    def test_flac_round_trip_keeps_other_comments(self):
        from mutagen.flac import FLAC
        p = self.t("a.flac")
        make_flac(p)
        self.assertEqual(formats.read(p), {"title": "", "artist": "", "genre": []})
        f = FLAC(p)
        f.add_tags()
        f.tags["title"] = ["Song"]
        f.save()
        formats.write_genres(p, ["Rock", "Indie"])
        self.assertEqual(formats.read(p), {"title": "Song", "artist": "", "genre": ["Rock", "Indie"]})
        formats.write_genres(p, [])
        self.assertEqual(formats.read(p), {"title": "Song", "artist": "", "genre": []})


class CallersTest(unittest.TestCase):
    """The genre tagger, the activity tags and the tempo tags all go through formats."""
    def test_writers_and_readers_use_formats(self):
        from sonomill.tags import activity_tags as at
        from _fixtures import load_script
        gt = load_script("sonomill/tags/genre_tagger.py", "genre_tagger_formats_test")
        from sonomill.audio import tempo_tags as tt
        with mock.patch.object(formats, "write_genres") as w, \
                mock.patch.object(formats, "read", return_value={"title": "", "artist": "", "genre": ["X"]}) as r:
            gt.write_genres("a.flac", ["Pop"])
            at.write_genres("b.opus", ["Gym"])
            self.assertEqual(gt.read_tags("a.flac")["genre"], ["X"])
            self.assertEqual(at.read_genres("b.opus"), ["X"])
            self.assertEqual(tt.read_tags("c.m4a")["genre"], ["X"])
        self.assertEqual([c.args for c in w.call_args_list], [("a.flac", ["Pop"]), ("b.opus", ["Gym"])])
        self.assertEqual(r.call_count, 3)


if __name__ == "__main__":
    unittest.main()

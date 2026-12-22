r"""Roadmap 48i step 1 (18 Dec 2026): chapter marks are the strongest mix signal.

formats.chapters() reads a file's chapters (ID3 CHAP frames, Vorbis CHAPTERnnn comments, MP4 chapters), read only;
mix-detect reads them for every track of 6 min or more and classes a file with 2 or more chapters as a mix.
    python -m unittest tests.test_mix_chapters -v
"""
import csv
import json
import os
import shutil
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
from sonomill.tags import formats  # noqa: E402
from sonomill.audio import mix_detect as md  # noqa: E402
from sonomill.core import ndread  # noqa: E402,F401  (loaded, so a test can put a stand-in in its place)


class Tags(dict):
    pass


class VorbisChapters(TempCase):
    def chapters_of(self, tags):
        p = self.t("a.flac")
        Path(p).write_bytes(b"x")
        with mock.patch.object(formats, "_open", return_value=types.SimpleNamespace(tags=tags)):
            return formats.chapters(p)

    def test_reads_numbered_chapters_in_time_order(self):
        tags = Tags({"CHAPTER002": ["00:04:10.500"], "CHAPTER002NAME": ["Second"],
                     "CHAPTER001": ["00:00:00.000"], "CHAPTER001NAME": ["First"], "GENRE": ["Mix"]})
        self.assertEqual(self.chapters_of(tags), [(0.0, "First"), (250.5, "Second")])

    def test_chapter_without_a_name_keeps_its_time(self):
        self.assertEqual(self.chapters_of(Tags({"chapter001": ["01:00"]})), [(60.0, "")])

    def test_bad_time_is_skipped_and_no_tags_is_empty(self):
        self.assertEqual(self.chapters_of(Tags({"CHAPTER001": ["soon"]})), [])
        self.assertEqual(self.chapters_of(None), [])


class Mp4Chapters(TempCase):
    def test_reads_mutagens_chapter_list(self):
        p = self.t("a.m4a")
        Path(p).write_bytes(b"x")
        chs = [types.SimpleNamespace(start=95.0, title="Two"), types.SimpleNamespace(start=0.0, title="One")]
        with mock.patch.object(formats, "_open", return_value=types.SimpleNamespace(chapters=chs)):
            self.assertEqual(formats.chapters(p), [(0.0, "One"), (95.0, "Two")])


class Unreadable(TempCase):
    def test_unknown_format_and_errors_give_no_chapters(self):
        self.assertEqual(formats.chapters(self.t("a.wav")), [])
        p = self.t("a.flac")
        Path(p).write_bytes(b"x")
        with mock.patch.object(formats, "_open", side_effect=ValueError("broken")):
            self.assertEqual(formats.chapters(p), [])


class Classify(unittest.TestCase):
    def test_chapters_win_over_every_other_signal(self):
        cls, why = md.classify("Song name", "", 45, None, 10, chapters=12)
        self.assertEqual((cls, why[0]), ("mix", "12 chapters"))
        cls, _ = md.classify("10 hours loop", "", 600, None, 10, chapters=3)
        self.assertEqual(cls, "mix")

    def test_one_chapter_is_not_a_mix(self):
        self.assertEqual(md.classify("Prog epic", "", 25, None, 10, chapters=1)[0], "likely_mix")
        self.assertEqual(md.classify("Live jam", "", 12, None, 10, chapters=0)[0], "long_song")


class FullRun(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library"))
        (self.lib / "x").mkdir(parents=True)
        for name in ("mixvid00001.mp3", "longsong001.flac", "short000001.mp3"):
            (self.lib / "x" / name).write_bytes(b"x")
        db = self.t("nd.db")
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE media_file (id, path, title, artist, album, duration, missing, library_id)")
        con.executemany("INSERT INTO media_file VALUES (?,?,?,?,?,?,0,1)", [
            ("m1", "x/mixvid00001.mp3", "Chill evening", "Uploader", "", 3600),
            ("m2", "/elsewhere/longsong001.flac", "Epic", "Band", "", 900),
            ("m3", "x/short000001.mp3", "Short", "Band", "", 200)])
        con.commit(); con.close()
        self.out = Path(self.t("digest"))
        self.out.mkdir()

        def copy(_db):
            dst = self.t("snap", "nd.db")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(db, dst)
            return dst

        fake_nd = types.ModuleType("ndread")
        fake_nd.lib_sql = lambda *a, **k: (" library_id in (1) ", [])
        self.read = []

        def chapters(path):
            self.read.append(Path(path).name)
            return [(0, "a"), (200, "b"), (400, "c")] if Path(path).name.startswith("mixvid") else []

        for p in (mock.patch.object(md, "db_copy", copy), mock.patch("sonomill.core.ndread", fake_nd),
                  mock.patch.object(md, "OUT_TSV", self.out / "mix-candidates.tsv"),
                  mock.patch.object(md, "OUT_MD", self.out / "mix-candidates.md"),
                  mock.patch.object(md, "OUT_CHAPTERS", self.out / "mix-chapters.json"),
                  mock.patch.object(formats, "chapters", chapters)):
            p.start()
            self.addCleanup(p.stop)

    def test_chaptered_file_is_a_mix_and_short_tracks_are_not_read(self):
        self.assertEqual(md.main(["--db", "unused", "--lib", str(self.lib)]), 0)
        with open(self.out / "mix-candidates.tsv", encoding="utf-8") as f:
            rows = {r["id"]: r for r in csv.DictReader(f, delimiter="\t")}
        self.assertEqual((rows["m1"]["class"], rows["m1"]["chapters"]), ("mix", "3"))
        self.assertIn("3 chapters", rows["m1"]["reasons"])
        self.assertEqual((rows["m2"]["class"], rows["m2"]["chapters"]), ("long_song", "0"))
        self.assertNotIn("m3", rows)
        self.assertEqual(sorted(self.read), ["longsong001.flac", "mixvid00001.mp3"])
        items = json.loads((self.out / "mix-chapters.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(items, {"mixvid00001": {"title": "Chill evening", "artist": "Uploader", "seconds": 3600, "path": items["mixvid00001"]["path"],
                                                 "chapters": [[0, "a"], [200, "b"], [400, "c"]]}})
        self.assertTrue((self.lib / items["mixvid00001"]["path"]).is_file())
        self.assertIn("Files with 2 or more chapters: 1.", (self.out / "mix-candidates.md").read_text(encoding="utf-8"))


class RealFiles(TempCase):
    """Needs the real mutagen (CI has it; the cloud sandbox uses a stand-in, so these fail there only)."""

    def test_mp3_chap_frames(self):
        from mutagen.id3 import ID3, CHAP, TIT2
        from _fixtures import make_mp3
        p = self.t("a.mp3")
        make_mp3(p)
        t = ID3(p)
        t.add(CHAP(element_id="c1", start_time=180000, end_time=360000, sub_frames=[TIT2(encoding=3, text=["Song B"])]))
        t.add(CHAP(element_id="c0", start_time=0, end_time=180000, sub_frames=[TIT2(encoding=3, text=["Song A"])]))
        t.save(p)
        self.assertEqual(formats.chapters(p), [(0.0, "Song A"), (180.0, "Song B")])

    def test_mp3_without_tags_or_chapters(self):
        from _fixtures import make_mp3
        p = self.t("a.mp3")
        make_mp3(p, frames={"TIT2": "Plain"})
        self.assertEqual(formats.chapters(p), [])


if __name__ == "__main__":
    unittest.main()

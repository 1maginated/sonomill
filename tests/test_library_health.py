r"""Roadmap 48f step 1 (18 Dec 2026): the read-only library health report.
    python -m unittest tests.test_library_health -v
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from _fixtures import TempCase  # noqa: E402
from sonomill.tags import formats, ownership  # noqa: E402
from sonomill.ops import library_health as lh  # noqa: E402

MAIN = "FULL PLAYLIST V2"


def id3(body_len):
    """An ID3v2.4 header claiming body_len bytes of tags, followed by that many filler bytes."""
    size = bytes([(body_len >> 21) & 0x7F, (body_len >> 14) & 0x7F, (body_len >> 7) & 0x7F, body_len & 0x7F])
    return b"ID3\x04\x00\x00" + size + b"T" * body_len


class Health(TempCase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.t("library"))
        self.main = self.lib / MAIN
        cfg = Path(self.t("config.json"))
        cfg.write_text("{}", encoding="utf-8")
        self.tags = {}
        self.lengths = {}
        self.covers = set()
        for p in (mock.patch.object(ownership, "_config_file", return_value=cfg),
                  mock.patch.dict(os.environ, {"SONO_TAG_OTHERS": ""}),
                  mock.patch.object(formats, "read", lambda p: self.tags.get(Path(p).name, dict(formats.EMPTY))),
                  mock.patch.object(formats, "length", lambda p: self.lengths.get(Path(p).name, 200.0)),
                  mock.patch.object(formats, "has_cover", lambda p: Path(p).name in self.covers)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel, data, title="", artist="", genre=("Pop",), seconds=200.0, cover=True):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        self.tags[p.name] = {"title": title or p.stem, "artist": artist, "genre": list(genre)}
        self.lengths[p.name] = seconds
        if cover:
            self.covers.add(p.name)
        return p

    def run_scan(self, **kw):
        return lh.scan(self.lib, self.main, **kw)

    def kinds(self, rep):
        return {(it["kind"], tuple(it["keys"])) for it in rep["items"]}


class Copies(Health):
    def test_same_audio_with_different_tags_is_one_item(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", id3(20) + b"A" * 500, title="One")
        self.put("Albums/x/aaaaaaaaaa2.mp3", id3(64) + b"A" * 500, title="Two")
        self.put(MAIN + "/aaaaaaaaaa3.mp3", id3(20) + b"B" * 500, title="Three")
        rep = self.run_scan()
        copies = [it for it in rep["items"] if it["kind"] == "copies"]
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0]["keys"], ["aaaaaaaaaa1", "aaaaaaaaaa2"])
        self.assertEqual(copies[0]["paths"], ["Albums/x/aaaaaaaaaa2.mp3", MAIN + "/aaaaaaaaaa1.mp3"])
        self.assertEqual(rep["counts"]["copies"], 1)

    def test_one_song_in_store_and_main_folder_is_not_a_copy(self):
        self.put("_store/aaaaaaaaaa1.mp3", id3(20) + b"A" * 500)
        self.put(MAIN + "/aaaaaaaaaa1.mp3", id3(20) + b"A" * 500)
        self.assertEqual(self.run_scan()["counts"]["copies"], 0)

    def test_audio_span_skips_both_id3_tags(self):
        p = self.put("x/a.mp3", id3(30) + b"C" * 300 + b"TAG" + b"\x00" * 125)
        self.assertEqual(lh.audio_span(p), (40, 340))


class PerFile(Health):
    def test_broken_from_replaygain_list_and_from_no_length(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"x" * 10)
        self.put("Albums/x/01 Intro.flac", b"y" * 10, seconds=0.0)
        rep = self.run_scan(bad={"aaaaaaaaaa1": {"reason": "silent", "status": "gave_up"}})
        broken = {it["paths"][0]: it for it in rep["items"] if it["kind"] == "broken"}
        self.assertEqual(broken[MAIN + "/aaaaaaaaaa1.mp3"]["fix"], "redownload")
        self.assertEqual(broken[MAIN + "/aaaaaaaaaa1.mp3"]["detail"], "silent")
        self.assertEqual(broken["Albums/x/01 Intro.flac"]["fix"], "replace")

    def test_cover_in_folder_counts_and_fix_depends_on_owner(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, cover=False)
        self.put("Albums/x/01 Intro.flac", b"2" * 11, cover=False)
        (self.lib / "Albums" / "x" / "Folder.jpg").write_bytes(b"jpg")
        self.put("Albums/y/02 Outro.flac", b"3" * 12, cover=False)
        rep = self.run_scan()
        fixes = {it["paths"][0]: it["fix"] for it in rep["items"] if it["kind"] == "no_cover"}
        self.assertEqual(fixes, {MAIN + "/aaaaaaaaaa1.mp3": "make_cover", "Albums/y/02 Outro.flac": "find_cover"})

    def test_no_genre_fix_follows_the_tagging_switch(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, genre=())
        self.put("Albums/x/01 Intro.flac", b"2" * 11, genre=())
        fixes = {it["paths"][0]: it["fix"] for it in self.run_scan()["items"] if it["kind"] == "no_genre"}
        self.assertEqual(fixes, {MAIN + "/aaaaaaaaaa1.mp3": "tag_genre", "Albums/x/01 Intro.flac": "tag_genre_off"})

    def test_formats_it_cant_read_are_only_checked_for_copies(self):
        self.put("Albums/x/old.wma", b"w" * 10, genre=(), cover=False, seconds=0.0)
        self.assertEqual(self.run_scan()["items"], [])


class SameSong(Health):
    def test_same_title_and_length_different_audio(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, title="Blackhole Sunrise", artist="Nova Band", seconds=200)
        self.put("Albums/x/03 Blackhole Sunrise.flac", b"2" * 20, title="Blackhole Sunrise", artist="Nova Band",
                 seconds=201.5)
        self.put(MAIN + "/aaaaaaaaaa2.mp3", b"3" * 30, title="Blackhole Sunrise (slowed)", artist="Nova Band",
                 seconds=260)
        self.put(MAIN + "/aaaaaaaaaa3.mp3", b"4" * 40, title="Blackhole Sunrise", artist="Nova Band", seconds=320)
        same = [it for it in self.run_scan()["items"] if it["kind"] == "same_song"]
        self.assertEqual(len(same), 1)
        self.assertEqual(sorted(same[0]["paths"]), sorted([MAIN + "/aaaaaaaaaa1.mp3", "Albums/x/03 Blackhole Sunrise.flac"]))


class IgnoreAndOutput(Health):
    def test_ignored_items_are_counted_not_listed(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, genre=())
        rep = self.run_scan(ignore={"no_genre:aaaaaaaaaa1"})
        self.assertEqual((rep["items"], rep["ignored"], rep["counts"]["no_genre"]), ([], 1, 0))
        self.assertEqual([it["id"] for it in rep["ignored_items"]], ["no_genre:aaaaaaaaaa1"])

    def test_main_writes_json_and_markdown_only(self):
        self.put(MAIN + "/aaaaaaaaaa1.mp3", b"1" * 10, genre=())
        digest, nav = Path(self.t("nav", "digest")), Path(self.t("nav"))
        digest.mkdir(parents=True)
        (digest / "library-health-ignore.json").write_text(json.dumps({"ids": []}), encoding="utf-8")
        with mock.patch.object(lh, "_paths", return_value=(self.lib, self.main, digest, nav)):
            self.assertEqual(lh.main([]), 0)
        rep = json.loads((digest / "library-health.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["counts"]["no_genre"], 1)
        md = (digest / "library-health.md").read_text(encoding="utf-8")
        self.assertIn("## No genre (1)", md)
        self.assertEqual(sorted(x.name for x in digest.iterdir()),
                         ["library-health-ignore.json", "library-health.json", "library-health.md"])


class HasCover(TempCase):
    def test_unknown_format_or_unreadable_file_has_no_cover(self):
        self.assertFalse(formats.has_cover(self.t("a.wav")))
        p = self.t("a.flac")
        Path(p).write_bytes(b"x")
        with mock.patch.object(formats, "_open", side_effect=ValueError("broken")):
            self.assertFalse(formats.has_cover(p))


class RealFiles(TempCase):
    """Needs the real mutagen (CI has it; the cloud sandbox uses a stand-in)."""

    def test_mp3_with_and_without_a_picture(self):
        from _fixtures import make_mp3, jpeg_bytes
        a, b = self.t("a.mp3"), self.t("b.mp3")
        make_mp3(a, picture=jpeg_bytes())
        make_mp3(b, frames={"TIT2": "No art"})
        self.assertTrue(formats.has_cover(a))
        self.assertFalse(formats.has_cover(b))


if __name__ == "__main__":
    unittest.main()

"""Roadmap 48g step 1: the rename preview is read-only and plans names from tags (sonomill/ops/rename_plan.py)."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from sonomill.ops import rename_plan as rp


def _song(lib, rel, data=b"x"):
    p = Path(lib) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def _reader(table):
    def read(path):
        out = dict.fromkeys(rp.FIELDS, "")
        out.update(table.get(Path(path).name, {}))
        return out
    return read


def _plan(lib, table, **kw):
    return rp.plan(lib, read=_reader(table), clock=lambda: 1000, **kw)


def _row(rep, frm):
    return next(r for r in rep["rows"] if r["from"] == frm)


class TestTarget(unittest.TestCase):
    def test_album_track_and_disc(self):
        tags = {"artist": "Nujabes", "album": "Modal Soul", "title": "Feather", "track": "3/14", "disc": "1/1"}
        self.assertEqual(rp.target(tags, ".FLAC"), "Nujabes/Modal Soul/03 Feather.flac")
        tags["disc"] = "2/2"
        self.assertEqual(rp.target(tags, ".flac"), "Nujabes/Modal Soul/2-03 Feather.flac")

    def test_album_artist_wins_over_artist(self):
        tags = {"artist": "Guest", "albumartist": "Various Artists", "album": "Comp", "title": "Song", "track": "1"}
        self.assertEqual(rp.target(tags, ".mp3"), "Various Artists/Comp/01 Song.mp3")

    def test_no_album_goes_to_singles_and_no_track_leaves_no_gap(self):
        self.assertEqual(rp.target({"artist": "A", "title": "T"}, ".m4a"), "A/Singles/T.m4a")

    def test_needs_title_and_artist(self):
        self.assertEqual(rp.target({"artist": "A", "title": ""}, ".mp3"), "")
        self.assertEqual(rp.target({"artist": "", "title": "T"}, ".mp3"), "")

    def test_names_every_system_can_hold(self):
        tags = {"artist": "AC/DC", "album": 'What? "Live" <1>...', "title": "CON", "track": "1"}
        self.assertEqual(rp.target(tags, ".mp3"), "AC_DC/What_ _Live_ _1_/01 CON.mp3")
        self.assertEqual(rp.clean("CON"), "CON_")
        self.assertEqual(rp.clean("nul.txt"), "nul.txt_")
        self.assertEqual(rp.clean("x" * 150), "x" * rp.PART_MAX)
        self.assertEqual(rp.clean("trailing. . "), "trailing")

    def test_custom_template_and_unknown_field_kept_as_text(self):
        tags = {"artist": "A", "album": "B", "title": "T", "year": "2019-05-01"}
        self.assertEqual(rp.target(tags, ".mp3", "{year} - {album}/{title}"), "2019-05-01 - B/T.mp3")
        self.assertEqual(rp.target(tags, ".mp3", "{artist}/{nope}/{title}"), "A/{nope}/T.mp3")

    def test_numbers(self):
        for value, expected in [("3", 3), ("03/12", 3), ("", 0), ("x", 0), (None, 0)]:
            self.assertEqual(rp._num(value), expected, value)


class _Lib(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.lib = self.tmp / "lib"

    def tearDown(self):
        self._tmp.cleanup()


class TestPlan(_Lib):
    def test_statuses_and_keys(self):
        lib = self.lib
        _song(lib, "old/x.flac")
        _song(lib, "old/x.lrc")
        _song(lib, "A/Singles/T.mp3")
        _song(lib, "loose/notags.ogg")
        rep = _plan(lib, {"x.flac": {"artist": "A", "album": "B", "title": "X", "track": "2"},
                          "T.mp3": {"artist": "A", "title": "T"}})
        mv = _row(rep, "old/x.flac")
        self.assertEqual((mv["status"], mv["to"]), ("move", "A/B/02 X.flac"))
        self.assertEqual(mv["with"], ["old/x.lrc"])
        self.assertTrue(mv["old_key"].startswith("f-") and mv["new_key"].startswith("f-"))
        self.assertNotEqual(mv["old_key"], mv["new_key"])
        same = _row(rep, "A/Singles/T.mp3")
        self.assertEqual((same["status"], same["old_key"], same["new_key"]), ("same", "T", "T"))
        self.assertEqual(_row(rep, "loose/notags.ogg")["status"], "no_tags")
        self.assertEqual(rep["counts"], {"move": 1, "same": 1, "no_tags": 1, "clash": 0, "too_long": 0})
        self.assertEqual(rep["at"], 1000)

    def test_sonomills_own_songs_are_never_planned(self):
        import sonopaths
        _song(self.lib, "%s/dQw4w9WgXcQ.mp3" % sonopaths.MAIN_NAME)
        _song(self.lib, "_store/abcdefghijk.mp3")
        _song(self.lib, "Sources/sc-artist/sc-123.mp3")
        rep = _plan(self.lib, {n: {"artist": "A", "title": "T"}
                               for n in ("dQw4w9WgXcQ.mp3", "abcdefghijk.mp3", "sc-123.mp3")})
        self.assertEqual((rep["files"], rep["rows"]), (0, []))

    def test_never_moves_into_sonomills_folders(self):
        _song(self.lib, "mine/a.flac")
        rep = _plan(self.lib, {"a.flac": {"artist": "Sources", "album": "X", "title": "T"}})
        self.assertEqual(_row(rep, "mine/a.flac")["status"], "clash")

    def test_two_songs_one_path_both_stay(self):
        _song(self.lib, "one/a.mp3")
        _song(self.lib, "two/b.mp3")
        same = {"artist": "A", "album": "B", "title": "T", "track": "1"}
        rep = _plan(self.lib, {"a.mp3": same, "b.mp3": same})
        self.assertEqual({r["status"] for r in rep["rows"]}, {"clash"})
        self.assertTrue(all(r["new_key"] == "" for r in rep["rows"]))

    def test_case_only_differences_clash(self):
        _song(self.lib, "one/a.mp3")
        _song(self.lib, "two/b.mp3")
        rep = _plan(self.lib, {"a.mp3": {"artist": "abba", "title": "T"}, "b.mp3": {"artist": "ABBA", "title": "t"}})
        self.assertEqual(rep["counts"]["clash"], 2)

    def test_file_already_there_that_stays(self):
        _song(self.lib, "one/a.mp3")
        _song(self.lib, "A/Singles/T.mp3")          # no tags: stays, and is in the way
        rep = _plan(self.lib, {"a.mp3": {"artist": "A", "title": "T"}})
        self.assertEqual(_row(rep, "one/a.mp3")["status"], "clash")
        self.assertEqual(_row(rep, "A/Singles/T.mp3")["status"], "no_tags")

    def test_non_audio_file_in_the_way(self):
        _song(self.lib, "one/a.flac")
        _song(self.lib, "A/Singles/T.flac")
        rep = _plan(self.lib, {"a.flac": {"artist": "A", "title": "T"}}, files=[self.lib / "one/a.flac"])
        self.assertEqual(_row(rep, "one/a.flac")["status"], "clash")

    def test_moving_onto_a_file_that_moves_away_is_fine(self):
        _song(self.lib, "one/a.flac")
        _song(self.lib, "A/Singles/T.flac")
        rep = _plan(self.lib, {"a.flac": {"artist": "A", "title": "T"}, "T.flac": {"artist": "Z", "title": "Q"}})
        self.assertEqual(_row(rep, "one/a.flac")["status"], "move")
        self.assertEqual(_row(rep, "A/Singles/T.flac")["to"], "Z/Singles/Q.flac")

    def test_too_long_for_windows(self):
        _song(self.lib, "x/a.mp3")
        long = "w" * 99
        rep = _plan(self.lib, {"a.mp3": {"artist": long, "album": long, "title": long}})
        self.assertEqual(_row(rep, "x/a.mp3")["status"], "too_long")

    def test_changes_nothing(self):
        p = _song(self.lib, "old/x.flac", b"audio")
        before = sorted(str(x) for x in self.lib.rglob("*"))
        _plan(self.lib, {"x.flac": {"artist": "A", "title": "X"}})
        self.assertEqual(sorted(str(x) for x in self.lib.rglob("*")), before)
        self.assertEqual(p.read_bytes(), b"audio")


class TestOutput(_Lib):
    def test_markdown_lists_what_would_change(self):
        _song(self.lib, "old/x.flac")
        _song(self.lib, "old/notags.flac")
        rep = _plan(self.lib, {"x.flac": {"artist": "A", "title": "X"}})
        # "|" can't be in a Windows file name, but Linux and macOS libraries can have it: the table must escape it.
        rep["rows"].append({"status": "no_tags", "from": "old/y|z.flac", "to": "", "detail": "", "old_key": "",
                            "new_key": "", "with": []})
        md = rp.markdown(rep)
        self.assertIn("Nothing has moved", md)
        self.assertIn("- Would move: 1", md)
        self.assertIn("| move | old/x.flac | A/Singles/X.flac |", md)
        self.assertIn("old/y\\|z.flac | (stays)", md)

    def test_main_writes_both_files(self):
        _song(self.lib, "old/x.flac")
        out = self.tmp / "d"
        with mock.patch.object(rp.sonopaths, "LIB", self.lib), \
                mock.patch.object(rp, "OUT_JSON", out / "rename-preview.json"), \
                mock.patch.object(rp, "OUT_MD", out / "rename-preview.md"), \
                mock.patch.object(rp, "tags_of", _reader({"x.flac": {"artist": "A", "title": "X"}})):
            self.assertEqual(rp.main(["--template", "{artist}/{title}"]), 0)
        rep = json.loads((out / "rename-preview.json").read_text())
        self.assertEqual((rep["template"], rep["counts"]["move"]), ("{artist}/{title}", 1))
        self.assertTrue((out / "rename-preview.md").exists())


class TestTagsOf(unittest.TestCase):
    def _mutagen(self, result):
        calls = []

        def fake_file(path, easy=False):
            calls.append(easy)
            if isinstance(result, Exception):
                raise result
            return result
        patcher = mock.patch.dict(sys.modules, {"mutagen": types.SimpleNamespace(File=fake_file)})
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_reads_easy_tags(self):
        tags = {"artist": ["A"], "albumartist": ["AA"], "album": ["B"], "title": [" T "], "tracknumber": ["4/9"],
                "discnumber": ["2"], "date": ["2019-05-01"]}
        calls = self._mutagen(types.SimpleNamespace(tags=tags))
        got = rp.tags_of("x.flac")
        self.assertEqual(calls, [True])
        self.assertEqual(got, {"artist": "A", "albumartist": "AA", "album": "B", "title": "T", "track": "4/9",
                               "disc": "2", "year": "2019"})

    def test_unreadable_or_untagged_is_empty(self):
        for result in (None, ValueError("bad"), types.SimpleNamespace(tags=None)):
            with self.subTest(result=result):
                self._mutagen(result)
                self.assertEqual(rp.tags_of("x.flac"), dict.fromkeys(rp.FIELDS, ""))


if __name__ == "__main__":
    unittest.main()

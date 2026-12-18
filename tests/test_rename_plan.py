"""Roadmap 48g step 1: the rename preview is read-only and plans names from tags (sonomill/ops/rename_plan.py)."""
import json
from pathlib import Path

import pytest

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


class TestTarget:
    def test_album_track_and_disc(self):
        tags = {"artist": "Nujabes", "album": "Modal Soul", "title": "Feather", "track": "3/14", "disc": "1/1"}
        assert rp.target(tags, ".FLAC") == "Nujabes/Modal Soul/03 Feather.flac"
        tags["disc"] = "2/2"
        assert rp.target(tags, ".flac") == "Nujabes/Modal Soul/2-03 Feather.flac"

    def test_album_artist_wins_over_artist(self):
        tags = {"artist": "Guest", "albumartist": "Various Artists", "album": "Comp", "title": "Song", "track": "1"}
        assert rp.target(tags, ".mp3") == "Various Artists/Comp/01 Song.mp3"

    def test_no_album_goes_to_singles_and_no_track_leaves_no_gap(self):
        assert rp.target({"artist": "A", "title": "T"}, ".m4a") == "A/Singles/T.m4a"

    def test_needs_title_and_artist(self):
        assert rp.target({"artist": "A", "title": ""}, ".mp3") == ""
        assert rp.target({"artist": "", "title": "T"}, ".mp3") == ""

    def test_names_every_system_can_hold(self):
        tags = {"artist": "AC/DC", "album": 'What? "Live" <1>...', "title": "CON", "track": "1"}
        assert rp.target(tags, ".mp3") == 'AC_DC/What_ _Live_ _1_/01 CON.mp3'
        assert rp.clean("CON") == "CON_"
        assert rp.clean("nul.txt") == "nul.txt_"
        assert rp.clean("x" * 150) == "x" * rp.PART_MAX
        assert rp.clean("trailing. . ") == "trailing"

    def test_custom_template_and_unknown_field_kept_as_text(self):
        tags = {"artist": "A", "album": "B", "title": "T", "year": "2019-05-01"}
        assert rp.target(tags, ".mp3", "{year} - {album}/{title}") == "2019-05-01 - B/T.mp3"
        assert rp.target(tags, ".mp3", "{artist}/{nope}/{title}") == "A/{nope}/T.mp3"


class TestPlan:
    def test_statuses_and_keys(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "old/x.flac")
        _song(lib, "old/x.lrc")
        _song(lib, "A/Singles/T.mp3")
        _song(lib, "loose/notags.ogg")
        rep = _plan(lib, {"x.flac": {"artist": "A", "album": "B", "title": "X", "track": "2"},
                          "T.mp3": {"artist": "A", "title": "T"}})
        mv = _row(rep, "old/x.flac")
        assert mv["status"] == "move" and mv["to"] == "A/B/02 X.flac"
        assert mv["with"] == ["old/x.lrc"]
        assert mv["old_key"].startswith("f-") and mv["new_key"].startswith("f-") and mv["old_key"] != mv["new_key"]
        same = _row(rep, "A/Singles/T.mp3")
        assert same["status"] == "same" and same["new_key"] == same["old_key"] == "T"
        assert _row(rep, "loose/notags.ogg")["status"] == "no_tags"
        assert rep["counts"] == {"move": 1, "same": 1, "no_tags": 1, "clash": 0, "too_long": 0}
        assert rep["at"] == 1000

    def test_sonomills_own_songs_are_never_planned(self, tmp_path):
        import sonopaths
        lib = tmp_path / "lib"
        _song(lib, "%s/dQw4w9WgXcQ.mp3" % sonopaths.MAIN_NAME)
        _song(lib, "_store/abcdefghijk.mp3")
        _song(lib, "Sources/sc-artist/sc-123.mp3")
        rep = _plan(lib, {n: {"artist": "A", "title": "T"} for n in ("dQw4w9WgXcQ.mp3", "abcdefghijk.mp3", "sc-123.mp3")})
        assert rep["files"] == 0 and rep["rows"] == []

    def test_never_moves_into_sonomills_folders(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "mine/a.flac")
        rep = _plan(lib, {"a.flac": {"artist": "Sources", "album": "X", "title": "T"}})
        assert _row(rep, "mine/a.flac")["status"] == "clash"

    def test_two_songs_one_path_both_stay(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "one/a.mp3")
        _song(lib, "two/b.mp3")
        same = {"artist": "A", "album": "B", "title": "T", "track": "1"}
        rep = _plan(lib, {"a.mp3": same, "b.mp3": same})
        assert {r["status"] for r in rep["rows"]} == {"clash"}
        assert all(r["new_key"] == "" for r in rep["rows"])

    def test_case_only_differences_clash(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "one/a.mp3")
        _song(lib, "two/b.mp3")
        rep = _plan(lib, {"a.mp3": {"artist": "abba", "title": "T"}, "b.mp3": {"artist": "ABBA", "title": "t"}})
        assert rep["counts"]["clash"] == 2

    def test_file_already_there_that_stays(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "one/a.mp3")
        _song(lib, "A/Singles/T.mp3")          # no tags: stays, and is in the way
        rep = _plan(lib, {"a.mp3": {"artist": "A", "title": "T"}})
        assert _row(rep, "one/a.mp3")["status"] == "clash"
        assert _row(rep, "A/Singles/T.mp3")["status"] == "no_tags"

    def test_non_audio_file_in_the_way(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "one/a.flac")
        _song(lib, "A/Singles/T.flac")
        rep = _plan(lib, {"a.flac": {"artist": "A", "title": "T"}}, files=[lib / "one/a.flac"])
        assert _row(rep, "one/a.flac")["status"] == "clash"

    def test_moving_onto_a_file_that_moves_away_is_fine(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "one/a.flac")
        _song(lib, "A/Singles/T.flac")
        rep = _plan(lib, {"a.flac": {"artist": "A", "title": "T"}, "T.flac": {"artist": "Z", "title": "Q"}})
        assert _row(rep, "one/a.flac")["status"] == "move"
        assert _row(rep, "A/Singles/T.flac")["to"] == "Z/Singles/Q.flac"

    def test_too_long_for_windows(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "x/a.mp3")
        long = "w" * 99
        rep = _plan(lib, {"a.mp3": {"artist": long, "album": long, "title": long}})
        assert _row(rep, "x/a.mp3")["status"] == "too_long"

    def test_reads_nothing_and_changes_nothing(self, tmp_path):
        lib = tmp_path / "lib"
        p = _song(lib, "old/x.flac", b"audio")
        before = sorted(str(x) for x in lib.rglob("*"))
        _plan(lib, {"x.flac": {"artist": "A", "title": "X"}})
        assert sorted(str(x) for x in lib.rglob("*")) == before and p.read_bytes() == b"audio"


class TestOutput:
    def test_markdown_lists_what_would_change(self, tmp_path):
        lib = tmp_path / "lib"
        _song(lib, "old/x.flac")
        _song(lib, "old/y|z.flac")
        rep = _plan(lib, {"x.flac": {"artist": "A", "title": "X"}})
        md = rp.markdown(rep)
        assert "Nothing has moved" in md and "- Would move: 1" in md
        assert "| move | old/x.flac | A/Singles/X.flac |" in md
        assert "old/y\\|z.flac | (stays)" in md

    def test_main_writes_both_files(self, tmp_path, monkeypatch):
        lib = tmp_path / "lib"
        _song(lib, "old/x.flac")
        monkeypatch.setattr(rp.sonopaths, "LIB", lib)
        monkeypatch.setattr(rp, "OUT_JSON", tmp_path / "d" / "rename-preview.json")
        monkeypatch.setattr(rp, "OUT_MD", tmp_path / "d" / "rename-preview.md")
        monkeypatch.setattr(rp, "tags_of", _reader({"x.flac": {"artist": "A", "title": "X"}}))
        assert rp.main(["--template", "{artist}/{title}"]) == 0
        rep = json.loads((tmp_path / "d" / "rename-preview.json").read_text())
        assert rep["template"] == "{artist}/{title}" and rep["counts"]["move"] == 1
        assert (tmp_path / "d" / "rename-preview.md").exists()


class TestTagsOf:
    def _mutagen(self, monkeypatch, result):
        import sys
        import types
        calls = []

        def fake_file(path, easy=False):
            calls.append(easy)
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setitem(sys.modules, "mutagen", types.SimpleNamespace(File=fake_file))
        return calls

    def test_reads_easy_tags(self, monkeypatch):
        tags = {"artist": ["A"], "albumartist": ["AA"], "album": ["B"], "title": [" T "], "tracknumber": ["4/9"],
                "discnumber": ["2"], "date": ["2019-05-01"]}
        calls = self._mutagen(monkeypatch, type("F", (), {"tags": tags})())
        got = rp.tags_of("x.flac")
        assert calls == [True]
        assert got == {"artist": "A", "albumartist": "AA", "album": "B", "title": "T", "track": "4/9", "disc": "2",
                       "year": "2019"}

    @pytest.mark.parametrize("result", [None, ValueError("bad"), type("F", (), {"tags": None})()])
    def test_unreadable_or_untagged_is_empty(self, monkeypatch, result):
        self._mutagen(monkeypatch, result)
        assert rp.tags_of("x.flac") == dict.fromkeys(rp.FIELDS, "")


@pytest.mark.parametrize("value,expected", [("3", 3), ("03/12", 3), ("", 0), ("x", 0), (None, 0)])
def test_numbers(value, expected):
    assert rp._num(value) == expected

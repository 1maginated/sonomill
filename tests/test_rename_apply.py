r"""Rename with undo (roadmap 48g step 3, 18 Dec 2026): sonomill/ops/rename_apply.py.

Every test runs in a temp library with a temp pin file; nothing real is read or moved.
    python -m unittest tests.test_rename_apply -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sonomill.core import songkey  # noqa: E402
from sonomill.ops import rename_apply as RA  # noqa: E402
from sonomill.ops import rename_plan as RP  # noqa: E402


def row(src, dst, status="move", with_=()):
    return {"status": status, "from": src, "to": dst, "with": list(with_), "old_key": songkey.of(src, ""), "detail": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        base = Path(self.td.name)
        self.lib = base / "lib"
        self.dig = base / "digest"
        self.lib.mkdir()
        env = mock.patch.dict(os.environ, {"SONO_KEY_PINS": str(base / "pins.json")})
        env.start()
        self.addCleanup(env.stop)
        songkey.pins(force=True)
        self.addCleanup(self.td.cleanup)

    def put(self, rel, data=b"audio"):
        p = self.lib / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def files(self):
        return sorted(p.relative_to(self.lib).as_posix() for p in self.lib.rglob("*") if p.is_file())

    def run_apply(self, rows):
        return RA.apply(self.lib, {"template": RP.TEMPLATE, "rows": rows}, self.dig)

    def key(self, rel):
        return songkey.of(str(self.lib / rel), str(self.lib))


class PlaylistFiles(Base):
    def test_a_renamed_song_stays_in_playlist_files_and_undo_puts_the_old_line_back(self):
        self.put("old/a song.flac", b"A")
        lst = self.put("My list.m3u", b"#EXTM3U\r\nold/a song.flac\r\nold/other.flac\r\n")
        was = lst.read_bytes()
        self.run_apply([row("old/a song.flac", "Artist/Album/01 A.flac")])
        self.assertEqual(lst.read_bytes(), b"#EXTM3U\r\nArtist/Album/01 A.flac\r\nold/other.flac\r\n")
        RA.undo(self.lib, self.dig)
        self.assertEqual(lst.read_bytes(), was)


class Apply(Base):
    def test_moves_song_and_sidecar_keeps_key_and_prunes_empty_folders(self):
        self.put("old/a song.flac", b"A")
        self.put("old/a song.lrc", b"lyrics")
        before = self.key("old/a song.flac")
        res = self.run_apply([row("old/a song.flac", "Artist/Album/01 Title.flac", with_=["old/a song.lrc"])])
        self.assertEqual((res["moved"], res["skipped"]), (1, []))
        self.assertEqual(self.files(), ["Artist/Album/01 Title.flac", "Artist/Album/01 Title.lrc"])
        self.assertFalse((self.lib / "old").exists())
        self.assertEqual(self.key("Artist/Album/01 Title.flac"), before)
        rec = json.loads((self.dig / res["undo"]).read_text(encoding="utf-8"))
        self.assertEqual((rec["status"], rec["moved"], rec["moves"][0]["moved"]), ("done", 1, True))

    def test_only_move_rows_and_rechecks(self):
        self.put("a.flac")
        self.put("b.flac")
        self.put("taken/x.flac")
        res = self.run_apply([row("a.flac", "taken/x.flac"), row("gone.flac", "y/gone.flac"),
                              row("b.flac", "z/b.flac", status="clash")])
        self.assertEqual(res["moved"], 0)
        self.assertEqual(sorted(s["why"] for s in res["skipped"]),
                         ["a file is already at the new path", "no longer where the preview saw it"])
        self.assertEqual(self.files(), ["a.flac", "b.flac", "taken/x.flac"])
        self.assertEqual(res["undo"], "")

    def test_chain_swap_and_case_change(self):
        self.put("1.flac", b"one")
        self.put("2.flac", b"two")
        self.put("case.flac", b"case")
        res = self.run_apply([row("1.flac", "2.flac"), row("2.flac", "1.flac"), row("case.flac", "Case.flac")])
        self.assertEqual(res["moved"], 3)
        self.assertEqual((self.lib / "2.flac").read_bytes(), b"one")
        self.assertEqual((self.lib / "1.flac").read_bytes(), b"two")
        self.assertIn("Case.flac", os.listdir(self.lib))

    def test_two_songs_one_path_and_sonomill_folders_are_refused(self):
        self.put("a.flac")
        self.put("b.flac")
        res = self.run_apply([row("a.flac", "x/same.flac"), row("b.flac", "x/same.flac"),
                              row("a.flac", "../out.flac")])
        self.assertEqual(res["moved"], 1)
        self.assertEqual(len(res["skipped"]), 2)

    def test_failed_move_leaves_the_song_and_its_key(self):
        self.put("old/a.flac", b"A")
        before = self.key("old/a.flac")
        real = os.replace

        def flaky(s, d):
            if Path(d).as_posix().endswith("Artist/a.flac"):
                raise OSError(13, "Access is denied")
            return real(s, d)
        res = RA.apply(self.lib, {"rows": [row("old/a.flac", "Artist/a.flac")]}, self.dig, move=flaky)
        self.assertEqual(res["moved"], 0)
        self.assertIn("Access is denied", res["skipped"][0]["why"])
        self.assertEqual(self.files(), ["old/a.flac"])
        self.assertEqual(self.key("old/a.flac"), before)


class Undo(Base):
    def test_undo_puts_everything_back_once(self):
        self.put("old/a.flac", b"A")
        self.put("old/a.txt", b"t")
        self.put("b.mp3", b"B")
        keys = {r: self.key(r) for r in ("old/a.flac", "b.mp3")}
        self.run_apply([row("old/a.flac", "X/Y/01 A.flac", with_=["old/a.txt"]), row("b.mp3", "X/Y/02 B.mp3")])
        res = RA.undo(self.lib, self.dig)
        self.assertEqual(res["moved"], 2)
        self.assertEqual(self.files(), ["b.mp3", "old/a.flac", "old/a.txt"])
        self.assertEqual({r: self.key(r) for r in keys}, keys)
        self.assertEqual(json.loads(Path(self.dig / res["undo"]).read_text())["status"], "undone")
        self.assertEqual(songkey.pins(force=True), {})
        self.assertEqual(RA.undo(self.lib, self.dig)["moved"], 0)

    def test_undo_finishes_a_run_that_stopped_half_way(self):
        self.put("a.flac", b"A")
        self.put("b.flac", b"B")
        entries, _ = RA.check(self.lib, [row("a.flac", "n/a.flac"), row("b.flac", "n/b.flac")])
        RA._write(self.dig / "rename-undo-20261218-000000.json", {"at": 1, "status": "running", "moves": entries})
        songkey.pin({str(self.lib / e["from"]): str(self.lib / e["to"]) for e in entries}, str(self.lib))
        os.replace(self.lib / "a.flac", self.lib / entries[0]["tmp"][0])        # first pass done for a only
        res = RA.undo(self.lib, self.dig)
        self.assertEqual(res["moved"], 1)
        self.assertEqual(self.files(), ["a.flac", "b.flac"])
        self.assertEqual(songkey.pins(force=True), {})

    def test_nothing_to_undo(self):
        self.assertEqual(RA.undo(self.lib, self.dig), {"moved": 0, "skipped": [], "undo": ""})


class Main(Base):
    def test_refuses_while_the_switch_is_off(self):
        with mock.patch.object(RA.ownership, "write_others", return_value=False), \
                mock.patch.object(RA, "apply") as ap:
            self.assertEqual(RA.main(["--apply"]), 2)
        ap.assert_not_called()


class PlanTemplate(Base):
    def test_plan_uses_the_template_it_is_given(self):
        self.put("a.flac")
        tags = {"artist": "Ann", "albumartist": "", "album": "Hits", "title": "Song", "track": 3, "disc": 1, "year": "2020"}
        rep = RP.plan(self.lib, "{artist}/{title}", read=lambda p: tags)
        self.assertEqual(rep["rows"][0]["to"], "Ann/Song.flac")


if __name__ == "__main__":
    unittest.main()

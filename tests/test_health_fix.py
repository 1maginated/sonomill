r"""Library > Health step 3 (18 Dec 2026, roadmap 48f): keep one copy, move the others to the duplicates quarantine,
undo. Runs on a temp library; nothing outside it is touched.
    python -m unittest tests.test_health_fix -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import health_fix as HF  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_library_health_fix_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

AUDIO = b"\xff\xfb" + b"song-bytes" * 50


def copies(*paths):
    return {"kind": "copies", "id": "copies:abc", "keys": ["k%d" % i for i in range(len(paths))], "paths": list(paths),
            "detail": "", "fix": "copies", "fix_text": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.lib, self.music, self.dig = root / "music" / "library", root / "music", root / "nav" / "digest"
        self.lib.mkdir(parents=True)
        self.dig.mkdir(parents=True)

    def tearDown(self):
        self.td.cleanup()

    def put(self, rel, data=AUDIO):
        f = self.lib / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        return f

    def files(self):
        return sorted(p.relative_to(self.lib).as_posix() for p in self.lib.rglob("*") if p.is_file())

    def keep(self, item, keep, **kw):
        return HF.keep_one(item, keep, self.lib, self.music, self.dig, **kw)


class KeepOne(Base):
    def test_moves_the_other_copies_and_their_lyrics_out_of_the_library(self):
        self.put("Brought/A/song.mp3")
        self.put("Brought/B/song copy.mp3")
        self.put("Brought/B/song copy.lrc", b"[00:01]la")
        res = self.keep(copies("Brought/A/song.mp3", "Brought/B/song copy.mp3"), "Brought/A/song.mp3")
        self.assertEqual((res["ok"], res["moved"], res["skipped"]), (True, 1, []))
        self.assertEqual(self.files(), ["Brought/A/song.mp3"])
        q = self.music / HF.QUAR_NAME / res["run"]
        self.assertTrue((q / "Brought/B/song copy.mp3").is_file())
        self.assertTrue((q / "Brought/B/song copy.lrc").is_file())
        rec = json.loads((HF.runs_dir(self.dig) / (res["run"] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual((rec["status"], rec["kept"], len(rec["moves"])), ("done", "Brought/A/song.mp3", 2))
        self.assertIn("Undo", res["message"])

    def test_a_copy_whose_audio_changed_since_the_scan_stays(self):
        self.put("x/a.mp3")
        self.put("x/b.mp3", b"\xff\xfb" + b"other" * 80)
        res = self.keep(copies("x/a.mp3", "x/b.mp3"), "x/a.mp3")
        self.assertEqual((res["ok"], res["moved"], res["run"]), (False, 0, None))
        self.assertIn("no longer the same", res["skipped"][0]["why"])
        self.assertEqual(self.files(), ["x/a.mp3", "x/b.mp3"])
        self.assertFalse(HF.runs_dir(self.dig).exists())

    def test_sonomills_own_song_is_never_moved(self):
        self.put("_store/id-abc.mp3")
        self.put("Brought/abc.mp3")
        with self.assertRaises(ValueError) as e:
            self.keep(copies("Brought/abc.mp3", "_store/id-abc.mp3"), "Brought/abc.mp3")
        self.assertIn("Sonomill's own", str(e.exception))
        self.assertEqual(self.files(), ["Brought/abc.mp3", "_store/id-abc.mp3"])
        res = self.keep(copies("Brought/abc.mp3", "_store/id-abc.mp3"), "_store/id-abc.mp3")
        self.assertEqual(self.files(), ["_store/id-abc.mp3"])
        self.assertEqual(res["moved"], 1)

    def test_bad_requests_are_refused(self):
        self.put("x/a.mp3")
        for item, keep in ((copies("x/a.mp3", "x/b.mp3"), "x/c.mp3"),
                           (dict(copies("x/a.mp3"), kind="broken"), "x/a.mp3"),
                           (copies("x/gone.mp3", "x/a.mp3"), "x/gone.mp3"),
                           (copies("../outside.mp3", "x/a.mp3"), "../outside.mp3")):
            with self.assertRaises(ValueError):
                self.keep(item, keep)
        res = self.keep(copies("x/a.mp3", "../../etc/passwd"), "x/a.mp3")
        self.assertEqual((res["moved"], res["skipped"][0]["why"]), (0, "not in the library any more"))

    def test_a_failed_move_puts_the_song_back_whole(self):
        self.put("x/a.mp3")
        self.put("x/b.mp3")
        self.put("x/b.lrc", b"l")
        real = HF.durable.move_into_place

        def flaky(s, d):
            if Path(s).suffix == ".lrc" and HF.QUAR_NAME in Path(d).as_posix():
                raise OSError(13, "Access is denied")
            return real(s, d)
        res = self.keep(copies("x/a.mp3", "x/b.mp3"), "x/a.mp3", move=flaky)
        self.assertEqual(res["moved"], 0)
        self.assertIn("Access is denied", res["skipped"][0]["why"])
        self.assertEqual(self.files(), ["x/a.mp3", "x/b.lrc", "x/b.mp3"])


class Undo(Base):
    def test_undo_puts_the_copies_back_once(self):
        self.put("x/a.mp3")
        self.put("y/b.mp3")
        self.put("y/b.jpg", b"jpg")
        run = self.keep(copies("x/a.mp3", "y/b.mp3"), "x/a.mp3")["run"]
        self.assertEqual(HF.recent(self.dig)[0]["paths"], ["y/b.mp3"])
        res = HF.undo(run, self.lib, self.dig)
        self.assertEqual((res["ok"], res["moved"]), (True, 1))
        self.assertEqual(self.files(), ["x/a.mp3", "y/b.jpg", "y/b.mp3"])
        self.assertEqual(HF.recent(self.dig)[0]["status"], "undone")
        self.assertIn("already undone", HF.undo(run, self.lib, self.dig)["message"])

    def test_a_taken_place_is_left_alone_and_can_be_retried(self):
        self.put("x/a.mp3")
        self.put("y/b.mp3")
        run = self.keep(copies("x/a.mp3", "y/b.mp3"), "x/a.mp3")["run"]
        self.put("y/b.mp3", b"new file")
        res = HF.undo(run, self.lib, self.dig)
        self.assertEqual(res["moved"], 0)
        self.assertIn("another file is in its place", res["message"])
        self.assertEqual((self.lib / "y/b.mp3").read_bytes(), b"new file")
        os.remove(self.lib / "y/b.mp3")
        self.assertEqual(HF.undo(run, self.lib, self.dig)["moved"], 1)
        self.assertEqual((self.lib / "y/b.mp3").read_bytes(), AUDIO)

    def test_bad_run_names_are_refused(self):
        for bad in (None, "", "../x", "a/b", ".hidden", "nope"):
            with self.assertRaises(ValueError):
                HF.undo(bad, self.lib, self.dig)


class Ctx:
    def __init__(self):
        self.logs, self.asked = [], []

    def need_confirm(self, body, sentence):
        self.asked.append(sentence)
        if body.get("confirmed") is not True:
            raise _Ask(sentence)

    def log(self, m):
        self.logs.append(m)


class _Ask(Exception):
    pass


class PanelFix(Base):
    def setUp(self):
        super().setUp()
        self.patches = [mock.patch.object(P.c, "DIGEST", self.dig), mock.patch.object(P.c, "LIB", self.lib),
                        mock.patch.object(P.c, "MUSIC", self.music)]
        for p in self.patches:
            p.start()
        self.put("A/song.mp3")
        self.put("B/song.mp3")
        (self.dig / "library-health.json").write_text(json.dumps(
            {"at": 1, "files": 2, "items": [copies("A/song.mp3", "B/song.mp3")], "ignored_items": []}), encoding="utf-8")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        super().tearDown()

    def test_keep_asks_first_then_moves_and_drops_the_item(self):
        ctx = Ctx()
        with self.assertRaises(_Ask):
            P.act("keep", {"id": "copies:abc", "keep": "A/song.mp3"}, ctx)
        self.assertIn("Navidrome forgets", ctx.asked[0])
        self.assertEqual(self.files(), ["A/song.mp3", "B/song.mp3"])
        code, res = P.act("keep", {"id": "copies:abc", "keep": "A/song.mp3", "confirmed": True}, ctx)
        self.assertEqual((code, res["moved"]), (200, 1))
        self.assertEqual(self.files(), ["A/song.mp3"])
        data = P.get()["data"]
        self.assertEqual((data["total"], data["fixes"][0]["status"]), (0, "done"))
        run = data["fixes"][0]["run"]
        with self.assertRaises(_Ask):
            P.act("undo", {"run": run}, ctx)
        code, res = P.act("undo", {"run": run, "confirmed": True}, ctx)
        self.assertEqual((code, res["moved"]), (200, 1))
        self.assertEqual(self.files(), ["A/song.mp3", "B/song.mp3"])

    def test_refusals_come_before_the_question(self):
        ctx = Ctx()
        self.assertEqual(P.act("keep", {"id": "copies:abc", "keep": "C/none.mp3"}, ctx)[0], 400)
        self.assertEqual(P.act("keep", {"id": "copies:zzz", "keep": "A/song.mp3"}, ctx)[0], 404)
        self.assertEqual(P.act("keep", {"id": "broken:x", "keep": "A/song.mp3"}, ctx)[0], 400)
        self.assertEqual(P.act("undo", {"run": "nope"}, ctx)[0], 404)
        self.assertEqual(ctx.asked, [])

    def test_the_page_offers_keep_and_undo(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "libraryhealth.js").read_text(encoding="utf-8")
        for bit in ("data-keep", "data-undo", "confirmDialog", "'keep'", "'undo'"):
            self.assertIn(bit, js)


if __name__ == "__main__":
    unittest.main()

r"""Roadmap 48f step 3b part 2 (20 Dec 2026): Library > File check's "Download again" puts a broken YouTube song on the
nightly repair pass's list (sonomill/ops/redownload.py), after asking, and starts the pass for that song. Runs in a temp
folder; no download is made (the background start is replaced in the tests).
    python -m unittest tests.test_redownload -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.ops import library_health as LH  # noqa: E402
from sonomill.ops import redownload  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_library_health_redl_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

YT = "dQw4w9WgXcQ"


class _Ask(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs, self.asked = [], []

    def need_confirm(self, body, sentence):
        self.asked.append(sentence)
        if body.get("confirmed") is not True:
            raise _Ask(sentence)

    def log(self, m):
        self.logs.append(m)


def broken(key, path, fix="redownload"):
    return {"kind": "broken", "id": "broken:" + key, "keys": [key], "paths": [path], "detail": "silent", "fix": fix,
            "fix_text": ""}


class List(unittest.TestCase):
    def test_ask_adds_a_fresh_entry_marked_asked(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(redownload.ask(YT, d, clock=lambda: 1000))
            e = json.loads(redownload.path(d).read_text(encoding="utf-8"))[YT]
            self.assertEqual((e["status"], e["tries"], e["last"], e["asked"], e["reason"]), ("pending", 0, 0, 1000, "unreadable"))
            self.assertFalse(redownload.ask(YT, d, clock=lambda: 1001))       # already waiting
            self.assertEqual(redownload.waiting(d, clock=lambda: 1002)[YT]["status"], "waiting")

    def test_a_song_the_pass_gave_up_on_starts_over(self):
        with tempfile.TemporaryDirectory() as d:
            other = "abcdefghijk"
            redownload.path(d).write_text(json.dumps({YT: {"reason": "silent", "at": 5, "tries": 3, "last": 900,
                                                           "status": "gave_up", "note": "video unavailable"},
                                                      other: {"reason": "silent", "tries": 0, "status": "pending"}}))
            self.assertTrue(redownload.ask(YT, d, clock=lambda: 1000))
            bad = json.loads(redownload.path(d).read_text(encoding="utf-8"))
            self.assertEqual((bad[YT]["status"], bad[YT]["tries"], bad[YT]["reason"], bad[YT]["at"]), ("pending", 0, "silent", 5))
            self.assertEqual(bad[other], {"reason": "silent", "tries": 0, "status": "pending"})    # left alone
            self.assertNotIn(other, redownload.waiting(d, clock=lambda: 1000))                  # nobody asked

    def test_states(self):
        with tempfile.TemporaryDirectory() as d:
            redownload.ask(YT, d, clock=lambda: 1000)
            bad = json.loads(redownload.path(d).read_text(encoding="utf-8"))
            bad[YT].update(tries=1, last=1100)
            redownload.path(d).write_text(json.dumps(bad))
            self.assertEqual(redownload.waiting(d, clock=lambda: 1200)[YT]["status"], "trying")
            bad[YT].update(status="gave_up", note="video unavailable on YouTube")
            redownload.path(d).write_text(json.dumps(bad))
            self.assertEqual(redownload.waiting(d, clock=lambda: 1200)[YT]["status"], "gave_up")
            redownload.path(d).write_text(json.dumps({}))          # the pass swapped a good copy in
            self.assertEqual(redownload.waiting(d, clock=lambda: 1200)[YT]["status"], "done")
            self.assertEqual(redownload.waiting(d, clock=lambda: 1000 + 15 * 86400), {})   # forgotten after 14 days

    def test_only_youtube_songs(self):
        with tempfile.TemporaryDirectory() as d:
            for key in ("sc-artist-song", "f-0123456789abcdef", "", "../../x"):
                with self.assertRaises(ValueError):
                    redownload.ask(key, d)
            self.assertFalse(redownload.path(d).exists())
        self.assertTrue(redownload.can_fetch("FULL PLAYLIST V2/%s.mp3" % YT))
        self.assertFalse(redownload.can_fetch("x/%s.flac" % YT))
        self.assertFalse(redownload.can_fetch("x/sc-artist-song.mp3"))
        self.assertEqual(LH._broken_fix(YT, "a/%s.mp3" % YT), "redownload")
        self.assertEqual(LH._broken_fix("sc-artist-song", "a/sc-artist-song.mp3"), "replace")
        self.assertEqual(LH._broken_fix("bc-x", "a/bc-x.mp3"), "replace")

    def test_a_broken_list_file_reads_as_empty(self):
        with tempfile.TemporaryDirectory() as d:
            redownload.path(d).write_text("{nope", encoding="utf-8")
            self.assertEqual(redownload.waiting(d), {})
            self.assertTrue(redownload.ask(YT, d))

    def test_the_repair_pass_takes_asked_songs_first(self):
        src = (ROOT / "sonomill" / "audio" / "repair_bad_audio.py").read_text(encoding="utf-8")
        self.assertIn('due.sort(key=lambda sid: 0 if bad[sid].get("asked") else 1)', src)


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.started = []
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.c, "NAV", self.dir),
                  mock.patch.object(P, "_start_fetch", lambda key, ctx: self.started.append(key) or True)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.td.cleanup)
        (self.dir / "library-health.json").write_text(json.dumps(
            {"at": 1, "files": 3, "items": [broken(YT, "FULL PLAYLIST V2/%s.mp3" % YT),
                                            broken("sc-a-b", "FULL PLAYLIST V2/sc-a-b.mp3", "replace"),
                                            broken("f-1", "Other Band/01 Song.flac", "replace")],
             "ignored_items": []}), encoding="utf-8")

    def test_asks_first_then_queues_and_starts(self):
        ctx = Ctx()
        with self.assertRaises(_Ask):
            P.act("redownload", {"id": "broken:" + YT}, ctx)
        self.assertIn("only once the new copy plays", ctx.asked[0])
        self.assertFalse(redownload.path(self.dir).exists())
        self.assertEqual(self.started, [])
        code, r = P.act("redownload", {"id": "broken:" + YT, "confirmed": True}, ctx)
        self.assertEqual((code, r["changed"], r["started"]), (200, True, True))
        self.assertEqual(self.started, [YT])
        self.assertEqual(P.get()["data"]["redownload"][YT]["status"], "waiting")

    def test_other_broken_files_need_a_good_copy_by_hand(self):
        ctx = Ctx()
        for key in ("sc-a-b", "f-1"):
            code, r = P.act("redownload", {"id": "broken:" + key, "confirmed": True}, ctx)
            self.assertEqual(code, 400)
            self.assertIn("Replace this file", r["error"])
        self.assertEqual(ctx.asked, [])
        self.assertFalse(redownload.path(self.dir).exists())

    def test_bad_ids(self):
        ctx = Ctx()
        self.assertEqual(P.act("redownload", {"id": "no_genre:" + YT}, ctx)[0], 400)
        self.assertEqual(P.act("redownload", {"id": "broken:gone"}, ctx)[0], 404)
        self.assertEqual(P.act("redownload", {}, ctx)[0], 400)

    def test_page_has_the_button_and_titles(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "libraryhealth.js").read_text(encoding="utf-8")
        self.assertIn("data-redl", js)
        self.assertIn("'redownload'", js)
        self.assertIn("redownload: ['Download a fresh copy?'", js)
        self.assertIn("genre: ['Try the genre again?'", js)


if __name__ == "__main__":
    unittest.main()

r"""Roadmap 48f step 3b (19 Dec 2026): Library > File check's "Try the genre again" puts a "No genre" song back on the
nightly genre pass (sonomill/tags/genre_redo.py), after asking. Runs in a temp folder.
    python -m unittest tests.test_genre_redo -v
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

from sonomill.tags import genre_redo, ownership  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_library_health_genre_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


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


def item(key, path):
    return {"kind": "no_genre", "id": "no_genre:" + key, "keys": [key], "paths": [path], "detail": "", "fix": "", "fix_text": ""}


class List(unittest.TestCase):
    def test_ask_ids_done(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(genre_redo.ids(d), [])
            self.assertEqual(genre_redo.ask(["a", "b", "a"], d), 2)
            self.assertEqual(genre_redo.ask(["b"], d), 0)
            self.assertEqual(genre_redo.ids(d), ["a", "b"])
            self.assertEqual(genre_redo.done(["a", "z"], d), 1)
            self.assertEqual(genre_redo.ids(d), ["b"])

    def test_a_broken_file_reads_as_empty(self):
        with tempfile.TemporaryDirectory() as d:
            genre_redo.path(d).write_text("{nope", encoding="utf-8")
            self.assertEqual(genre_redo.ids(d), [])
            genre_redo.path(d).write_text(json.dumps({"ids": ["ok", 3, ""]}), encoding="utf-8")
            self.assertEqual(genre_redo.ids(d), ["ok"])

    def test_the_genre_pass_reads_and_clears_the_list(self):
        src = (ROOT / "sonomill" / "tags" / "genre_tagger.py").read_text(encoding="utf-8")
        self.assertIn("asked = set(genre_redo.ids(STATE))", src)
        self.assertIn("if vid in asked and vid in results and not args.force:", src)
        self.assertIn("genre_redo.done(tried, STATE)", src)


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.others = False
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.c, "NAV", self.dir),
                  mock.patch.object(ownership, "write_others", lambda: self.others)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.td.cleanup)
        own = ownership.folders()
        self.mine = "%s/abc.mp3" % (sorted(own)[0] if own else "FULL PLAYLIST V2")
        (self.dir / "library-health.json").write_text(json.dumps(
            {"at": 1, "files": 2, "items": [item("abc", self.mine), item("f-1", "Other Band/01 Song.flac")],
             "ignored_items": []}), encoding="utf-8")

    def test_asks_first_then_waits_for_tonight(self):
        ctx = Ctx()
        with self.assertRaises(_Ask):
            P.act("genre", {"id": "no_genre:abc"}, ctx)
        self.assertIn("tonight's genre pass", ctx.asked[0])
        self.assertEqual(genre_redo.ids(self.dir), [])
        code, r = P.act("genre", {"id": "no_genre:abc", "confirmed": True}, ctx)
        self.assertEqual((code, r["changed"]), (200, True))
        self.assertEqual(P.get()["data"]["genre_waiting"], ["abc"])
        code, r = P.act("genre", {"id": "no_genre:abc", "confirmed": True}, ctx)
        self.assertEqual((code, r["changed"]), (200, False))

    def test_songs_sonomill_didnt_add_need_the_48c_switch(self):
        ctx = Ctx()
        code, r = P.act("genre", {"id": "no_genre:f-1"}, ctx)
        self.assertEqual(code, 400)
        self.assertIn("Write tags into songs Sonomill didn't add", r["error"])
        self.assertEqual(ctx.asked, [])
        self.others = True
        code, r = P.act("genre", {"id": "no_genre:f-1", "confirmed": True}, ctx)
        self.assertEqual(code, 200)

    def test_bad_ids(self):
        ctx = Ctx()
        self.assertEqual(P.act("genre", {"id": "broken:abc"}, ctx)[0], 400)
        self.assertEqual(P.act("genre", {"id": "no_genre:gone"}, ctx)[0], 404)

    def test_page_has_the_button(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "libraryhealth.js").read_text(encoding="utf-8")
        self.assertIn("data-genre", js)
        self.assertIn("'genre'", js)


if __name__ == "__main__":
    unittest.main()

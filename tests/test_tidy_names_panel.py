r"""Library > Tidy names (18 Dec 2026, roadmap 48g step 3): the dashboard panel over the rename preview and undo files.
Runs in a temp folder; the background jobs are stand-ins, so nothing is scanned or moved.
    python -m unittest tests.test_tidy_names_panel -v
"""
import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_spec = importlib.util.spec_from_file_location("panel_tidy_names_test", ROOT / "dashboard" / "panels" / "tidy_names.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class _Confirm(Exception):
    pass


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, m):
        self.logs.append(m)


class FakeProc:
    def __init__(self, *a, **k):
        self.args, self.done = a[0], False

    def poll(self):
        return 0 if self.done else None


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.subprocess, "Popen", FakeProc),
                  mock.patch.object(P, "switch_on", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        P._job.update(p=None, what="", t=0.0)
        self.addCleanup(P._job.update, p=None, what="", t=0.0)
        self.addCleanup(self.td.cleanup)

    def preview(self, moves=2, age=0):
        rows = [{"status": "move", "from": "a%d.flac" % i, "to": "A/B/%d.flac" % i, "detail": ""} for i in range(moves)]
        rows.append({"status": "same", "from": "x.flac", "to": "x.flac", "detail": ""})
        (self.dir / "rename-preview.json").write_text(json.dumps({
            "at": int(time.time() - age), "template": P.TEMPLATE, "files": moves + 1,
            "counts": {"move": moves, "same": 1, "no_tags": 0, "clash": 0, "too_long": 0}, "rows": rows}), encoding="utf-8")

    def finish(self):
        P._job["p"].done = True

    def test_get_without_and_with_a_preview(self):
        self.assertIsNone(P.get()["data"]["preview"])
        self.preview()
        d = P.get()
        self.assertEqual(d["summary"], "2 songs would move")
        self.assertEqual([r["from"] for r in d["data"]["preview"]["rows"]], ["a0.flac", "a1.flac"])

    def test_preview_checks_the_layout_and_never_asks(self):
        for bad in ("{artist}/{album}", "{title}/../x", "C:{title}", "{nope} {title}", "{title" , "x" * 300 + "{title}"):
            self.assertEqual(P.act("preview", {"template": bad}, Ctx())[0], 400, bad)
        code, res = P.act("preview", {"template": "{artist}/{title}"}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(P._job["p"].args[-3:], ["sonomill.ops.rename_plan", "--template", "{artist}/{title}"])
        self.assertEqual(P.act("preview", {}, Ctx())[0], 409)

    def test_rename_asks_first_and_names_the_count(self):
        self.preview(moves=3)
        with self.assertRaises(_Confirm) as e:
            P.act("rename", {}, Ctx())
        self.assertIn("Rename 3 songs", str(e.exception))
        self.assertIsNone(P._job["p"])
        code, _ = P.act("rename", {"confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(P._job["p"].args[-2:], ["sonomill.ops.rename_apply", "--apply"])

    def test_rename_refuses_without_the_switch_a_preview_or_a_fresh_one(self):
        self.assertEqual(P.act("rename", {"confirmed": True}, Ctx())[0], 400)
        self.preview(age=2 * 86400)
        self.assertIn("more than a day old", P.act("rename", {"confirmed": True}, Ctx())[1]["error"])
        self.preview()
        with mock.patch.object(P, "switch_on", return_value=False):
            self.assertIn("Write tags into songs Sonomill didn't add", P.act("rename", {"confirmed": True}, Ctx())[1]["error"])
        self.assertIsNone(P._job["p"])

    def test_undo_needs_a_rename_and_asks_first(self):
        self.assertEqual(P.act("undo", {"confirmed": True}, Ctx())[0], 400)
        (self.dir / "rename-undo-20261218-010000.json").write_text(json.dumps({"at": 1, "status": "done", "moved": 4}))
        self.assertEqual(P.get()["data"]["last"]["moved"], 4)
        with self.assertRaises(_Confirm) as e:
            P.act("undo", {}, Ctx())
        self.assertIn("(4 songs)", str(e.exception))
        self.assertEqual(P.act("undo", {"confirmed": True}, Ctx())[0], 200)
        self.assertEqual(P._job["p"].args[-2:], ["sonomill.ops.rename_apply", "--undo"])
        self.finish()
        (self.dir / "rename-undo-20261218-010000.json").write_text(json.dumps({"at": 1, "status": "undone", "moved": 4}))
        self.assertEqual(P.act("undo", {"confirmed": True}, Ctx())[0], 400)

    def test_page_and_icon_exist(self):
        pages = (ROOT / "dashboard" / "static" / "app" / "js" / "pages.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'names', title: 'Tidy names'", pages)
        icons = (ROOT / "dashboard" / "static" / "app" / "icons.svg").read_text(encoding="utf-8")
        self.assertIn('id="%s"' % P.ICON, icons)


if __name__ == "__main__":
    unittest.main()

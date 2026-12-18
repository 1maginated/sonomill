r"""Library > Health (18 Dec 2026, roadmap 48f step 2): the dashboard panel over digest\library-health.json.
Runs in a temp folder; Scan now is checked with a stand-in for the background process, so no scan really runs.
    python -m unittest tests.test_library_health_panel -v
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

_spec = importlib.util.spec_from_file_location("panel_library_health_test", ROOT / "dashboard" / "panels" / "library_health.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):          # nothing here should ever ask
        raise AssertionError("asked to confirm: " + sentence)

    def log(self, m):
        self.logs.append(m)


class FakeProc:
    def __init__(self, *a, **k):
        self.args, self.kwargs, self.done = a, k, False

    def poll(self):
        return 0 if self.done else None


def item(kind, key, path):
    return {"kind": kind, "id": "%s:%s" % (kind, key), "keys": [key], "paths": [path], "detail": "", "fix": "", "fix_text": ""}


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.patch = mock.patch.object(P.c, "DIGEST", self.dir)
        self.patch.start()
        P._job.update(p=None, t=0.0)

    def tearDown(self):
        self.patch.stop()
        P._job.update(p=None, t=0.0)
        self.td.cleanup()

    def report(self, items, ignored_items=()):
        (self.dir / "library-health.json").write_text(json.dumps(
            {"at": 1766030000, "files": 10, "items": list(items), "ignored_items": list(ignored_items)}), encoding="utf-8")

    def test_no_scan_yet(self):
        res = P.get()
        self.assertFalse(res["data"]["scanned"])
        self.assertEqual(res["summary"], "No scan yet")

    def test_counts_and_lists_follow_the_report(self):
        self.report([item("broken", "b1", "x/b.mp3"), item("no_genre", "g1", "x/g.mp3"), item("no_genre", "g2", "x/a.mp3")])
        d = P.get()
        self.assertEqual(d["status"], "warn")
        data = d["data"]
        self.assertEqual((data["total"], data["counts"]["broken"], data["counts"]["no_genre"]), (3, 1, 2))
        self.assertEqual([it["id"] for it in data["items"]], ["broken:b1", "no_genre:g2", "no_genre:g1"])

    def test_ignore_and_show_again_apply_before_the_next_scan(self):
        self.report([item("no_cover", "c1", "x/c.mp3")])
        ctx = Ctx()
        code, res = P.act("ignore", {"id": "no_cover:c1"}, ctx)
        self.assertEqual((code, res["changed"]), (200, True))
        data = P.get()["data"]
        self.assertEqual((data["total"], data["ignored"], data["ignored_items"][0]["id"]), (0, 1, "no_cover:c1"))
        self.assertEqual(json.loads((self.dir / "library-health-ignore.json").read_text())["ids"], ["no_cover:c1"])
        self.assertEqual(P.act("ignore", {"id": "no_cover:c1"}, ctx)[1]["changed"], False)
        # the scan already left it apart: Show again brings it back from ignored_items
        self.report([], [item("no_cover", "c1", "x/c.mp3")])
        self.assertEqual(P.act("unignore", {"id": "no_cover:c1"}, ctx)[0], 200)
        data = P.get()["data"]
        self.assertEqual((data["total"], data["ignored"]), (1, 0))
        self.assertEqual(len(ctx.logs), 2)

    def test_bad_ids_are_refused(self):
        for bad in (None, "", 5, "rm:-rf", "x" * 3000):
            self.assertEqual(P.act("ignore", {"id": bad}, Ctx())[0], 400)
        self.assertFalse((self.dir / "library-health-ignore.json").exists())
        self.assertEqual(P.act("nope", {}, Ctx())[0], 404)

    def test_scan_runs_once_in_the_background(self):
        with mock.patch.object(P.subprocess, "Popen", FakeProc):
            code, res = P.act("scan", {}, Ctx())
            self.assertEqual((code, res["running"]), (200, True))
            self.assertIn("sonomill.ops.library_health", P._job["p"].args[0])
            self.assertEqual(P.act("scan", {}, Ctx())[0], 409)
            self.assertTrue(P.get()["data"]["running"])
            P._job["p"].done = True
            self.assertFalse(P.get()["data"]["running"])
            self.assertEqual(P.act("scan", {}, Ctx())[0], 200)
        self.assertIn("scan started", (self.dir / "library-health.log").read_text(encoding="utf-8"))

    def test_page_and_icon_exist(self):
        pages = (ROOT / "dashboard" / "static" / "app" / "js" / "pages.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'health', title: 'Health' }", pages)
        icons = (ROOT / "dashboard" / "static" / "app" / "icons.svg").read_text(encoding="utf-8")
        self.assertIn('id="%s"' % P.ICON, icons)


if __name__ == "__main__":
    unittest.main()

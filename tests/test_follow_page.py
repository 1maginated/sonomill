r"""Library > Following (19 Dec 2026, roadmap 53 step 2): follow artists from the dashboard, the new-release list with
Clear, and the nightly check. Runs in a temp folder; MusicBrainz and the background check are stand-ins.
    python -m unittest tests.test_follow_page -v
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

from sonomill.ops import follow  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_follow_artists_test", ROOT / "dashboard" / "panels" / "follow_artists.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

A1 = "11111111-1111-1111-1111-111111111111"
R1 = "aaaaaaaa-1111-1111-1111-111111111111"
R2 = "bbbbbbbb-2222-2222-2222-222222222222"
T0 = 1797552000          # 2026-12-18 00:00 UTC


class Ctx:
    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        raise AssertionError("nothing on this page asks first")

    def log(self, m):
        self.logs.append(m)


class FakeProc:
    def __init__(self, *a, **k):
        self.args, self.kw, self.done = a[0], k, False

    def poll(self):
        return 0 if self.done else None


def report(digest, *items, at=T0):
    (digest / "new-releases.json").write_text(json.dumps({"at": at, "checked": 1, "failed": [], "items": list(items)}),
                                              encoding="utf-8")


def item(rg, title, date="2026-12-18", upcoming=False):
    return {"rg": rg, "artist": "Nova", "artist_id": A1, "title": title, "type": "Album", "date": date, "found": date,
            "have": False, "upcoming": upcoming}


class Clear(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.d = Path(self.td.name)

    def test_clear_one_and_all(self):
        report(self.d, item(R1, "One"), item(R2, "Two"))
        self.assertEqual(follow.clear([R1], self.d), 1)
        self.assertEqual([i["rg"] for i in follow.load_report(self.d)["items"]], [R2])
        self.assertEqual(follow.clear([R1], self.d), 0)
        self.assertEqual(follow.clear(None, self.d), 1)
        self.assertEqual(follow.load_report(self.d)["items"], [])
        self.assertEqual(follow.clear(None, self.d), 0)

    def test_nightly_check_with_no_one_followed_scans_nothing(self):
        with mock.patch.object(follow, "_albums_on_disk", side_effect=AssertionError("library scanned")):
            rep = follow.check(digest=self.d, lib=self.d, mb=lambda *a, **k: self.fail("MusicBrainz asked"))
        self.assertEqual(rep["checked"], 0)
        self.assertFalse((self.d / "new-releases.json").exists())


class Panel(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(P.subprocess, "Popen", FakeProc)):
            p.start()
            self.addCleanup(p.stop)
        P._job.update(p=None, t=0.0)
        self.addCleanup(P._job.update, p=None, t=0.0)
        self.addCleanup(self.td.cleanup)
        self.ctx = Ctx()

    def follow_one(self):
        code, r = P.act("follow", {"id": A1, "name": "Nova"}, self.ctx)
        self.assertEqual(code, 200, r)
        return r

    def test_get_before_and_after_following(self):
        g = P.get()
        self.assertEqual(g["summary"], "Not following anyone yet")
        self.follow_one()
        report(self.dir, item(R1, "One"), item(R2, "Soon", date="2027-02-01", upcoming=True))
        g = P.get()
        self.assertEqual(g["summary"], "1 new release from 1 followed artist")
        self.assertEqual([a["name"] for a in g["data"]["artists"]], ["Nova"])
        self.assertEqual(len(g["data"]["items"]), 2)

    def test_find_lists_namesakes(self):
        hits = [{"id": A1, "name": "Nova", "score": 100, "about": "Person, GB"}]
        with mock.patch.object(follow, "find", return_value=hits) as f:
            code, r = P.act("find", {"name": "Nova"}, self.ctx)
        self.assertEqual((code, r["artists"]), (200, hits))
        f.assert_called_once_with("Nova")
        self.assertEqual(P.act("find", {"name": " "}, self.ctx)[0], 400)
        with mock.patch.object(follow, "find", side_effect=follow.NoAnswer(follow.BUSY)):
            code, r = P.act("find", {"name": "Kendrick Lamar"}, self.ctx)
        self.assertEqual((code, r["error"]), (503, follow.BUSY))
        with mock.patch.object(follow, "find", side_effect=OSError("down")):
            code, r = P.act("find", {"name": "Nova"}, self.ctx)
        self.assertEqual(code, 502)
        self.assertIn("MusicBrainz", r["error"])

    def test_follow_unfollow(self):
        self.assertEqual(P.act("follow", {"id": "not-an-id", "name": "x"}, self.ctx)[0], 400)
        r = self.follow_one()
        self.assertIn("Following Nova", r["message"])
        self.assertEqual([a["id"] for a in follow.load(self.dir)["artists"]], [A1])
        self.assertEqual(P.act("unfollow", {"id": A1}, self.ctx)[0], 200)
        self.assertEqual(follow.load(self.dir)["artists"], [])
        self.assertEqual(P.act("unfollow", {"id": A1}, self.ctx)[0], 404)

    def test_check_runs_in_the_background_once(self):
        self.assertEqual(P.act("check", {}, self.ctx)[0], 400)          # no one followed yet
        self.follow_one()
        code, r = P.act("check", {}, self.ctx)
        self.assertEqual(code, 200)
        self.assertEqual(P._job["p"].args[1:], ["-m", "sonomill.ops.follow", "check"])
        self.assertEqual(P.act("check", {}, self.ctx)[0], 409)
        self.assertTrue(P.get()["data"]["running"])

    def test_clear(self):
        report(self.dir, item(R1, "One"), item(R2, "Two"))
        self.assertEqual(P.act("clear", {"rg": "x"}, self.ctx)[0], 400)
        self.assertEqual(P.act("clear", {"rg": R1}, self.ctx)[1]["message"], "Cleared.")
        self.assertEqual(P.act("clear_all", {}, self.ctx)[1]["message"], "Cleared 1 release.")
        self.assertEqual(P.act("nope", {}, self.ctx)[0], 404)


class Lidarr(unittest.TestCase):
    """Roadmap 54 step 2 (19 Dec 2026): Get albums with Lidarr on the Following page, with Lidarr faked."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.addCleanup(self.td.cleanup)
        from sonomill.ops import lidarr as L
        self.L = L
        self.on, self.keys, self.sent = False, ("http://lidarr:8686", "k"), []
        test = self

        class FakeClient:
            def __init__(self, *a, **k):
                pass

            def request_album(self, rg):
                test.sent.append(rg)
                return "Lidarr is getting One by Nova."

            def album_state(self, rg):
                return "downloading"
        for p in (mock.patch.object(P.c, "DIGEST", self.dir), mock.patch.object(L, "settings", lambda: self.keys),
                  mock.patch.object(L, "switch_on", lambda keys=None: self.on and L.configured(keys)),
                  mock.patch.object(L, "set_switch", lambda on: setattr(self, "on", bool(on)) or True),
                  mock.patch.object(L, "Lidarr", FakeClient)):
            p.start()
            self.addCleanup(p.stop)
        P._states.clear()
        self.addCleanup(P._states.clear)
        self.ctx = Ctx()
        report(self.dir, item(R1, "One"), item(R2, "Two"))

    def test_switch_only_once_set_up(self):
        self.assertEqual(P.get()["data"]["lidarr"], {"configured": True, "on": False, "states": {}})
        self.assertEqual(P.act("lidarr_switch", {"value": "maybe"}, self.ctx)[0], 400)
        code, r = P.act("lidarr_switch", {"value": "on"}, self.ctx)
        self.assertEqual(code, 200, r)
        self.assertTrue(P.get()["data"]["lidarr"]["on"])
        self.keys = ("", "")
        self.assertEqual(P.act("lidarr_switch", {"value": "on"}, self.ctx)[0], 400)
        self.assertFalse(P.get()["data"]["lidarr"]["configured"])

    def test_get_with_lidarr_needs_the_switch_and_a_listed_release(self):
        self.assertEqual(P.act("lidarr_get", {"rg": R1}, self.ctx)[0], 400)      # switch off
        self.on = True
        self.assertEqual(P.act("lidarr_get", {"rg": "x"}, self.ctx)[0], 400)
        self.assertEqual(P.act("lidarr_get", {"rg": "cccccccc-1111-1111-1111-111111111111"}, self.ctx)[0], 404)
        code, r = P.act("lidarr_get", {"rg": R1}, self.ctx)
        self.assertEqual((code, r["message"]), (200, "Lidarr is getting One by Nova."))
        self.assertEqual(self.sent, [R1])
        items = {i["rg"]: i for i in follow.load_report(self.dir)["items"]}
        self.assertEqual(items[R1]["lidarr"]["msg"], "Lidarr is getting One by Nova.")
        self.assertNotIn("lidarr", items[R2])
        self.assertEqual(P.get()["data"]["lidarr"]["states"], {R1: "downloading"})   # only sent albums are asked about

    def test_mark_survives_a_later_check(self):
        self.on = True
        P.act("lidarr_get", {"rg": R1}, self.ctx)
        follow.add(name="Nova", mbid=A1, since="2026-12-01", digest=self.dir)
        follow.check(digest=self.dir, lib=self.dir, mb=lambda path, params, max_age=None: {"release-groups": []},
                     clock=lambda: T0)
        items = {i["rg"]: i for i in follow.load_report(self.dir)["items"]}
        self.assertIn("lidarr", items[R1])

    def test_page_has_the_switch_and_button(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "following.js").read_text(encoding="utf-8")
        self.assertIn("data-lidarr-switch", js)
        self.assertIn("'lidarr_get'", js)


class Wiring(unittest.TestCase):
    def test_page_and_tab(self):
        self.assertEqual((P.PAGE, P.TAB), ("library", "follow"))
        pages = (ROOT / "dashboard/static/app/js/pages.js").read_text(encoding="utf-8")
        self.assertIn("{ id: 'follow', title: 'Following' }", pages)
        lib = (ROOT / "dashboard/static/app/js/pages/library.js").read_text(encoding="utf-8")
        self.assertIn("ctx.tab === 'follow'", lib)
        self.assertIn("import('./following.js')", lib)
        icons = (ROOT / "dashboard/static/app/icons.svg").read_text(encoding="utf-8")
        self.assertIn('id="%s"' % P.ICON, icons)

    def test_nightly_step(self):
        rows = json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))
        job = next(j for j in rows["jobs"] if j["name"] == "nightly-digest")
        step = next(s for s in job["steps"] if s["name"] == "follow")
        self.assertEqual((step["run"], step["args"], step.get("soft")), ("sonomill.ops.follow", ["check"], True))
        from sonomill.ops import scheduler
        self.assertTrue(scheduler.installed(step))
        self.assertEqual(scheduler.command(step)[1:], ["-m", "sonomill.ops.follow", "check"])
        self.assertIsNone(scheduler._moved("../evil.py"))
        self.assertIsNone(scheduler._moved("sonomill.ops.follow; rm"))
        ps = (ROOT / "run-digest.ps1").read_text(encoding="utf-8")
        self.assertIn("Push-Location $Nav; try { $null = Invoke-Extra 'follow' '-m' 180 'sonomill.ops.follow check' }", ps)


if __name__ == "__main__":
    unittest.main()

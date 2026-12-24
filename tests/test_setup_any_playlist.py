r"""21 Dec 2026 (onboarding testing, A, B, 12, 13): Get started's playlist step.

A: the playlist is added right on Get started, and a screen opened from the guide shows "Back to Get started".
B: any of the owner's playlists completes the step ("a playlist is a playlist", the owner). The owner's first playlist goes
   into the slot library-sync reads, whichever button added it, and the owner's other playlists download with multi-user off.
12: "Start it now" shows only once there is a playlist. 13: no "Replace the link?" when there is nothing to replace.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sonomill.settings import admin_setup  # noqa: E402
from panels import listeners as L  # noqa: E402
from _fixtures import load_script  # noqa: E402

YT = "https://www.youtube.com/playlist?list=PLabcdefghijklmnop"
YT2 = "https://www.youtube.com/playlist?list=PLzyxwvutsrqponmlk"


class AnyPlaylistCounts(unittest.TestCase):
    def users(self, links):
        return types.SimpleNamespace(OWNER_UID="u1", secret=lambda uid, name: {"sources": links}.get(name),
                                     owner=lambda: {"sources": [{"id": "main", "role": "main"}, {"id": "gym", "role": "gym"},
                                                                {"id": "p2", "role": "extra"}]})

    def test_any_linked_playlist_is_enough(self):
        self.assertFalse(admin_setup._any_playlist(self.users({})))
        self.assertTrue(admin_setup._any_playlist(self.users({"p2": YT})))
        self.assertTrue(admin_setup._any_playlist(self.users({"main": YT})))
        self.assertFalse(admin_setup._any_playlist(self.users({"old": YT})))   # a link for a playlist that was removed

    def test_step_done_and_sync_wording(self):
        f = {"playlist_link": True}
        self.assertEqual(admin_setup._check("playlist", f, {})[0], "done")
        self.assertEqual(admin_setup._check("sync", {"playlist_link": False}, {})[1], "Add your playlist first.")


class Ctx:
    is_local, proxied = True, False

    def __init__(self):
        self.asked = []

    def need_confirm(self, body, sentence):
        self.asked.append(sentence)
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        pass


class OwnerFirstPlaylist(unittest.TestCase):
    def setUp(self):
        self.cfg = {"users": [{"uid": "u1", "sources": [{"id": "main", "role": "main"}, {"id": "gym", "role": "gym"}]}]}
        self.sec = {}
        adm = mock.Mock()
        adm._load.side_effect = lambda path: json.loads(json.dumps(self.sec))
        adm._save.side_effect = lambda path, data, *a: self.sec.update(json.loads(json.dumps(data)))
        for p in (mock.patch.object(L, "_raw", lambda: self.cfg), mock.patch.object(L, "_adm", lambda: adm),
                  mock.patch.object(L, "_save_cfg", lambda cfg, what: None)):
            p.start()
            self.addCleanup(p.stop)

    def add(self, link, name="", ctx=None):
        return L._act("add_source", {"uid": "u1", "youtube": link, "name": name, "confirmed": True}, ctx or Ctx())

    def test_first_add_fills_the_synced_slot_then_extras(self):
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "builtin"):
            ctx = Ctx()
            code, d = self.add(YT, "Road trip", ctx)
            self.assertEqual(code, 200, d)
            self.assertEqual(self.sec["u1"]["sources"], {"main": YT})
            main = self.cfg["users"][0]["sources"][0]
            self.assertEqual(main["name"], "Road trip")
            self.assertNotIn("main", ctx.asked[0].lower().replace(L.U.sonopaths.MAIN_NAME.lower(), ""))
            self.assertEqual(self.add(YT2, "Second")[0], 200)
            self.assertEqual(sorted(self.sec["u1"]["sources"]), ["main", "p2"])
            self.assertEqual(self.cfg["users"][0]["sources"][-1]["role"], "extra")

    def test_no_sources_key_gets_the_built_in_slots(self):
        self.cfg["users"][0].pop("sources")
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "builtin"):
            self.assertEqual(self.add(YT)[0], 200)
        self.assertEqual([x["id"] for x in self.cfg["users"][0]["sources"]], ["main", "gym"])
        self.assertEqual(self.sec["u1"]["sources"], {"main": YT})

    def test_windows_tasks_keep_their_own_link(self):
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "windows"):
            self.assertEqual(self.add(YT)[0], 200)
        self.assertEqual(sorted(self.sec["u1"]["sources"]), ["p2"])

    def test_link_question_only_replaces_when_there_is_a_link(self):
        with mock.patch.object(L.U.sonopaths, "SCHEDULER", "builtin"):
            ctx = Ctx()
            L._act("link", {"uid": "u1", "sid": "main", "youtube": YT, "confirmed": True}, ctx)
            self.assertTrue(ctx.asked[0].startswith("Use this playlist"), ctx.asked)
            ctx = Ctx()
            L._act("link", {"uid": "u1", "sid": "main", "youtube": YT2, "confirmed": True}, ctx)
            self.assertTrue(ctx.asked[0].startswith("Replace"), ctx.asked)


class OwnerExtrasWithMultiUserOff(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-extras-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.s = load_script("sonomill/fetch/sources.py", "sources_extras_under_test")
        self.s.SOURCES_DIR = self.tmp / "sources"

    def fake(self, owner_sources, multi):
        owner = {"uid": "u1", "enabled": True, "sources": owner_sources}
        other = {"uid": "u9", "enabled": True, "sources": [{"id": "s1", "role": "extra"}]}
        return types.SimpleNamespace(OWNER_UID="u1", multiuser=lambda: multi, all=lambda feature=None: [owner, other],
                                     get=lambda uid: {"u1": owner, "u9": other}[uid])

    def test_the_sync_step_reads_them_all_elsewhere(self):
        rr = self.tmp / "rr.json"
        self.s.users = self.fake([{"id": "main", "role": "main"}, {"id": "p2", "role": "extra"}], True)
        with mock.patch.object(self.s.sonopaths, "SCHEDULER", "builtin"):
            self.assertEqual(self.s.owner_extras(), [])
            self.assertIsNone(self.s._next_user(rr, False))
            self.assertEqual(self.s._next_user(rr, True), "u9")
            self.assertTrue(self.s.managed("u1", {"id": "main", "role": "main"}))

    def test_rotation(self):
        p = mock.patch.object(self.s.sonopaths, "SCHEDULER", "windows")   # sync.ps1 reads main there, so extras are left
        p.start()
        self.addCleanup(p.stop)
        rr = self.tmp / "rr.json"
        self.s.users = self.fake([{"id": "main", "role": "main"}], False)
        self.assertIsNone(self.s._next_user(rr, False))              # single user, one playlist: nothing to do here
        self.s.users = self.fake([{"id": "main", "role": "main"}, {"id": "p2", "role": "extra"}], False)
        self.assertEqual(self.s._next_user(rr, False), "u1")         # the owner's second playlist, multi-user off
        self.assertEqual(self.s._next_user(rr, True), "u1")
        rr.write_text(json.dumps({"last": "u1"}))
        self.assertEqual(self.s._next_user(rr, True), "u9")          # multi-user on: as before

    def test_scheduler_runs_the_step_when_due(self):
        sched = load_script("sonomill/ops/scheduler.py", "scheduler_sources_due")
        sched._users = lambda: types.SimpleNamespace(multiuser=lambda: False, OWNER_UID="u1")
        with mock.patch("sonomill.fetch.sources.owner_extras", return_value=[{"id": "p2"}]):
            self.assertTrue(sched.condition("sources-due"))
        with mock.patch("sonomill.fetch.sources.owner_extras", return_value=[]):
            self.assertFalse(sched.condition("sources-due"))
        sched._users = lambda: types.SimpleNamespace(multiuser=lambda: True, OWNER_UID="u1")
        self.assertTrue(sched.condition("sources-due"))
        job = json.loads((ROOT / "schedule.default.json").read_text(encoding="utf-8"))
        text = json.dumps(job)
        self.assertIn('"name": "sources", "run": "sources.py", "args": ["sync"], "timeout": 180, "when": "sources-due"', text)


class GuidePage(unittest.TestCase):
    def test_files(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js")
        guide = (js / "pages" / "setupguide.js").read_text(encoding="utf-8")
        self.assertIn("form[data-playlist]", guide)
        self.assertIn("/api/action/listeners/add_source", guide)
        self.assertIn("data-guide-open", guide)
        self.assertIn("sono.guideBack", guide)
        app = (js / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="guideback"', app)
        self.assertIn("sono.guideBack", app)
        self.assertIn("['#/settings/setup', 'Back to Get started']", app)


if __name__ == "__main__":
    unittest.main()

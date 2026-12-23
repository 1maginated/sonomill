r"""21 Dec 2026 (onboarding testing, 9, 10, 11, 14, 15, 18): the welcome steps and Get started, polished.

9: the Done step names the Starter Mix only when one was made. 10: suggested artists leave out YouTube's auto channels,
channels named after the genre, and near duplicates. 11: "This is me" says the account comes from Navidrome. 14: "I've kept
the password" only once a backup password exists, and Back up now. 15: an action's result is not overwritten by a refresh
that started before it. 18: Back from Artists keeps the picked genres.
"""
import json
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
TESTS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(ROOT / "dashboard"))

from sonomill.settings import admin_setup as A  # noqa: E402
from sonoweb import onboarding as onb  # noqa: E402
import test_admin_setup_page as page  # noqa: E402

APP = (ROOT / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")


class SuggestedArtists(unittest.TestCase):
    def test_filter(self):
        self.assertFalse(onb.suggestable("Hip Hop Beats", "Hip Hop"))
        self.assertFalse(onb.suggestable("Hip Hop Romanesc - Topic", "Hip Hop"))
        self.assertTrue(onb.suggestable("POP SMOKE", "Hip Hop"))
        self.assertTrue(onb.suggestable("Hip Hop Harry", "Rap"))
        self.assertFalse(onb.suggestable("", "Rap"))

    def test_no_near_duplicates(self):
        hits = [{"artist": "POP SMOKE", "browseId": "A"}, {"artist": "Pop Smoke ", "browseId": "B"},
                {"artist": "P.O.P", "browseId": "C"}, {"artist": "P O P", "browseId": "D"},
                {"artist": "Hip Hop Beats", "browseId": "E"}]
        yt = types.SimpleNamespace(search=lambda q, filter=None, limit=0: hits)
        fake = types.SimpleNamespace(_ytmusic=lambda: yt, _thumb=lambda t: "")
        with mock.patch.dict(sys.modules, {"sonoweb.songsearch": fake}), mock.patch.object(onb, "__package__", "sonoweb"):
            import sonoweb
            with mock.patch.object(sonoweb, "songsearch", fake, create=True):
                names = [a["artist"] for a in onb.online_artists(["Hip Hop", "Rap"])]
        self.assertEqual(names, ["POP SMOKE", "P.O.P"])


class WelcomeSteps(unittest.TestCase):
    def test_done_step_names_the_mix_only_when_made(self):
        self.assertIn("d.mix ?", APP)
        self.assertIn('show("find")', APP)
        self.assertNotIn('show("search")', APP)
        self.assertIn("none of them gave songs", (ROOT / "sonoweb" / "onboarding.py").read_text(encoding="utf-8"))

    def test_back_keeps_genres(self):
        self.assertIn("async function onbStart(keep)", APP)
        self.assertIn('["Back", () => onbStart(true)]', APP)
        self.assertIn("ONB.genres.includes(g.genre)", APP)


@unittest.skipUnless(page.NODE, "node is not installed")
class GuideBackups(unittest.TestCase):
    def html(self, key_ready, can):
        d = page.status()
        for s in d["steps"]:
            if s["id"] == "backups":
                s.update(key_ready=key_ready, can_back_up=can)
        return page.run("out.h = m.guideHtml(%s);" % json.dumps(d))["h"]

    def test_kept_password_needs_a_password(self):
        self.assertNotIn('data-do="kept_password"', self.html(False, True))
        self.assertIn('data-do="kept_password"', self.html(True, True))
        self.assertIn('data-run-job="backup"', self.html(False, True))
        self.assertNotIn('data-run-job="backup"', self.html(False, False))

    def test_me_form_says_where_the_account_comes_from(self):
        self.assertIn("create the first user there", page.run("out.h = m.guideHtml(%s);" % json.dumps(page.status()))["h"])

    def test_status_marks_the_backups_step(self):
        f = {"restic": True, "backup_off": False, "backup_key_ready": False}
        with mock.patch.object(A, "write_state", lambda *a, **k: None):
            b = next(s for s in A.status(f, {})["steps"] if s["id"] == "backups")
        self.assertEqual((b["key_ready"], b["can_back_up"]), (False, True))


class BackupNow(unittest.TestCase):
    def test_backup_can_start_now(self):
        from sonomill.ops import scheduler
        self.assertIn("backup", scheduler.RUN_NOW)


class ActionWinsOverAnOldRefresh(unittest.TestCase):
    def test_refresh_started_before_an_action_is_not_kept(self):
        import server as D
        D.LOG = D.Path(D.os.devnull)   # not the real dashboard.log of the folder the tests run in
        mod = types.SimpleNamespace(get=lambda: (D.forget("x"), {"summary": "old"})[1])
        with mock.patch.object(D, "load_panels", lambda: [{"id": "x", "mod": mod, "err": None, "title": "X", "ttl": 30}]), \
                mock.patch.object(D, "folders_for", lambda pid: []):
            D._results.pop("x", None)
            self.assertEqual(D.run_panel("x", fresh=True)["summary"], "old")       # answered, but
            self.assertNotIn("x", D._results)                                    # not kept: an action came after it began
            mod.get = lambda: {"summary": "new"}
            D.run_panel("x", fresh=True)
            self.assertEqual(D._results["x"][1]["summary"], "new")
        D._results.pop("x", None)


if __name__ == "__main__":
    unittest.main()

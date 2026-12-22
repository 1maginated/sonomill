r"""21 Dec 2026 (onboarding testing, findings 4 to 8 and 17): adding a listener on a new install.

4: the welcome steps open for a listener added with Add someone (which always asks for a playlist link).
5: multi-user can be switched on without Tailscale (only a tailnet needs the "your devices" list).
6: messages name the login script that exists (python set-nd-login.py --service).
7: the "default for new users" refusal says it is Navidrome's own default and where to switch it off.
8: a listener the admin added reads why Sonomill isn't working for them while multi-user is off.
17: People takes a fresh snapshot when a registered account is missing from the cached one.
"""
import json
import os
import pathlib
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))

from panels import listeners as L  # noqa: E402
from sonoweb import onboarding as onb  # noqa: E402
from sonoweb import server  # noqa: E402


class Ctx:
    is_local, proxied = True, False

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        pass


class MultiUserWithoutTailscale(unittest.TestCase):
    def setUp(self):
        self.cfg = {"owner_pool_rule": True, "users": [{"uid": "u1"}]}
        for p in (mock.patch.object(L, "_raw", lambda: self.cfg), mock.patch.object(L, "_save_cfg", lambda cfg, what: None)):
            p.start()
            self.addCleanup(p.stop)

    def switch(self):
        return L._act("switch", {"key": "multiuser", "on": True, "confirmed": True}, Ctx())

    def test_no_tailscale_no_devices_needed(self):
        with mock.patch.object(L, "_tailnet", lambda: []):
            self.assertEqual(self.switch()[0], 200)
        self.assertTrue(self.cfg["multiuser"])

    def test_tailnet_still_needs_devices(self):
        with mock.patch.object(L, "_tailnet", lambda: [{"ip": "100.1.1.1", "mine": True}]):
            with self.assertRaisesRegex(L._Bad, "devices"):
                self.switch()


class WelcomeStepsForNewListeners(unittest.TestCase):
    def setUp(self):
        onb._HIST.clear()
        self.addCleanup(onb._HIST.clear)

    def history(self, added):
        rec = {"uid": "u5", "sources": [{"id": "p1"}]}
        if added is not None:
            rec["added"] = added
        fake = mock.Mock(OWNER_UID="u1", state_dir=lambda uid: pathlib.Path("/nonexistent"), get=lambda uid: rec,
                         source_url=lambda uid, sid: "https://www.youtube.com/playlist?list=PLx")
        with mock.patch.dict(sys.modules, {"users": fake}):
            return onb.has_history({"uid": "u5"})

    def test_link_from_add_someone_is_not_history(self):
        self.assertFalse(self.history("2026-12-21"))

    def test_older_listeners_keep_the_old_rule(self):
        self.assertTrue(self.history("2026-11-22"))
        onb._HIST.clear()
        self.assertTrue(self.history(None))


class ListenerNote(unittest.TestCase):
    def fake(self, multi=False, enabled=True, uid="u5"):
        return mock.Mock(OWNER_UID="u1", by_nd_id=lambda nd: uid, multiuser=lambda: multi,
                         get=lambda u: {"enabled": enabled})

    def test_multiuser_off_says_so(self):
        with mock.patch.dict(sys.modules, {"users": self.fake()}):
            self.assertIn("multi-user", server.not_listener_note("nd-5"))

    def test_paused_and_unknown(self):
        with mock.patch.dict(sys.modules, {"users": self.fake(multi=True, enabled=False)}):
            self.assertIn("paused", server.not_listener_note("nd-5"))
        with mock.patch.dict(sys.modules, {"users": self.fake(uid=None)}):
            self.assertIn("Ask the admin to add you", server.not_listener_note("nd-x"))

    def test_page_uses_the_note(self):
        app = (ROOT / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("ME.listener_note", app)


class Messages(unittest.TestCase):
    def test_no_script_that_isnt_there(self):
        self.assertFalse((ROOT / "set-nd-login.ps1").exists())
        for f in ("sonomill/accounts/admin.py", "sonomill/accounts/navidrome.py", "sonomill/mixes/playlistbox.py", "sonomill/mixes/brain_radio.py",
                  "sonomill/mixes/audiomuse_setup.py", "sonoweb/static/account.js", "sonomill/discovery/curator_apply.py",
                  "sonomill/discovery/recommend_apply.py"):
            self.assertNotIn("set-nd-login.ps1", (ROOT / f).read_text(encoding="utf-8"), f)

    def test_default_library_message_says_where(self):
        text = (ROOT / "sonomill/accounts/admin.py").read_text(encoding="utf-8")
        self.assertIn("Navidrome marks its first library that way by itself", text)
        self.assertIn("switch off 'Default for new users'", text)


class FreshSnapshotForNewAccounts(unittest.TestCase):
    def test_missing_account_takes_a_fresh_snapshot(self):
        calls = []

        def nd(fresh=False):
            calls.append(fresh)
            return {"nd-1": {}, "nd-5": {}} if fresh else {"nd-1": {}}
        raw = {"users": [{"uid": "u1", "nd_user_id": "nd-1"}, {"uid": "u5", "nd_user_id": "nd-5"}]}
        with mock.patch.object(L, "_nd", nd), mock.patch.object(L, "_raw", lambda: raw):
            try:
                L.get()
            except Exception:
                pass                                  # the rest of get() reads this machine; only the snapshot matters here
        self.assertEqual(calls[:2], [False, True])


if __name__ == "__main__":
    unittest.main()

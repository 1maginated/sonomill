r"""Two-step sign-in for admins (22 Dec 2026, roadmap 56): the admin_web.require_two_step switch on the listener page
(sonoweb/server.py) and the two-step panel (dashboard/panels/two_step.py): who has it on, the switch, and
turning it off for a lost phone.
    python -m unittest tests.test_two_step_admins -v
"""
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonopaths  # noqa: E402
import test_adminsplit as A  # noqa: E402
from sonoweb import twostep  # noqa: E402

_spec = importlib.util.spec_from_file_location("panel_two_step_test", ROOT / "dashboard" / "panels" / "two_step.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


def turn_on(uid, name):
    key, now = twostep.new_secret(), time.time()
    twostep.enable(uid, name, key, twostep.code_at(key, int(now) // 30), now)


class Store:
    def setUp(self):
        self._home = tempfile.TemporaryDirectory()
        p = mock.patch.object(twostep, "HOME", self._home.name)
        p.start()
        self.addCleanup(self._home.cleanup)
        self.addCleanup(p.stop)
        super().setUp()


class OnTheListenerPage(Store, A.AdminProxyTest):
    """AdminProxyTest's own tests run here too, so the switch being off changes nothing."""

    def require(self, on=True):
        self.set_cfg(admin_web={"enabled": True, "dashboard_port": self.dash.server_address[1], "require_two_step": on})

    def test_admin_without_it_is_sent_to_the_card(self):
        ck, me = self.login("boss")
        self.assertFalse(me["admin_two_step"])
        self.require()
        st, _d, r = self.raw("GET", "/sonomill/admin/", ck)
        self.assertEqual((st, r.getheader("Location")), (303, "/sonomill/?two-step"))
        self.assertEqual(self.raw("GET", "/sonomill/?two-step", ck)[0], 200)
        st, body, _r = self.raw("GET", "/sonomill/admin/api/feed", ck)
        self.assertEqual(st, 403)
        self.assertIn(b"two-step sign-in", body)
        self.assertEqual(self.raw("POST", "/sonomill/admin/api/action/x/y", ck, {"X-Dash": "1", "Content-Type": "application/json"}, b"{}")[0], 403)
        self.assertEqual(self.call("GET", "/api/admin/requests", cookie=ck)[0], 403)
        self.assertEqual(A.FakeDash.seen, [])                                          # nothing reached the dashboard
        st, me, _ = self.call("GET", "/api/me", cookie=ck)                             # the listener page still works
        self.assertEqual((st, me["admin_two_step"], me["admin_dashboard"]), (200, True, True))

    def test_turning_it_on_opens_the_admin_tab(self):
        ck, _me = self.login("boss")
        self.require()
        d = self.call("POST", "/api/me/two-step/start", {}, cookie=ck)[1]
        st, d, _ = self.call("POST", "/api/me/two-step/confirm", {"code": twostep.code_at(d["key"], int(time.time()) // 30)}, cookie=ck)
        self.assertEqual(st, 200, d)
        self.assertEqual(self.raw("GET", "/sonomill/admin/", ck)[0], 200)
        self.assertFalse(self.call("GET", "/api/me", cookie=ck)[1]["admin_two_step"])

    def test_a_damaged_file_keeps_the_admin_tab_closed(self):
        ck, _me = self.login("boss")
        turn_on("other", "sam")
        self.require()
        twostep.store_path().write_bytes(b"{")
        self.assertEqual(self.raw("GET", "/sonomill/admin/api/feed", ck)[0], 503)
        self.assertEqual(self.call("GET", "/api/admin/requests", cookie=ck)[0], 503)
        self.assertEqual(A.FakeDash.seen, [])
        st, me, _ = self.call("GET", "/api/me", cookie=ck)
        self.assertEqual((st, me["admin_two_step"], me["two_step"]["unknown"]), (200, False, True))

    def test_listeners_are_not_asked(self):
        ck, _me = self.login()
        self.require()
        self.assertFalse(self.call("GET", "/api/me", cookie=ck)[1]["admin_two_step"])


class Ctx:
    def __init__(self, user="owner", proxied=False, local=True):
        self.user, self.proxied, self.is_local, self.asked, self.lines = user, proxied, local, [], []

    def need_confirm(self, body, text):
        if not body.get("confirmed"):
            self.asked.append(text)
            raise RuntimeError("asked")

    def log(self, line):
        self.lines.append(line)


ACCOUNTS = [{"id": "a1", "login": "Rosa B", "name": "Rosa", "admin": True}, {"id": "a2", "login": "sam", "name": "Sam", "admin": True},
            {"id": "l1", "login": "lis", "name": "Lis", "admin": False}, {"id": "s1", "login": "sono-scripts", "name": "Scripts", "admin": True}]


class Panel(Store, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.cfg = Path(self._home.name) / "config.json"
        self.cfg.write_text(json.dumps({"admin_web": {"access": "any"}}), encoding="utf-8")
        self.sent = []
        for p in (mock.patch.object(sonopaths, "CONFIG_FILE", self.cfg), mock.patch.dict(os.environ, {"SONO_ADMIN_REQUIRE_TWO_STEP": ""}),
                  mock.patch.object(P, "_accounts", lambda: [dict(a) for a in ACCOUNTS]), mock.patch.object(P, "_owner_id", lambda: "l1"),
                  mock.patch.object(P, "_service", lambda: "sono-scripts"),
                  mock.patch.object(P.admin_alert, "notify", lambda ctx, what: self.sent.append(what))):
            p.start()
            self.addCleanup(p.stop)
        turn_on("a1", "Rosa B")

    def raw(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))["admin_web"]

    def test_who_has_it_on(self):
        d = P.get()["data"]
        self.assertEqual([(p["name"], p["admin"], p["on"]) for p in d["people"]],
                         [("Lis", True, False), ("Rosa", True, True), ("Sam", True, False)])        # the owner is an admin; no scripts login
        self.assertEqual((d["required"], d["people"][1]["recovery_left"]), (False, 10))
        self.assertNotIn("key", json.dumps(d))

    def test_the_switch_asks_and_names_who_is_left(self):
        c = Ctx()
        with self.assertRaises(RuntimeError):
            P.act("require", {"on": True}, c)
        self.assertIn("Lis, Sam don't have it on yet", c.asked[0])
        self.assertNotIn("require_two_step", self.raw())
        self.assertEqual(P.act("require", {"on": True, "confirmed": True}, c)[0], 200)
        self.assertEqual(self.raw(), {"access": "any", "require_two_step": True})
        self.assertIn("required for admins, 2 still without it", P.get()["summary"])
        P.act("require", {"on": False, "confirmed": True}, c)
        self.assertIs(self.raw()["require_two_step"], False)
        self.assertEqual(self.sent, [P.KEY, P.KEY])
        self.assertEqual(P.act("require", {"on": "yes"}, c)[0], 400)

    def test_lost_phone(self):
        c = Ctx("sam", proxied=True, local=False)
        with self.assertRaises(RuntimeError):
            P.act("off", {"id": "a1"}, c)
        self.assertTrue(twostep.is_on("a1"))
        self.assertEqual(P.act("off", {"id": "a1", "confirmed": True}, c)[0], 200)
        self.assertFalse(twostep.is_on("a1"))
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(P.act("off", {"id": "a1", "confirmed": True}, c)[0], 400)

    def test_an_open_session_cannot_remove_its_own_second_step(self):
        me = Ctx("RosaB", proxied=True, local=False)                 # as adminproxy.py passes "Rosa B"
        self.assertEqual(P.act("off", {"id": "a1", "confirmed": True}, me)[0], 400)
        with mock.patch.object(P, "_accounts", side_effect=OSError("no database")):
            self.assertEqual(P.act("off", {"id": "a1", "confirmed": True}, me)[0], 400)
        self.assertTrue(twostep.is_on("a1"))
        self.assertEqual(P.act("off", {"id": "a1", "confirmed": True}, Ctx())[0], 200)      # on the server itself it works

    def test_a_damaged_file_says_what_to_do(self):
        twostep.store_path().write_bytes(b"{")
        r = P.get()
        self.assertEqual((r["status"], r["data"]["people"]), ("bad", []))
        for text in (r["data"]["problem"], r["alerts"][0]["text"], r["blocks"][0]["text"]):
            self.assertIn("python -m sonoweb.twostep reset", text)
        self.assertIn("nobody can sign in", r["summary"])
        code, d = P.act("off", {"id": "a1", "confirmed": True}, Ctx())
        self.assertEqual(code, 503)
        self.assertIn("backup", d["error"])
        self.assertEqual(twostep.store_path().read_bytes(), b"{")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()

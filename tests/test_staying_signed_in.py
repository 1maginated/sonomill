r"""Keep me signed in on this device (roadmap 79d, 30 Dec 2026): sonoweb/staying.py, and what it can and can't do in sonoweb/server.py.
    python -m unittest tests.test_staying_signed_in -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sonoweb import ndclient, server, settings as S, staying, twostep  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402
from tests.test_two_step import Home  # noqa: E402

DAY, HOUR = 86400, 3600
STATIC = ROOT / "sonoweb" / "static"


class Kept(Home, TS.ServerTest):
    # only this file's own tests, not ServerTest's again
    for _n in [n for n in dir(TS.ServerTest) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self._pings = mock.patch.object(ndclient.Subsonic, "call", return_value={})
        self.ping = self._pings.start()
        self.addCleanup(self._pings.stop)

    def sign_in(self, name="lis", keep=True, **more):
        st, d, ck = self.call("POST", "/api/login", dict({"username": name, "password": "pw", "keep": keep}, **more))
        self.assertEqual(st, 200, d)
        return ck.split(";")[0], ck, d

    def session(self, ck):
        return server.SESSIONS[server._key(ck.split("=", 1)[1])]

    def older(self, ck, days, unused=0.0):
        """As if this sign-in was `days` old and last used `unused` days ago."""
        s = self.session(ck)
        s.update(t=time.time() - days * DAY, seen=time.time() - unused * DAY)
        return s

    def me(self, ck):
        return self.call("GET", "/api/me", cookie=ck)[0]

    # ---- how long
    def test_without_the_box_nothing_changes(self):
        for body in ({}, {"keep": "yes"}, {"keep": 1}):
            ck, whole, _d = self.sign_in(**dict({"keep": False}, **body))
            self.assertIn("Max-Age=%d;" % (72 * HOUR), whole)
            self.older(ck, 2.9)
            self.assertEqual(self.me(ck), 200)
            self.older(ck, 3.1)
            self.assertEqual(self.me(ck), 401)

    def test_a_kept_device_lasts_while_it_is_used(self):
        ck, whole, _d = self.sign_in()
        self.assertIn("Max-Age=%d;" % (180 * DAY), whole)
        self.assertIn("HttpOnly", whole); self.assertIn("SameSite=Strict", whole)
        self.older(ck, 100, 29)
        self.assertEqual(self.me(ck), 200)
        self.assertLess(time.time() - self.session(ck)["seen"], 5)              # used now
        self.older(ck, 100, 31)
        self.assertEqual(self.me(ck), 401)

    def test_it_ends_after_half_a_year_all_the_same(self):
        ck, _w, _d = self.sign_in()
        self.older(ck, 181)
        self.assertEqual(self.me(ck), 401)

    def test_the_admin_takes_the_box_away(self):
        self.assertEqual(S.web(True)["keep_days"], 30)
        ck, _w, _d = self.sign_in()
        self.older(ck, 10)
        self.set_cfg(listener_web={"keep_days": 0})
        self.assertEqual(self.me(ck), 401)                                      # kept ones become ordinary ones
        st, d, _c = self.call("GET", "/api/me")
        self.assertEqual((st, d["keep_days"]), (401, 0))
        _ck, whole, _d = self.sign_in()
        self.assertIn("Max-Age=%d;" % (72 * HOUR), whole)
        for v, want in ((-3, 0), (400, 90), (7, 7)):
            self.set_cfg(listener_web={"keep_days": v})
            self.assertEqual(S.web(True)["keep_days"], want)

    def test_a_restart_keeps_it(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "SESSION_FILE", Path(d) / "s.json"):
            kept, plain = self.sign_in()[0], self.sign_in(keep=False)[0]
            for ck in (kept, plain):
                self.older(ck, 10)
            with server._SLOCK:
                server._save_sessions_locked()
            server.SESSIONS.clear()
            self.assertEqual(server.load_sessions(), 1)
            self.ping.reset_mock()
            self.assertEqual((self.me(kept), self.me(plain)), (200, 401))
            self.assertEqual(self.ping.call_count, 1)                           # one read back from the file is tried first
            text = json.loads((Path(d) / "s.json").read_text(encoding="utf-8"))
            for s in text["sessions"].values():                                 # a file from before this change
                for k in ("kept", "seen", "device", "pid"):
                    s.pop(k)
                s["t"] = time.time() - HOUR
            (Path(d) / "s.json").write_text(json.dumps(text), encoding="utf-8")
            server.SESSIONS.clear()
            self.assertEqual(server.load_sessions(), 1)
            self.assertEqual((self.me(kept), self.session(kept)["kept"]), (200, False))

    def test_two_step_carries_the_box(self):
        key = twostep.new_secret()
        twostep.enable("nd-user", "lis", key, twostep.code_at(key, int(time.time() - 300) // 30), time.time() - 300)
        st, d, _c = self.call("POST", "/api/login", {"username": "lis", "password": "pw", "keep": True})
        self.assertEqual(d["step"], "code")
        st, d, ck = self.call("POST", "/api/login/code", {"ticket": d["ticket"], "code": twostep.code_at(key, int(time.time()) // 30)})
        self.assertEqual(st, 200, d)
        self.assertTrue(self.session(ck.split(";")[0])["kept"])

    # ---- a lost or shared device
    def test_an_old_kept_sign_in_opens_no_other_door(self):
        ck, _w, _d = self.sign_in("boss")
        self.assertEqual(self.call("GET", "/api/admin/requests", cookie=ck)[0], 200)
        self.assertFalse(self.call("GET", "/api/me", cookie=ck)[1]["admin_again"])
        self.older(ck, 4)
        st, d, _c = self.call("GET", "/api/me", cookie=ck)
        self.assertEqual((st, d["admin_again"]), (200, True))
        for method, path, body in (("GET", "/api/admin/requests", None), ("POST", "/api/admin/decide", {}), ("POST", "/api/me/two-step/start", {}),
                                   ("POST", "/api/me/reset/answer", {"id": "0" * 16, "mine": True})):
            st, d, _c = self.call(method, path, body, cookie=ck)
            self.assertEqual((st, d.get("error")), (403, staying.AGAIN), path)
        self.assertEqual(self.call("GET", "/admin/", cookie=ck)[0], 303)        # to the password, and then back
        self.assertEqual(self.call("GET", "/admin/api/state", cookie=ck)[0], 401)

    def test_the_box_never_makes_a_sign_in_shorter(self):
        self.set_cfg(listener_web={"keep_days": 1})
        ck, _w, _d = self.sign_in()
        self.older(ck, 2.5, 2.4)                                                # an ordinary one lasts three days, used or not
        self.assertEqual(self.me(ck), 200)
        self.older(ck, 3.5, 1.1)
        self.assertEqual(self.me(ck), 401)

    def test_somebody_taken_off_the_list_or_paused_is_no_listener_any_more(self):
        ck, _w, _d = self.sign_in()
        self.assertEqual(self.call("GET", "/api/me/look", cookie=ck)[0], 200)
        with mock.patch.object(server, "uid_for", lambda nd: None):
            with mock.patch("sonomill.core.users.load_error", return_value="users.json: half written"):
                self.assertTrue(self.call("GET", "/api/me", cookie=ck)[1]["user"]["listener"])          # says nothing about anybody
            self.assertFalse(self.call("GET", "/api/me", cookie=ck)[1]["user"]["listener"])
            self.assertEqual(self.call("GET", "/api/home", cookie=ck)[0], 403)
        self.assertTrue(self.call("GET", "/api/me", cookie=ck)[1]["user"]["listener"])                  # and back again

    def test_somebody_who_is_no_admin_any_more_is_treated_like_everyone_within_the_hour(self):
        ck, _w, _d = self.sign_in("boss")
        s = self.session(ck)
        s["checked"] -= HOUR + 1
        self.ping.return_value = {"user": {"adminRole": True}}
        self.assertEqual((self.me(ck), s["user"]["is_admin"]), (200, True))
        s["checked"] -= HOUR + 1
        self.ping.return_value = {"user": {"adminRole": False}}
        self.assertEqual((self.me(ck), s["user"]["is_admin"]), (200, False))
        self.assertEqual(self.call("GET", "/api/admin/requests", cookie=ck)[0], 403)

    def test_a_password_changed_somewhere_else_ends_it_within_an_hour(self):
        ck, _w, _d = self.sign_in()
        self.ping.reset_mock()
        self.assertEqual(self.me(ck), 200)
        self.ping.assert_not_called()                                           # just signed in
        self.session(ck)["checked"] = time.time() - HOUR - 1
        self.ping.side_effect = ndclient.NDError("down", None)
        self.assertEqual(self.me(ck), 200)                                      # Navidrome is restarting: nobody is signed out
        self.session(ck)["checked"] -= 601
        self.ping.side_effect = ndclient.NDError("wrong", 40)
        self.assertEqual(self.me(ck), 401)
        self.assertEqual(len(server.SESSIONS), 0)

    def test_a_login_the_admin_blocks_is_out_at_once(self):
        ck, _w, _d = self.sign_in()
        with mock.patch.object(server, "is_blocked_login", return_value=True):
            self.assertEqual(self.me(ck), 401)

    def test_the_list_of_devices(self):
        a, b, c = self.sign_in()[0], self.sign_in(keep=False)[0], self.sign_in()[0]
        boss = self.sign_in("boss")[0]
        self.older(b, 1, 0.5)
        self.older(c, 9, 2)
        st, d, _c = self.call("GET", "/api/me/devices", cookie=a)
        self.assertEqual(st, 200)
        self.assertEqual([(x["here"], x["kept"]) for x in d["devices"]], [(True, True), (False, False), (False, True)])
        self.assertEqual(set(d["devices"][0]), {"id", "device", "since", "seen", "kept", "here"})      # no address, no key
        theirs = self.call("GET", "/api/me/devices", cookie=boss)[1]["devices"]
        self.assertEqual(len(theirs), 1)
        st, d, _c = self.call("POST", "/api/me/devices", {"id": theirs[0]["id"]}, cookie=a)
        self.assertEqual((st, d["message"], self.me(boss)), (200, "That device was signed out already.", 200))     # somebody else's

    def test_signing_out_one_and_the_others(self):
        a, b, c = (self.sign_in()[0] for _ in range(3))
        self.call("POST", "/api/me/devices", {"id": self.session(b)["pid"]}, cookie=a)
        self.assertEqual([self.me(x) for x in (a, b, c)], [200, 401, 200])
        st, d, _c = self.call("POST", "/api/me/devices", {"id": self.session(a)["pid"]}, cookie=a)
        self.assertEqual(self.me(a), 200)                                       # this one has Sign out
        self.sign_in()
        st, d, _c = self.call("POST", "/api/me/devices", {"others": True}, cookie=a)
        self.assertEqual((d["message"], len(d["devices"])), ("Signed out on 2 devices.", 1))
        self.assertEqual([self.me(x) for x in (a, c)], [200, 401])
        for bad in ({}, {"id": "x"}, {"id": 5}, {"others": "yes"}):
            self.assertEqual(self.call("POST", "/api/me/devices", bad, cookie=a)[0], 400)
        self.assertEqual(self.call("POST", "/api/me/devices", {"others": True})[0], 401)
        self.assertEqual(self.call("POST", "/api/me/devices", {"others": True}, cookie=a, header=False)[0], 403)

    def test_a_new_password_signs_the_others_out_and_keeps_this_one(self):
        a, b = self.sign_in()[0], self.sign_in()[0]
        new = {"id": "nd-user", "username": "lis", "name": "Lis", "is_admin": False, "salt": "s", "token": "t2"}
        with mock.patch.object(ndclient, "change_password", return_value=new):
            st, _d, ck = self.call("POST", "/api/me/password", {"current": "pw", "new": "a longer one 5"}, cookie=a)
        self.assertEqual(st, 200)
        self.assertIn("Max-Age=%d;" % (180 * DAY), ck)
        self.assertEqual([self.me(x) for x in (a, b, ck.split(";")[0])], [401, 401, 200])


class Page(unittest.TestCase):
    def test_what_a_browser_is_called(self):
        self.assertEqual(staying.browser("Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"), "Chrome on Windows")
        self.assertEqual(staying.browser("curl/8"), "Browser")
        self.assertEqual(staying.browser(None), "Browser")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_card(self):
        js = (STATIC / "devices.js").read_text(encoding="utf-8")
        now = 1798600000
        rows = [{"id": "a" * 12, "device": "Chrome on Windows", "since": now - 9 * DAY, "seen": now, "kept": True, "here": True},
                {"id": "b" * 12, "device": "<b>x</b>", "since": now - DAY, "seen": now - 3 * HOUR, "kept": False, "here": False}]
        out = subprocess.run(["node", "-e", "global.window = {};" + js + ";console.log(JSON.stringify([window.SonoDevices.html(%s, %d), window.SonoDevices.html(%s, %d)]))" % (
            json.dumps(rows), now, json.dumps(rows + [dict(rows[1], id="c" * 12, seen=now - 49 * HOUR)]), now)], capture_output=True, text=True, check=True).stdout
        two, three = json.loads(out)
        self.assertIn("This device", two)
        self.assertIn("kept signed in", two)
        self.assertIn("Used 3 hours ago", two)
        self.assertEqual(two.count("data-out="), 1)                             # not on this device
        self.assertNotIn("<b>x</b>", two)
        self.assertNotIn("data-others", two)
        self.assertIn("Used 2 days ago", three)
        self.assertIn("data-others", three)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_late_answer_does_not_undo_a_tick(self):
        js = (STATIC / "devices.js").read_text(encoding="utf-8")
        out = subprocess.run(["node", "-e", """global.window = {}; const el = { keepBox: { hidden: true }, keepT: {}, loginForm: { keep: { checked: true } } };
            global.document = { getElementById: (i) => el[i] };""" + js + """;const S = window.SonoDevices, f = el.loginForm.keep, out = [];
            S.offer(30); out.push(f.checked); f.checked = true; S.offer(30); out.push(f.checked); S.offer(0); out.push(f.checked); S.offer(30, true); out.push(f.checked); console.log(JSON.stringify(out))"""],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [False, True, False, True])

    def test_the_box_is_never_ticked_beforehand(self):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('<input type="checkbox" name="keep" aria-describedby="keepT">', html)
        self.assertLess(html.index("static/app.js"), html.index("static/devices.js"))


if __name__ == "__main__":
    unittest.main()

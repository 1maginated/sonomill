r"""Forgot password: approved self-reset (13 Dec 2026, roadmap item 27; docs/designs/review-2026-12.md section 4).

The rules these tests pin: the answer never says whether a username exists; only a listener account can be reset; an admin
approves before anything changes; the device that asked is the only one that can set the password, once; requests expire;
limits count decoys too; the secret and the password are never stored; the listener page reaches the dashboard only over
the local channel with the token, and the Admin tab's proxy never forwards /internal/.
Everything runs on temporary files, a fake Navidrome and throw-away local servers.
    python -m unittest tests.test_forgot_password -v
"""
import http.client, json, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pwreset  # noqa: E402
from sonoweb import adminproxy, forgot  # noqa: E402
import test_sonoweb as TS  # noqa: E402

LISTENER = {"nd_id": "nd-user", "uid": "u7", "display": "Lena", "login": "lis"}


class World:
    """A fake Navidrome and alert target for pwreset.HOOKS."""

    def __init__(self):
        self.t = 1_800_000_000.0
        self.passwords, self.notes, self.fail = {}, [], None

    def resolve(self, login):
        return dict(LISTENER) if login.lower() == "lis" else None

    def set_password(self, nd_id, uid, password):
        if self.fail:
            raise self.fail
        self.passwords[nd_id] = password

    def hooks(self):
        return {"resolve": self.resolve, "set_password": self.set_password, "min_length": lambda: 12,
                "notify": lambda title, text, level="warn": self.notes.append((title, text)), "now": lambda: self.t}


class StoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pwreset-"))
        self.w = World()
        self._p = [mock.patch.object(pwreset, "STORE", self.tmp / "password-resets.json"),
                   mock.patch.dict(pwreset.HOOKS, self.w.hooks())]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in self._p:
            p.stop()


class StoreTest(StoreBase):
    def test_same_answer_for_unknown_names_and_decoys_stay_hidden(self):
        real = pwreset.request("lis", "Firefox on Windows", "internet", "1.2.3.4")
        fake = pwreset.request("nobody", "Firefox on Windows", "internet", "1.2.3.4")
        self.assertEqual(set(real), {"secret"}); self.assertEqual(set(fake), {"secret"})
        self.assertEqual(pwreset.status(real["secret"])["state"], "waiting")
        self.assertEqual(pwreset.status(fake["secret"])["state"], "waiting")    # a decoy looks like nobody answered yet
        self.assertEqual([r["login"] for r in pwreset.pending()], ["lis"])
        self.assertEqual(len(self.w.notes), 1)                                     # only the real one tells the admins
        self.assertIn("Lena (lis)", self.w.notes[0][1]); self.assertIn("Firefox on Windows", self.w.notes[0][1])
        self.assertNotIn("http", self.w.notes[0][1])                               # no link that could approve anything

    def test_nothing_secret_is_stored(self):
        s = pwreset.request("lis", "", "home", "10.0.0.2")["secret"]
        rid = pwreset.pending()[0]["id"]
        pwreset.decide(rid, True, "boss")
        pwreset.complete(s, "a brand new password")
        raw = (self.tmp / "password-resets.json").read_text(encoding="utf-8")
        for bad in (s, "a brand new password", "10.0.0.2"):
            self.assertNotIn(bad, raw)

    def test_approve_then_set_once(self):
        s = pwreset.request("lis")["secret"]
        with self.assertRaises(pwreset.Refused) as e:
            pwreset.complete(s, "a brand new password")                         # not approved yet
        self.assertEqual(e.exception.code, 403)
        rid = pwreset.pending()[0]["id"]
        self.assertEqual(pwreset.decide(rid, True, "boss")["state"], "approved")
        st = pwreset.status(s)
        self.assertEqual((st["state"], st["login"], st["min_length"]), ("approved", "lis", 12))
        res = pwreset.complete(s, "a brand new password")
        self.assertEqual(res["nd_id"], "nd-user")
        self.assertEqual(self.w.passwords, {"nd-user": "a brand new password"})
        self.assertEqual(pwreset.status(s)["state"], "none")                     # the secret is spent
        with self.assertRaises(pwreset.Refused):
            pwreset.complete(s, "another new password")
        self.assertEqual(self.w.notes[-1][0], "Password changed")
        self.assertEqual(pwreset.pending(), [])

    def test_password_rules(self):
        s = pwreset.request("lis")["secret"]
        pwreset.decide(pwreset.pending()[0]["id"], True, "boss")
        for pw, code in (("short", 400), ("x" * 129, 400), ("lis", 400)):
            with self.assertRaises(pwreset.Refused) as e:
                pwreset.complete(s, pw)
            self.assertEqual(e.exception.code, code, pw)
        with self.assertRaises(pwreset.Refused):
            pwreset.complete(s, "twelve chars", min_length=20)                  # the page's own minimum counts too
        self.assertEqual(self.w.passwords, {})

    def test_navidrome_failure_keeps_the_approval(self):
        s = pwreset.request("lis")["secret"]
        pwreset.decide(pwreset.pending()[0]["id"], True, "boss")
        self.w.fail = RuntimeError("down")
        with self.assertRaises(pwreset.Refused) as e:
            pwreset.complete(s, "a brand new password")
        self.assertEqual(e.exception.code, 503)
        self.assertEqual(pwreset.status(s)["state"], "approved")
        self.w.fail = None
        pwreset.complete(s, "a brand new password")
        self.assertEqual(self.w.passwords["nd-user"], "a brand new password")

    def test_deny_and_withdraw(self):
        s = pwreset.request("lis")["secret"]
        rid = pwreset.pending()[0]["id"]
        pwreset.decide(rid, True, "boss")
        pwreset.decide(rid, False, "boss")                                      # an approval can be withdrawn
        self.assertEqual(pwreset.status(s)["state"], "denied")
        with self.assertRaises(pwreset.Refused):
            pwreset.complete(s, "a brand new password")
        with self.assertRaises(pwreset.Refused) as e:
            pwreset.decide(rid, True, "boss")                                   # a denied request stays denied
        self.assertEqual(e.exception.code, 409)

    def test_decoys_cannot_be_approved(self):
        pwreset.request("nobody")
        raw = json.loads((self.tmp / "password-resets.json").read_text(encoding="utf-8"))
        with self.assertRaises(pwreset.Refused) as e:
            pwreset.decide(raw["requests"][0]["id"], True, "boss")
        self.assertEqual(e.exception.code, 404)

    def test_a_new_request_replaces_the_old_one(self):
        old = pwreset.request("lis")["secret"]
        new = pwreset.request("LIS")["secret"]
        self.assertEqual(pwreset.status(old)["state"], "none")
        self.assertEqual(pwreset.status(new)["state"], "waiting")
        self.assertEqual(len(pwreset.pending()), 1)
        self.assertIn("replaces their earlier request", self.w.notes[-1][1])

    def test_limits_count_decoys_too(self):
        for _ in range(3):
            pwreset.request("ghost", addr="a")
        with self.assertRaises(pwreset.Refused) as e:
            pwreset.request("ghost", addr="b")
        self.assertEqual(e.exception.code, 429)
        for i in range(7):
            pwreset.request("name%d" % i, addr="a")
        with self.assertRaises(pwreset.Refused):
            pwreset.request("lis", addr="a")                                    # 10 from one address in a day
        self.w.t += 86401
        pwreset.request("lis", addr="a")                                        # a day later it works again

    def test_expiry_and_one_reminder(self):
        s = pwreset.request("lis")["secret"]
        self.w.t += 3600
        self.assertEqual(pwreset.remind(), 0)
        self.w.t += 86400
        self.assertEqual(pwreset.remind(), 1)
        self.assertEqual(pwreset.remind(), 0)                                    # once only
        self.assertEqual(self.w.notes[-1][0], "Password reset still waiting")
        self.w.t += 7 * 86400
        self.assertEqual(pwreset.status(s)["state"], "expired")
        s2 = pwreset.request("lis")["secret"]
        pwreset.decide(pwreset.pending()[0]["id"], True, "boss")
        self.w.t += 86401
        self.assertEqual(pwreset.status(s2)["state"], "expired")                 # 24 hours to use an approval
        with self.assertRaises(pwreset.Refused):
            pwreset.complete(s2, "a brand new password")

    def test_cancel(self):
        s = pwreset.request("lis")["secret"]
        self.assertTrue(pwreset.cancel(s))
        self.assertEqual(pwreset.pending(), [])
        self.assertFalse(pwreset.cancel("nope"))


class DeviceTest(unittest.TestCase):
    def test_device_and_network(self):
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
        self.assertEqual(forgot.device(ua), "Firefox on Windows")
        self.assertEqual(forgot.device("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit Version/18.0 Mobile Safari/604.1"),
                         "Safari on iPhone or iPad")
        self.assertEqual(forgot.device(""), "a browser")
        self.assertEqual(forgot.net_kind("100.101.2.3", {}), "tailnet")
        self.assertEqual(forgot.net_kind("192.168.1.5", {}), "home")
        self.assertEqual(forgot.net_kind("8.8.8.8", {}), "internet")
        self.assertEqual(forgot.net_kind("127.0.0.1", {"Tailscale-Funnel-Request": "?1"}), "internet")


class EndToEndTest(TS.ServerTest):
    """The real listener page talking to the real dashboard over the local channel."""

    def setUp(self):
        super().setUp()
        import server as dash
        self.dash_mod = dash
        self.w = World()
        (self.tmp / "proxy.token").write_text("T" * 43, encoding="ascii")
        self._q = [mock.patch.object(dash, "PROXY_TOKEN", self.tmp / "proxy.token"),
                   mock.patch.object(adminproxy, "TOKEN_FILE", self.tmp / "proxy.token"),
                   mock.patch.object(pwreset, "STORE", self.tmp / "password-resets.json"),
                   mock.patch.dict(pwreset.HOOKS, self.w.hooks())]
        for p in self._q:
            p.start()
        dash._ptok.update(mt=None, v=None)
        self.dash = ThreadingHTTPServer(("127.0.0.1", 0), dash.Handler)
        threading.Thread(target=self.dash.serve_forever, daemon=True).start()
        self.set_cfg(admin_web={"enabled": True, "dashboard_port": self.dash.server_address[1]})

    def tearDown(self):
        self.dash.shutdown(); self.dash.server_close()
        for p in self._q:
            p.stop()
        super().tearDown()

    def dash_post(self, path, body, headers):
        c = http.client.HTTPConnection("127.0.0.1", self.dash.server_address[1], timeout=10)
        h = dict({"Host": "127.0.0.1:%d" % self.dash.server_address[1], "Content-Type": "application/json"}, **headers)
        c.request("POST", path, body=json.dumps(body), headers=h)
        r = c.getresponse(); d = r.read(); c.close()
        return r.status, d

    def test_whole_flow(self):
        ck_old, _ = self.login()                                                # signed in somewhere else
        st, d, set_ck = self.call("POST", "/api/forgot", {"username": "lis"})
        self.assertEqual(st, 200, d)
        self.assertIn("HttpOnly", set_ck); self.assertIn("SameSite=Strict", set_ck)
        reset_ck = set_ck.split(";")[0]
        self.assertTrue(reset_ck.startswith(forgot.COOKIE + "="))
        self.assertEqual(self.call("GET", "/api/forgot", cookie=reset_ck)[1]["state"], "waiting")
        self.assertEqual(self.call("POST", "/api/forgot/set", {"new": "a brand new password"}, cookie=reset_ck)[0], 403)
        pwreset.decide(pwreset.pending()[0]["id"], True, "boss")
        st, d, _ = self.call("GET", "/api/forgot", cookie=reset_ck)
        self.assertEqual((d["state"], d["login"], d["min_length"]), ("approved", "lis", 12))
        st, d, set_ck = self.call("POST", "/api/forgot/set", {"new": "a brand new password", "confirm": "a brand new password"},
                                  cookie=reset_ck)
        self.assertEqual(st, 200, d)
        self.assertIn("Max-Age=0", set_ck)                                      # the reset cookie is cleared
        self.assertEqual(self.w.passwords, {"nd-user": "a brand new password"})
        self.assertNotIn("a brand new password", json.dumps(d))
        self.assertEqual(self.call("GET", "/api/me", cookie=ck_old)[0], 401)     # every session of that login ended

    def test_unknown_name_gets_the_same_answer(self):
        a = self.call("POST", "/api/forgot", {"username": "lis"})
        b = self.call("POST", "/api/forgot", {"username": "nobody"})
        self.assertEqual((a[0], a[1]["state"]), (b[0], b[1]["state"]))
        self.assertEqual(set(a[1]), set(b[1]))

    def test_needs_header_and_switch(self):
        self.assertEqual(self.call("POST", "/api/forgot", {"username": "lis"}, header=False)[0], 403)
        self.set_cfg(listener_dashboard={"forgot_password": False})
        self.assertEqual(self.call("GET", "/api/forgot")[1], {"enabled": False, "state": "none"})
        self.assertEqual(self.call("POST", "/api/forgot", {"username": "lis"})[0], 403)
        self.assertEqual(pwreset.pending(), [])

    def test_signing_in_cancels_this_devices_request(self):
        reset_ck = self.call("POST", "/api/forgot", {"username": "lis"})[2].split(";")[0]
        st, _, _ = self.call("POST", "/api/login", {"username": "lis", "password": "pw"}, cookie=reset_ck)
        self.assertEqual(st, 200)
        self.assertEqual(pwreset.pending(), [])
        self.assertEqual(self.call("GET", "/api/forgot", cookie=reset_ck)[1]["state"], "cancelled")

    def test_dashboard_internal_routes_need_the_token_and_no_proxy(self):
        body = {"login": "lis"}
        self.assertEqual(self.dash_post("/internal/pwreset/request", body, {})[0], 403)
        self.assertEqual(self.dash_post("/internal/pwreset/request", body, {"X-Sonomill-Internal": "wrong"})[0], 403)
        # the Admin tab's proxy marks its requests with X-Sonomill-Proxy: those never reach the reset routes
        both = {"X-Sonomill-Internal": "T" * 43, "X-Sonomill-Proxy": "T" * 43}
        self.assertEqual(self.dash_post("/internal/pwreset/request", body, both)[0], 403)
        self.assertEqual(pwreset.pending(), [])
        st, d = self.dash_post("/internal/pwreset/request", body, {"X-Sonomill-Internal": "T" * 43})
        self.assertEqual(st, 200)

    def test_admin_proxy_never_forwards_internal(self):
        handler = mock.Mock()
        handler.prefix_used, handler.path = "", "/admin/internal/pwreset/request"
        adminproxy.forward(handler, "POST", "/internal/pwreset/request", {"username": "boss"}, body=b"{}")
        self.assertEqual(handler._send_raw.call_args[0][0], 404)


class ListenersPanelTest(StoreBase):
    def test_approve_asks_first_and_deny_does_not(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("listeners_panel_t", ROOT / "dashboard" / "panels" / "listeners.py")
        L = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(L)
        pwreset.request("lis", "Chrome on Android", "internet")
        rid = pwreset.pending()[0]["id"]
        ctx = mock.Mock(user="boss")
        ctx.need_confirm.side_effect = lambda body, sentence: (_ for _ in ()).throw(RuntimeError(sentence)) \
            if body.get("confirmed") is not True else None
        with self.assertRaises(RuntimeError) as e:
            L.act("reset_decide", {"id": rid, "approve": True}, ctx)
        self.assertIn("Lena (lis)", str(e.exception)); self.assertIn("Chrome on Android", str(e.exception))
        code, d = L.act("reset_decide", {"id": rid, "approve": True, "confirmed": True}, ctx)
        self.assertEqual((code, pwreset.pending()[0]["state"]), (200, "approved"))
        code, d = L.act("reset_decide", {"id": rid, "approve": False}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual(pwreset.pending(), [])
        self.assertEqual(L.act("reset_decide", {"id": rid, "approve": True, "confirmed": True}, ctx)[0], 400)


# EndToEndTest borrows ServerTest's fake server; it should not run ServerTest's own tests a second time
for _name in dir(TS.ServerTest):
    if _name.startswith("test_") and _name not in EndToEndTest.__dict__:
        setattr(EndToEndTest, _name, None)


if __name__ == "__main__":
    unittest.main()

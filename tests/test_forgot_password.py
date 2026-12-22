r"""Forgot password (14 Dec 2026, roadmap item 27; spec docs/designs/forgot-password-27.md).

Covers the request store (dashboard/resetreq.py): expiry, single use, decoys, rate limits, superseding, the other device's
answer, and that nothing secret is kept. The routes are covered further down.
    python -m unittest tests.test_forgot_password -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))
import resetreq as R  # noqa: E402

T0 = 1_800_000_000.0
DAY = 86400


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        R.PATH = Path(self.dir.name) / "password-resets.json"
        self.addCleanup(setattr, R, "PATH", None)

    def req(self, login="lena", nd_id="nd-lena", secret="s1", net="1.2.3.4", now=T0, decoy=False):  # now=None: the real clock
        return R.make(login, nd_id, R.device_hash(secret), net, {"browser": "Firefox"}, decoy=decoy, now=now)[0]


class Requests(StoreCase):
    def test_waiting_then_approved_then_done_once(self):
        r = self.req()
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + 5)[0]["state"], "waiting")
        R.approve(r["id"], "boss", now=T0 + 60)
        st = R.status(R.device_hash("s1"), now=T0 + 70)[0]
        self.assertEqual(st["state"], "approved")
        self.assertEqual(st["until"], T0 + 60 + R.FINISH_S)
        c = R.claim(R.device_hash("s1"), now=T0 + 80)[0]
        self.assertEqual(c["nd_id"], "nd-lena")
        R.done(c["id"], now=T0 + 81)
        with self.assertRaises(R.ResetError) as e:                 # single use
            R.claim(R.device_hash("s1"), now=T0 + 90)
        self.assertEqual(e.exception.code, "not_found")
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + 90)[0]["state"], "none")

    def test_another_device_cannot_finish(self):
        r = self.req()
        R.approve(r["id"], "boss", now=T0 + 1)
        with self.assertRaises(R.ResetError):
            R.claim(R.device_hash("other"), now=T0 + 2)

    def test_claim_needs_approval(self):
        self.req()
        with self.assertRaises(R.ResetError) as e:
            R.claim(R.device_hash("s1"), now=T0 + 2)
        self.assertEqual(e.exception.code, "not_approved")

    def test_two_finishes_at_once_only_one_wins(self):
        r = self.req()
        R.approve(r["id"], "boss", now=T0 + 1)
        R.claim(R.device_hash("s1"), now=T0 + 2)
        with self.assertRaises(R.ResetError):
            R.claim(R.device_hash("s1"), now=T0 + 3)

    def test_failed_write_can_be_tried_again(self):
        r = self.req()
        R.approve(r["id"], "boss", now=T0 + 1)
        c = R.claim(R.device_hash("s1"), now=T0 + 2)[0]
        R.release(c["id"], now=T0 + 3)
        self.assertEqual(R.claim(R.device_hash("s1"), now=T0 + 4)[0]["id"], r["id"])


class Expiry(StoreCase):
    def test_waiting_expires_after_seven_days(self):
        self.req()
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + R.WAIT_S - 1)[0]["state"], "waiting")
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + R.WAIT_S + 1)[0]["state"], "expired")

    def test_approval_lasts_24_hours(self):
        r = self.req()
        R.approve(r["id"], "boss", now=T0 + 100)
        with self.assertRaises(R.ResetError) as e:
            R.claim(R.device_hash("s1"), now=T0 + 100 + R.FINISH_S + 1)
        self.assertEqual(e.exception.code, "expired")

    def test_one_reminder_after_a_day(self):
        self.req()
        self.assertEqual(R.sweep(now=T0 + DAY - 1), [])
        rem = R.sweep(now=T0 + DAY + 1)
        self.assertEqual([x["login"] for x in rem], ["lena"])
        self.assertEqual(R.sweep(now=T0 + DAY + 2), [])

    def test_records_are_dropped_after_eight_days(self):
        self.req()
        R.sweep(now=T0 + R.KEEP_S + 1)
        self.assertEqual(json.loads(R.PATH.read_text())["requests"], [])


class Decoys(StoreCase):
    def test_decoy_looks_the_same_and_never_approves(self):
        real = self.req("lena", "nd-lena", "a")
        fake = self.req("nobody", None, "b", net="5.6.7.8")
        self.assertEqual(set(real), set(fake))
        self.assertEqual(R.status(R.device_hash("b"), now=T0 + 1)[0], {"state": "waiting"})
        with self.assertRaises(R.ResetError):
            R.approve(fake["id"], "boss", now=T0 + 2)
        with self.assertRaises(R.ResetError):
            R.claim(R.device_hash("b"), now=T0 + 3)
        self.assertEqual([p["login"] for p in R.pending(now=T0 + 4)[0]], ["lena"])

    def test_decoys_get_no_reminder(self):
        self.req("nobody", None, "b")
        self.assertEqual(R.sweep(now=T0 + DAY + 5), [])

    def test_admin_names_are_decoys(self):
        r = self.req("boss", "nd-boss", "c", decoy=True)
        self.assertIsNone(r["nd_id"])
        with self.assertRaises(R.ResetError):
            R.approve(r["id"], "boss", now=T0 + 1)


class Limits(StoreCase):
    def test_three_a_day_per_login(self):
        for i in range(R.PER_LOGIN_DAY):
            self.req(secret="s%d" % i, net="n%d" % i, now=T0 + i)
        with self.assertRaises(R.ResetError) as e:
            self.req(secret="x", net="other", now=T0 + 10)
        self.assertEqual(e.exception.code, "limited")
        self.req(secret="y", net="other", now=T0 + DAY + 10)       # the next day it works again

    def test_ten_a_day_per_network_decoys_included(self):
        for i in range(R.PER_NET_DAY):
            self.req(login="name%d" % i, nd_id=None, secret="s%d" % i, now=T0 + i)
        with self.assertRaises(R.ResetError):
            self.req(login="lena", secret="z", now=T0 + 20)

    def test_a_new_request_supersedes_the_old_one(self):
        old = self.req(secret="a")
        R.approve(old["id"], "boss", now=T0 + 1)
        self.req(secret="b", net="n2", now=T0 + 2)
        self.assertEqual(R.status(R.device_hash("a"), now=T0 + 3)[0]["state"], "superseded")
        with self.assertRaises(R.ResetError):
            R.claim(R.device_hash("a"), now=T0 + 4)


class OtherDevice(StoreCase):
    def test_no_denies_at_once(self):
        r = self.req()
        R.answer(r["id"], "nd-lena", False, now=T0 + 1)
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + 2)[0]["state"], "denied")

    def test_yes_never_approves(self):
        r = self.req()
        out = R.answer(r["id"], "nd-lena", True, now=T0 + 1)[0]
        self.assertEqual(out["other_device"]["answer"], "yes")
        self.assertEqual(R.status(R.device_hash("s1"), now=T0 + 2)[0]["state"], "waiting")
        with self.assertRaises(R.ResetError):
            R.claim(R.device_hash("s1"), now=T0 + 3)

    def test_only_the_same_account_can_answer(self):
        r = self.req()
        with self.assertRaises(R.ResetError):
            R.answer(r["id"], "nd-someone-else", False, now=T0 + 1)
        self.assertEqual([p["id"] for p in R.pending_for("nd-lena", now=T0 + 2)[0]], [r["id"]])
        self.assertEqual(R.pending_for("nd-someone-else", now=T0 + 2)[0], [])


class NothingSecretKept(StoreCase):
    def test_file_holds_hashes_only(self):
        self.req(secret="THE-DEVICE-SECRET", net="203.0.113.9")
        raw = R.PATH.read_text()
        self.assertNotIn("THE-DEVICE-SECRET", raw)
        self.assertNotIn("203.0.113.9", raw)

    def test_public_view_has_no_hashes(self):
        r = self.req()
        self.assertNotIn("device_hash", r)
        self.assertNotIn("net", r)


if __name__ == "__main__":
    unittest.main()


# ----------------------------------------------------------------------------------------- the routes, end to end
import http.client  # noqa: E402
import threading  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402
from unittest import mock  # noqa: E402

ACCOUNTS = [{"id": "nd-lena", "userName": "lena", "isAdmin": False},
            {"id": "nd-boss", "userName": "boss", "isAdmin": True}]


class FakeApi:
    def users(self):
        return [dict(a) for a in ACCOUNTS]


class FakeAdmin:
    """Stands in for users-admin.py: records password writes and backups."""
    MIN_PASSWORD = 12

    def __init__(self):
        self.writes, self.backups, self.fail = [], [], None

    def account_preflight(self, login=None):
        return [], FakeApi()

    def blocking(self, rows):
        return []

    def backup_ndb(self, tag):
        self.backups.append(tag)
        return "/tmp/x.db"

    def set_password(self, api, nd, password, min_len=12):
        if self.fail:
            raise self.fail
        if len(password) < min_len:
            raise SystemExit("too short")
        self.writes.append((nd, password, min_len))


class Flow(unittest.TestCase):
    """The listener page (sonoweb) talks to a real dashboard server through adminproxy.call; Navidrome is faked."""

    def setUp(self):
        import server as dash
        dash.LOG = dash.Path(dash.os.devnull)   # not the real dashboard.log of the folder the tests run in
        import resetapi
        from sonoweb import adminproxy, server as web, settings as S
        self.dash, self.web, self.api, self.S = dash, web, resetapi, S
        self.tmpd = tempfile.TemporaryDirectory()
        tmp = Path(self.tmpd.name)
        (tmp / "proxy.token").write_text("T" * 43, encoding="ascii")
        R.PATH = tmp / "password-resets.json"
        self.alerts, self.admin = [], FakeAdmin()
        resetapi.ADMIN, resetapi.ALERT = self.admin, lambda t, x: self.alerts.append(x)
        self.dsrv = ThreadingHTTPServer(("127.0.0.1", 0), dash.Handler)
        threading.Thread(target=self.dsrv.serve_forever, daemon=True).start()
        dport = self.dsrv.server_address[1]
        admin_cfg = dict(S.admin(), dashboard_port=dport)
        dash_cfg = dict(S.dash(), password_reset=True, password_min_length=8)
        self._m = [mock.patch.object(dash, "PROXY_TOKEN", tmp / "proxy.token"),
                   mock.patch.object(adminproxy, "token", return_value="T" * 43),
                   mock.patch.object(S, "admin", return_value=admin_cfg),
                   mock.patch.object(S, "dash", side_effect=lambda refresh=False: dict(dash_cfg)),
                   mock.patch.object(web, "service_login", return_value="svc")]
        for m in self._m:
            m.start()
        dash._ptok.update(mt=None, v=None)
        self.dash_cfg = dash_cfg
        web.SESSIONS.clear(); web.FAILS.clear()
        self.wsrv = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=self.wsrv.serve_forever, daemon=True).start()
        self.port = self.wsrv.server_address[1]

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.wsrv.shutdown(); self.wsrv.server_close()
        self.dsrv.shutdown(); self.dsrv.server_close()
        self.api.ADMIN = self.api.ALERT = None
        R.PATH = None
        self.tmpd.cleanup()

    def call(self, method, path, body=None, cookie=None, port=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=10)
        h = {"Content-Type": "application/json", "X-Sonomill": "1"}
        if cookie:
            h["Cookie"] = cookie
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            d = json.loads(raw)
        except ValueError:
            d = {}
        return r.status, d, r.getheader("Set-Cookie") or ""

    def ask(self, name):
        st, d, ck = self.call("POST", "/api/reset/request", {"username": name})
        self.assertEqual(st, 200, d)
        self.assertIn("HttpOnly", ck); self.assertIn("SameSite=Strict", ck)
        return d, ck.split(";")[0]

    def approve_waiting(self):
        rid = R.pending()[0][0]["id"]
        R.approve(rid, "boss")
        return rid

    def test_full_reset(self):
        d, ck = self.ask("lena")
        self.assertEqual(self.call("GET", "/api/reset/status", cookie=ck)[1]["state"], "waiting")
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=ck)[0], 409)
        self.assertTrue(any("lena asked to reset" in a for a in self.alerts))
        self.approve_waiting()
        st = self.call("GET", "/api/reset/status", cookie=ck)[1]
        self.assertEqual(st["state"], "approved"); self.assertIn("until", st)
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "nope"}, cookie=ck)[0], 400)
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "short", "confirm": "short"}, cookie=ck)[0], 400)
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "lena", "confirm": "lena"}, cookie=ck)[0], 400)
        self.web.SESSIONS["x"] = {"user": {"id": "nd-lena"}, "t": 0}
        st, out, clear = self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=ck)
        self.assertEqual(st, 200, out)
        self.assertIn("Max-Age=0", clear)
        self.assertEqual(self.admin.writes, [("nd-lena", "newpass99", 8)])
        self.assertEqual(self.admin.backups, ["reset-lena"])
        self.assertNotIn("x", self.web.SESSIONS)                  # every session of that login ended
        # single use
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "other999", "confirm": "other999"}, cookie=ck)[0], 409)
        self.assertEqual(len(self.admin.writes), 1)

    def test_same_answer_for_every_name(self):
        answers = [self.ask(n)[0] for n in ("lena", "nobody-here", "boss", "svc")]
        self.assertTrue(all(a == answers[0] for a in answers), answers)
        self.assertNotIn("id", answers[0])
        self.assertEqual([p["login"] for p in R.pending()[0]], ["lena"])      # decoys never reach the admin card
        self.assertTrue(any("admin account" in a for a in self.alerts))        # boss: a note, never an approve button

    def test_another_browser_cannot_finish(self):
        _, ck = self.ask("lena")
        self.approve_waiting()
        other = "sonomill_reset=" + "A" * 43
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=other)[0], 409)
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"})[0], 409)
        self.assertEqual(self.admin.writes, [])

    def test_failed_write_can_be_retried(self):
        _, ck = self.ask("lena")
        self.approve_waiting()
        self.admin.fail = OSError("navidrome down")
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=ck)[0], 503)
        self.admin.fail = None
        self.assertEqual(self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=ck)[0], 200)

    def test_requests_count_on_the_sign_in_limit(self):
        lim = self.S.web()["login_fails_per_10min"]
        for i in range(lim):
            self.call("POST", "/api/reset/request", {"username": "name%d" % i})
        self.assertEqual(self.call("POST", "/api/reset/request", {"username": "lena"})[0], 429)

    def test_switched_off(self):
        self.dash_cfg["password_reset"] = False
        self.assertEqual(self.call("POST", "/api/reset/request", {"username": "lena"})[0], 403)
        self.assertEqual(self.call("GET", "/api/reset/status")[1], {"enabled": False, "state": "none"})

    def test_was_it_you(self):
        self.ask("lena")
        self.web.SESSIONS.clear()
        sid = self.web.new_session({"id": "nd-lena", "username": "lena", "is_admin": False})
        ck = "sonomill_sid=" + sid
        with mock.patch.object(self.web, "uid_for", return_value="u7"):
            rows = self.call("GET", "/api/me/reset", cookie=ck)[1]["requests"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(self.call("POST", "/api/me/reset/answer", {"id": rows[0]["id"], "mine": True}, cookie=ck)[0], 200)
            self.assertEqual(R.pending()[0][0]["other_device"]["answer"], "yes")       # still waiting for an admin
            self.assertEqual(self.call("POST", "/api/me/reset/answer", {"id": rows[0]["id"], "mine": False}, cookie=ck)[0], 200)
        self.assertEqual(R.pending()[0], [])
        self.assertEqual(self.call("GET", "/api/me/reset")[0], 401)

    def test_dashboard_routes_are_listener_page_only(self):
        dport = self.dsrv.server_address[1]
        host = {"Host": "127.0.0.1:%d" % dport}
        body = {"login": "lena", "device_hash": "a" * 64}
        # no proxy token: the owner-device gate refuses or the route hides; proxied but no reset header: 404
        st = self.call("POST", "/api/reset/request", body, port=dport, headers=dict(host, **{"X-Sonomill-Proxy": "T" * 43}))[0]
        self.assertEqual(st, 404)
        st = self.call("POST", "/api/reset/request", body, port=dport, headers=dict(host, **{"X-Sonomill-Reset": "1"}))[0]
        self.assertIn(st, (403, 404))
        st = self.call("POST", "/api/reset/request", body, port=dport,
                       headers=dict(host, **{"X-Sonomill-Proxy": "wrong", "X-Sonomill-Reset": "1"}))[0]
        self.assertEqual(st, 403)
        self.assertEqual(R.pending()[0], [])

    def test_admin_tab_proxy_never_carries_the_reset_header(self):
        from sonoweb import adminproxy
        self.assertNotIn(adminproxy.RESET_HEADER, adminproxy.PASS_REQ)

    def test_nothing_secret_in_logs(self):
        lines = []
        with mock.patch.object(self.web, "log", side_effect=lines.append):
            _, ck = self.ask("lena")
            self.approve_waiting()
            self.call("POST", "/api/reset/finish", {"new": "newpass99", "confirm": "newpass99"}, cookie=ck)
        blob = "\n".join(lines) + "\n".join(self.alerts)
        self.assertNotIn("newpass99", blob)
        self.assertNotIn(ck.split("=", 1)[1], blob)
        self.assertNotIn("lena", "\n".join(l for l in lines if "requested" in l))


class Panel(StoreCase):
    def test_approve_and_deny_ask_first(self):
        import resetapi
        sys.path.insert(0, str(ROOT / "dashboard" / "panels"))
        import listeners
        resetapi.ALERT = lambda t, x: None
        self.addCleanup(setattr, resetapi, "ALERT", None)
        r = self.req(now=None)

        class Ctx:
            user, logs = "boss", []

            def need_confirm(self, body, s):
                if not body.get("confirmed"):
                    raise RuntimeError(s)

            def log(self, m):
                self.logs.append(m)
        with self.assertRaises(RuntimeError) as e:
            listeners.act("reset_approve", {"id": r["id"]}, Ctx())
        self.assertIn("Approve the password reset for lena", str(e.exception))
        self.assertEqual(listeners.act("reset_approve", {"id": r["id"], "confirmed": True}, Ctx())[0], 200)
        self.assertEqual(listeners.act("reset_deny", {"id": r["id"], "confirmed": True}, Ctx())[0], 400)   # no longer waiting


    def test_waiting_request_is_a_dashboard_alert(self):
        """18 Dec 2026: a waiting request shows on the bell even with no phone alerts set up; decoys and answered ones don't."""
        import resetapi
        sys.path.insert(0, str(ROOT / "dashboard" / "panels"))
        import listeners
        resetapi.ALERT = lambda t, x: None
        self.addCleanup(setattr, resetapi, "ALERT", None)
        r = self.req(now=None)
        R.make("nobody", None, R.device_hash("d2"), "n2", decoy=True)
        al = listeners.reset_alerts(resetapi.admin_rows())
        self.assertEqual([a["key"] for a in al], ["password-reset:%s" % r["id"]])
        self.assertEqual((al[0]["level"], al[0]["link"]), ("warn", "#/listeners/people"))
        self.assertIn("lena asked to reset their password", al[0]["text"])
        R.deny(r["id"], "boss")
        self.assertEqual(listeners.reset_alerts(resetapi.admin_rows()), [])


class SameHash(unittest.TestCase):
    def test_listener_page_and_dashboard_agree(self):
        from sonoweb import resetweb
        self.assertEqual(resetweb.device_hash("abc"), R.device_hash("abc"))

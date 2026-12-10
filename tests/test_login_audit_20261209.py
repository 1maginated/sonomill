r"""Login page security audit (9 Dec 2026, /mnt/project-files/reports/login-security-audit-2026-12-09.md).

LOGIN-01  saved sign-ins held each listener's Subsonic salt + token in plain text; now sealed with a key from the cookie
LOGIN-02  the sign-in limiter counted IPv6 clients per address; now per /64
LOGIN-03  the owner's session skipped the admin re-check, so a password change never ended a stolen owner session
LOGIN-04  sign-out cookie lost Secure; a new sign-in left the browser's previous session alive on the server
LOGIN-05  no HSTS over HTTPS; CSP gained base-uri, form-action and object-src
LOGIN-06  admin sessions read back from disk are re-checked with Navidrome before their first admin request
LOGIN-08  the direct page's /api/ping CORS answered any *.ts.net origin; now only this server's own name
Plus regression proofs for what held: the Funnel / tailnet check against spoofed headers, the POST header guard, the
generic sign-in error, static backups.
    python -m unittest tests.test_login_audit_20261209 -v
"""
import http.client, json, os, shutil, sys, tempfile, threading, time, unittest
from email.message import Message
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from sonoweb import ndclient, server as SW  # noqa: E402
from test_sonoweb import Temp  # noqa: E402

USER = {"id": "nd1", "username": "ana", "name": "Ana", "is_admin": False, "salt": "abc123", "token": "0123456789abcdef0123456789abcdef"}


def H(**kv):
    m = Message()
    for k, v in kv.items():
        m[k.replace("_", "-")] = v
    return m


# ------------------------------------------------------------------------------------------------ LOGIN-01
class SealedSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-login-"))
        self._saved = (SW.SESSION_FILE, dict(SW.SESSIONS))
        SW.SESSIONS.clear()
        SW.SESSION_FILE = self.tmp / "sonoweb-sessions.json"
        self._uid = mock.patch.object(SW, "uid_for", return_value="u2")
        self._uid.start()

    def tearDown(self):
        self._uid.stop()
        SW.SESSION_FILE = self._saved[0]
        SW.SESSIONS.clear()
        SW.SESSIONS.update(self._saved[1])
        shutil.rmtree(self.tmp, ignore_errors=True)

    def restart(self):
        SW.SESSIONS.clear()
        SW.load_sessions()

    def test_file_never_holds_the_subsonic_pair(self):
        SW.new_session(USER)
        text = SW.SESSION_FILE.read_text(encoding="utf-8")
        self.assertNotIn(USER["token"], text)
        self.assertNotIn(USER["salt"], text)
        for v in json.loads(text)["sessions"].values():
            self.assertNotIn("token", v["user"])
            self.assertNotIn("salt", v["user"])

    def test_the_cookie_opens_it_after_a_restart(self):
        sid = SW.new_session(USER)
        self.restart()
        s = SW.get_session(sid)
        self.assertIsNotNone(s)
        self.assertEqual((s["user"]["salt"], s["user"]["token"]), (USER["salt"], USER["token"]))
        self.assertEqual(s["user"]["uid"], "u2")

    def test_a_tampered_seal_signs_out(self):
        sid = SW.new_session(USER)
        data = json.loads(SW.SESSION_FILE.read_text(encoding="utf-8"))
        for v in data["sessions"].values():
            blob = v["sealed"]
            v["sealed"] = blob[:30] + ("A" if blob[30] != "A" else "B") + blob[31:]
        SW.SESSION_FILE.write_text(json.dumps(data), encoding="utf-8")
        self.restart()
        self.assertIsNone(SW.get_session(sid))
        self.assertEqual(SW.SESSIONS, {})

    def test_a_seal_opens_only_with_its_own_cookie(self):
        blob = SW.seal("cookie-a", {"token": "x"})
        self.assertEqual(SW.unseal("cookie-a", blob), {"token": "x"})
        self.assertIsNone(SW.unseal("cookie-b", blob))
        self.assertIsNone(SW.unseal("cookie-a", "not base64 !!"))
        self.assertNotEqual(SW.seal("cookie-a", {"token": "x"}), blob)       # fresh nonce every time

    def test_an_old_plain_text_file_is_dropped(self):
        key = SW._key("old-cookie")
        SW.SESSION_FILE.write_text(json.dumps({"v": 1, "sessions": {key: {"user": USER, "t": time.time()}}}), encoding="utf-8")
        self.restart()
        self.assertIsNone(SW.get_session("old-cookie"))
        self.assertNotIn(USER["token"], SW.SESSION_FILE.read_text(encoding="utf-8"))

    def test_an_admin_session_read_from_disk_is_checked_at_once(self):
        sid = SW.new_session(dict(USER, is_admin=True))
        self.restart()
        s = SW.get_session(sid)

        class Sub:
            def __init__(self, u):
                pass

            def call(self, view, **kw):
                raise ndclient.NDError("Wrong username or password", 40)
        with mock.patch.object(SW.ndclient, "Subsonic", Sub):
            self.assertFalse(SW.still_admin(s))

    def test_sessions_in_memory_keep_working(self):
        sid = SW.new_session(USER)
        self.assertEqual(SW.get_session(sid)["user"]["token"], USER["token"])


# ------------------------------------------------------------------------------------------------ LOGIN-02
class LimiterKeys(unittest.TestCase):
    def test_ipv6_counts_per_64(self):
        self.assertEqual(SW.limit_key("2001:db8:1:2::1"), SW.limit_key("2001:db8:1:2:ffff:1:2:3"))
        self.assertNotEqual(SW.limit_key("2001:db8:1:2::1"), SW.limit_key("2001:db8:1:3::1"))

    def test_ipv4_counts_per_address(self):
        self.assertEqual(SW.limit_key("198.51.100.7"), "198.51.100.7")
        self.assertEqual(SW.limit_key("::ffff:198.51.100.7"), "198.51.100.7")
        self.assertNotEqual(SW.limit_key("198.51.100.7"), SW.limit_key("198.51.100.8"))

    def test_rotating_ipv6_addresses_hit_the_limit(self):
        SW.FAILS.clear()
        with mock.patch.object(SW.S, "web", return_value=dict(SW.S.WEB_DEFAULTS, login_fails_per_10min=3)):
            for i in range(3):
                self.assertTrue(SW.fail_ok("2001:db8:5:6::%x" % (i + 1)))
                SW.fail_add("2001:db8:5:6::%x" % (i + 1))
            self.assertFalse(SW.fail_ok("2001:db8:5:6::abcd"))
            self.assertTrue(SW.fail_ok("2001:db8:5:7::1"))
        SW.FAILS.clear()


# ------------------------------------------------------------------------------------------------ LOGIN-03
class OwnerRecheck(unittest.TestCase):
    def sess(self, age):
        return {"user": {"username": "o", "uid": "u1", "is_admin": False, "salt": "s", "token": "t"}, "t": time.time() - age}

    def sub(self, error=None):
        class Sub:
            calls = []

            def __init__(self, u):
                pass

            def call(self, view, **kw):
                Sub.calls.append(view)
                if error is not None:
                    raise error
                return {}
        return Sub

    def test_changed_password_ends_the_owner_session(self):
        s = self.sess(3600)
        with mock.patch.object(SW.ndclient, "Subsonic", self.sub(ndclient.NDError("Wrong username or password", 40))):
            self.assertFalse(SW.still_admin(s))
            self.assertFalse(SW.still_admin(s))                 # and stays ended
        self.assertTrue(s.get("revoked"))

    def test_owner_keeps_access_while_navidrome_is_down(self):
        s = self.sess(3600)
        with mock.patch.object(SW.ndclient, "Subsonic", self.sub(ndclient.NDError("navidrome unreachable: URLError"))):
            self.assertTrue(SW.still_admin(s))

    def test_owner_checked_with_ping_only_after_the_interval(self):
        fresh, Sub = self.sess(5), self.sub()
        with mock.patch.object(SW.ndclient, "Subsonic", Sub):
            self.assertTrue(SW.still_admin(fresh))
            self.assertEqual(Sub.calls, [])
            self.assertTrue(SW.still_admin(self.sess(3600)))
            self.assertEqual(Sub.calls, ["ping.view"])

    def test_revoked_session_is_signed_out(self):
        saved = dict(SW.SESSIONS)
        try:
            sid = SW.new_session(dict(USER, id="nd-owner"))
            SW.get_session(sid)["revoked"] = True
            self.assertIsNone(SW.get_session(sid))
        finally:
            SW.SESSIONS.clear(); SW.SESSIONS.update(saved)


# ------------------------------------------------------------------------------------------------ Funnel / tailnet check
TS = "desktop-x.tail1.ts.net"
TAIL = {"access": "tailnet", "allow_ranges": []}


class FunnelCannotPassAsTailnet(unittest.TestCase):
    """What Tailscale Serve sends (ipn/ipnlocal/serve.go): it deletes client copies of Tailscale-User-* and
    Tailscale-Funnel-Request, sets X-Forwarded-For to the real client and Tailscale-Funnel-Request: ?1 on Funnel traffic."""

    def test_funnel_visitor_refused(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, X_Forwarded_For="203.0.113.9",
                                                                Tailscale_Funnel_Request="?1")))

    def test_funnel_visitor_on_an_old_tailscale_without_the_funnel_header_is_refused(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, X_Forwarded_For="203.0.113.9")))

    def test_forged_tailnet_address_in_x_forwarded_for_refused(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, X_Forwarded_For="100.100.100.100",
                                                                Tailscale_Funnel_Request="?1")))

    def test_forged_host_localhost_over_funnel_refused(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host="localhost", X_Forwarded_For="203.0.113.9")))

    def test_tailnet_device_through_serve_allowed(self):
        self.assertTrue(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, X_Forwarded_For="100.70.1.2",
                                                               Tailscale_User_Login="owner@example.com")))


# ------------------------------------------------------------------------------------------------ the served page
class ServedLogin(Temp):
    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        SW._NETS.update(key=None, nets=())
        SW.SESSIONS.clear(); SW.FAILS.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), SW.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_address[1]

        def fake_login(u, p, base=None, timeout=15):
            if p != "pw":
                raise ndclient.NDError("wrong", 401)
            return {"id": "nd-" + u, "username": u, "name": u, "is_admin": False, "salt": "s", "token": "t"}
        self._m = [mock.patch.object(ndclient, "login", side_effect=fake_login),
                   mock.patch.object(SW, "uid_for", return_value=None),
                   mock.patch.object(SW, "service_login", return_value="")]
        for m in self._m:
            m.start()

    def tearDown(self):
        for m in self._m:
            m.stop()
        self.httpd.shutdown(); self.httpd.server_close()
        SW.SESSIONS.clear(); SW.FAILS.clear()
        super().tearDown()

    def call(self, method, path, headers=None, body=None, guard=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict({"Content-Type": "application/json"}, **({"X-Sonomill": "1"} if guard else {}))
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def sid_of(self, r):
        ck = r.getheader("Set-Cookie") or ""
        return ck.split(";", 1)[0].split("=", 1)[1]

    def test_post_without_the_guard_header_is_refused(self):
        r, _ = self.call("POST", "/sonomill/api/login", body={"username": "ana", "password": "pw"}, guard=False)
        self.assertEqual(r.status, 403)
        self.assertEqual(SW.SESSIONS, {})

    def test_wrong_password_and_unknown_user_look_the_same(self):
        r1, d1 = self.call("POST", "/sonomill/api/login", body={"username": "ana", "password": "no"})
        r2, d2 = self.call("POST", "/sonomill/api/login", body={"username": "nobody", "password": "no"})
        self.assertEqual((r1.status, d1), (r2.status, d2))
        self.assertIsNone(r1.getheader("Set-Cookie"))

    def test_new_sign_in_replaces_the_old_session(self):
        r, _ = self.call("POST", "/sonomill/api/login", body={"username": "ana", "password": "pw"})
        old = self.sid_of(r)
        r2, _ = self.call("POST", "/sonomill/api/login", {"Cookie": "sonomill_sid=" + old}, {"username": "ana", "password": "pw"})
        new = self.sid_of(r2)
        self.assertNotEqual(old, new)
        self.assertIsNone(SW.get_session(old))
        self.assertIsNotNone(SW.get_session(new))

    def test_cookie_flags_and_hsts_over_https(self):
        r, _ = self.call("POST", "/sonomill/api/login", {"Host": TS}, {"username": "ana", "password": "pw"})
        ck = r.getheader("Set-Cookie")
        for flag in ("HttpOnly", "SameSite=Strict", "Secure"):
            self.assertIn(flag, ck)
        self.assertIn("max-age=", r.getheader("Strict-Transport-Security") or "")
        out, _ = self.call("POST", "/sonomill/api/logout", {"Host": TS, "Cookie": "sonomill_sid=" + self.sid_of(r)}, {})
        self.assertIn("Secure", out.getheader("Set-Cookie"))
        self.assertIn("Max-Age=0", out.getheader("Set-Cookie"))
        self.assertIsNone(SW.get_session(self.sid_of(r)))

    def test_no_hsts_on_plain_http(self):
        r, _ = self.call("GET", "/sonomill/")
        self.assertIsNone(r.getheader("Strict-Transport-Security"))
        csp = r.getheader("Content-Security-Policy")
        for part in ("frame-ancestors 'none'", "base-uri 'self'", "form-action 'self'", "object-src 'none'", "script-src 'self'"):
            self.assertIn(part, csp)

    def test_admin_tab_refused_over_funnel_even_signed_in_as_admin(self):
        self.set_cfg(admin_web={"enabled": True, "access": "tailnet"})
        with mock.patch.object(ndclient, "login", return_value=dict(USER, is_admin=True, id="nd-adm", username="adm")):
            r, _ = self.call("POST", "/sonomill/api/login", body={"username": "adm", "password": "pw"})
        sid = self.sid_of(r)
        for extra in ({"Tailscale-User-Login": "x@example.com"}, {"X-Forwarded-For": "100.100.100.100"}, {}):
            h = dict({"Host": TS, "Cookie": "sonomill_sid=" + sid, "X-Forwarded-For": "203.0.113.9",
                      "Tailscale-Funnel-Request": "?1"}, **extra)
            r, _ = self.call("GET", "/sonomill/admin/", h)
            self.assertEqual(r.status, 403, extra)

    def test_ping_cors_only_for_this_servers_own_name(self):
        SW.OWN_TS_NAMES.clear()
        self.call("GET", "/sonomill/api/route", {"Host": TS})
        mine, _ = self.call("GET", "/sonomill/api/ping", {"Origin": "https://" + TS})
        other, _ = self.call("GET", "/sonomill/api/ping", {"Origin": "https://evil.attacker.ts.net"})
        self.assertEqual(mine.getheader("Access-Control-Allow-Origin"), "https://" + TS)
        self.assertIsNone(other.getheader("Access-Control-Allow-Origin"))
        self.assertIsNone(mine.getheader("Access-Control-Allow-Credentials"))
        SW.OWN_TS_NAMES.clear()

    def test_ts_name(self):
        self.assertTrue(SW.ts_name(TS))
        for bad in ("evil.com", "a.b.c.ts.net", "a..ts.net", "A.b.ts.net", "-" * 5000 + ".x.ts.net", "a.b.ts.net.evil.com"):
            self.assertFalse(SW.ts_name(bad), bad[:40])

    def test_backups_and_traversal_are_not_served(self):
        static = SW.STATIC
        bak = static / "app.js.bak-audit-test"
        bak.write_text("old", encoding="utf-8")
        try:
            for p in ("/sonomill/app.js.bak-audit-test", "/sonomill/static/app.js.bak-audit-test",
                      "/sonomill/../dashboard/config.json", "/sonomill/%2e%2e/%2e%2e/dashboard/config.json",
                      "/sonomill/static/../../sonoweb/server.py"):
                self.assertEqual(self.call("GET", p)[0].status, 404, p)
        finally:
            bak.unlink()


if __name__ == "__main__":
    unittest.main()

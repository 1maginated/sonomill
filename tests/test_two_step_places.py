r"""Two-step sign-in asks for a code only somewhere new (26 Dec 2026, roadmap 56): sonoweb/places.py and the sign-in in
sonoweb/server.py. These pin the rules: a place becomes familiar only after the right password and an app code, for one
account; an address that may be shared by everybody never does; a new password or turning two-step off makes every place
strange again; a wrong password learns nothing; anything unreadable asks for a code.
    python -m unittest tests.test_two_step_places -v
"""
import json
import os
import re
import sys
import time
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonomill.ops import backup  # noqa: E402
from sonoweb import ndclient, places, server, settings as S, twostep  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402
from tests.test_two_step import Home  # noqa: E402

HOME_IP, AWAY, NOW = "24.48.0.7", "81.2.69.160", 1798250000


def turn_on(uid="nd-user", name="lis", now=NOW):
    key = twostep.new_secret()
    return key, twostep.enable(uid, name, key, twostep.code_at(key, int(now) // 30), now)


class Network(unittest.TestCase):
    def net(self, peer, trusted=("loopback",), **headers):
        m = Message()
        for k, v in headers.items():
            for one in v if isinstance(v, list) else [v]:
                m[k.replace("_", "-")] = one
        with mock.patch.object(S, "web", lambda *a: {"trusted_proxies": list(trusted)}):
            return places.network_of(peer, m, server.client_ip, server.is_trusted, server._addr)

    def test_the_visitors_own_address(self):
        self.assertEqual(self.net("127.0.0.1", X_Forwarded_For=HOME_IP), HOME_IP)
        self.assertEqual(self.net(HOME_IP), HOME_IP)                                       # straight from the internet
        self.assertEqual(self.net("127.0.0.1", X_Forwarded_For=HOME_IP, X_Real_IP=HOME_IP), HOME_IP)
        self.assertEqual(self.net("127.0.0.1", X_Forwarded_For="::ffff:" + HOME_IP), HOME_IP)
        a, b = (self.net("127.0.0.1", X_Forwarded_For="2607:f8b0:1:2:%s::1" % x) for x in ("a", "b"))
        self.assertEqual((a, a), (b, "2607:f8b0:1:2::/64"))                                # a phone's changing half

    def test_a_tailnet_device(self):
        self.assertEqual(self.net("127.0.0.1", X_Forwarded_For="100.101.102.103"), "100.101.102.103")
        self.assertEqual(self.net("100.101.102.103"), "100.101.102.103")
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For="100.101.102.103", Tailscale_Funnel_Request="?1"))

    def test_an_address_that_hides_who_it_is(self):
        self.assertIsNone(self.net("127.0.0.1"))                                           # a proxy that names nobody
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For="127.0.0.1"))
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For="not an address"))
        self.assertIsNone(self.net("172.18.0.1"))                                          # a published container port
        self.assertIsNone(self.net("172.18.0.1", ("loopback", "private")))
        self.assertIsNone(self.net("192.168.1.20"))                                        # the home network, or a router in the way
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For="192.168.1.1"))

    def test_a_proxy_nobody_listed(self):
        for h in ("X_Forwarded_For", "X_Real_IP", "Forwarded", "Via"):
            with self.subTest(h):
                self.assertIsNone(self.net("104.16.0.9", **{h: AWAY}))

    def test_one_more_proxy_in_front(self):
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For=AWAY + ", 104.16.0.9"))    # Cloudflare before nginx
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For=[AWAY, "104.16.0.9"]))
        self.assertIsNone(self.net("127.0.0.1", X_Forwarded_For="104.16.0.9", CF_Connecting_IP=AWAY))
        self.assertEqual(self.net("127.0.0.1", ("loopback", "104.16.0.0/13"), X_Forwarded_For=AWAY + ", 104.16.0.9"), AWAY)  # listed


class Kept(Home, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.key, self.codes = turn_on()
        self.pw = places.password_key("nd-user", "pw")

    def seen(self, network=None, secret="", pw=None, uid="nd-user", days=30, now=NOW):
        return places.familiar(uid, pw or self.pw, network, secret, days, now)

    def test_a_network_and_a_browser(self):
        self.assertIsNone(self.seen(HOME_IP))
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        self.assertEqual(self.seen(HOME_IP), "network")
        self.assertEqual(self.seen(AWAY, s), "browser")
        self.assertIsNone(self.seen(AWAY))
        self.assertIsNone(self.seen(None, "A" * 43))
        self.assertIsNone(self.seen(None, ""))
        self.assertEqual(places.count("nd-user", 30, NOW), {"browsers": 1, "networks": 1})

    def test_only_for_that_account_and_that_password(self):
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        turn_on("nd-admin", "boss")
        self.assertIsNone(self.seen(HOME_IP, s, uid="nd-admin", pw=places.password_key("nd-admin", "pw")))
        self.assertIsNone(self.seen(HOME_IP, s, pw=places.password_key("nd-user", "a new one")))

    def test_a_hidden_address_remembers_the_browser_only(self):
        s = places.remember("nd-user", self.pw, None, 30, NOW)
        self.assertEqual(places.count("nd-user", 30, NOW), {"browsers": 1, "networks": 0})
        self.assertEqual(self.seen(None, s), "browser")
        self.assertIsNone(self.seen(None))

    def test_days_since_the_last_sign_in(self):
        places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        d = places.DAY
        self.assertEqual(self.seen(HOME_IP, now=NOW + 29 * d), "network")                 # used: 30 more days
        self.assertEqual(self.seen(HOME_IP, now=NOW + 58 * d), "network")
        self.assertIsNone(self.seen(HOME_IP, now=NOW + 89 * d))
        self.assertIsNone(self.seen(HOME_IP, now=NOW - 2 * d))                            # a clock that was ahead
        self.assertIsNone(self.seen(HOME_IP, now=NOW + 60 * d, days=1))                   # a lower setting counts at once

    def test_zero_days_forgets_for_good(self):
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        self.assertIsNone(self.seen(HOME_IP, s, days=0))
        self.assertIsNone(self.seen(HOME_IP, s, days=30))
        self.assertEqual(places.remember("nd-user", self.pw, HOME_IP, 0, NOW), "")

    def test_off_and_on_again_starts_from_nothing(self):
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        old = places.path().read_bytes()
        twostep.disable("nd-user")
        self.assertEqual(places._load(), {})
        turn_on()
        places.path().write_bytes(old)                                                     # even with the old file put back
        self.assertIsNone(self.seen(HOME_IP, s))

    def test_the_command_line_forgets_too(self):
        places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        self.assertEqual(twostep.main(["off", "lis"]), 0)
        self.assertEqual(places._load(), {})

    def test_new_recovery_codes_keep_the_places(self):
        places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        twostep.new_recovery_codes("nd-user")
        self.assertEqual(self.seen(HOME_IP), "network")

    def test_forget(self):
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        self.assertEqual(places.forget("nd-user"), 2)
        self.assertIsNone(self.seen(HOME_IP, s))
        self.assertEqual(places.forget("nd-user"), 0)

    def test_the_file(self):
        s = places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
        raw = places.path().read_text(encoding="utf-8")
        for x in (HOME_IP, s, "lis", self.pw.hex()):
            self.assertNotIn(x, raw)
        if os.name == "posix":
            self.assertEqual(os.stat(places.path()).st_mode & 0o777, 0o600)
        self.assertIn(places.FILE, backup.EXCLUDES)
        for bad in ("{", "[]", '{"users": 3}', '{"users": {"nd-user": [1, {"h": 2}]}}'):
            with self.subTest(bad):
                places.path().write_text(bad, encoding="utf-8")
                self.assertIsNone(self.seen(HOME_IP, s))
                self.assertEqual(places.count("nd-user", 30, NOW), {"browsers": 0, "networks": 0})
                places.forget("nd-user")
                places.remember("nd-user", self.pw, HOME_IP, 30, NOW)
                self.assertEqual(self.seen(HOME_IP), "network")

    def test_no_more_than_the_limit(self):
        first = places.remember("nd-user", self.pw, None, 30, NOW)
        for i in range(places.MAX_PLACES):
            last = places.remember("nd-user", self.pw, None, 30, NOW + 1 + i)
        self.assertEqual(places.count("nd-user", 30, NOW)["browsers"], places.MAX_PLACES)
        self.assertIsNone(self.seen(None, first))
        self.assertEqual(self.seen(None, last), "browser")


class SignIn(Home, TS.ServerTest):
    """The stand-in proxy is this computer (trusted by default), so X-Forwarded-For says where a visitor is."""
    ip = HOME_IP

    def call(self, method, path, body=None, cookie=None, header=True):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json", "X-Forwarded-For": self.ip}
        if header:
            h["X-Sonomill"] = "1"
        if cookie:
            h["Cookie"] = cookie
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        self.cookies = r.headers.get_all("Set-Cookie") or []
        try:
            data = json.loads(data)
        except ValueError:
            pass
        return r.status, data, r.getheader("Set-Cookie")

    def setUp(self):
        super().setUp()
        self.key, self.codes = turn_on(now=time.time() - 300)

    def code(self):
        """The app's code right now, also when this test typed it already (tests/test_two_step.py: never twice)."""
        users = twostep._load()
        users["nd-user"]["last"] = -1
        twostep._save(users)
        return twostep.code_at(self.key, int(time.time()) // 30)

    def password(self, pw="pw", cookie=None):
        return self.call("POST", "/api/login", {"username": "lis", "password": pw}, cookie=cookie)[:2]

    def with_code(self, code=None, **body):
        """Signs in with a code. -> (the session's cookie, the browser's own cookie or "")."""
        st, d = self.password()
        self.assertEqual((st, d.get("step")), (200, "code"), d)
        st, d, _ck = self.call("POST", "/api/login/code", dict({"ticket": d["ticket"], "code": code or self.code(), "remember": True}, **body))
        self.assertEqual(st, 200, d)
        got = [c.split(";")[0] for c in self.cookies]
        return got[0], next((c for c in got if c.startswith("sonomill_known_")), "")

    def asked(self, cookie=None):
        st, d = self.password(cookie=cookie)
        self.assertEqual(st, 200, d)
        return d.get("step") == "code"

    def test_the_whole_way(self):
        _s, browser = self.with_code()
        self.assertRegex(browser, r"^sonomill_known_[0-9a-f]{12}=[\w-]{43}$")
        self.assertFalse(self.asked())                                                     # same address, any browser
        self.assertFalse(self.asked(browser))
        self.assertTrue(any(c.startswith(browser) for c in self.cookies))                  # its days start again
        self.ip = AWAY
        self.assertTrue(self.asked())                                                      # strange address, strange browser
        self.assertFalse(self.asked(browser))
        self.assertTrue(self.asked())                                                      # that sign-in didn't vouch for the address

    def test_the_cookies_are_the_browsers_alone(self):
        self.with_code()
        known = next(c for c in self.cookies if c.startswith("sonomill_known_"))
        for part in ("HttpOnly", "SameSite=Strict", "Path=/", "Max-Age=2592000"):
            self.assertIn(part, known)
        self.assertEqual(len(self.cookies), 2)

    def test_a_planted_cookie_is_never_made_familiar(self):
        planted = "%s=%s" % (places.cookie_name("nd-user"), "A" * 43)
        d = self.password(cookie=planted)[1]
        self.call("POST", "/api/login/code", {"ticket": d["ticket"], "code": self.code(), "remember": True}, cookie=planted)
        self.ip = AWAY
        self.assertTrue(self.asked(planted))

    def test_not_ticked(self):
        for body in ({"remember": False}, {"remember": "true"}, {"remember": None}):
            _s, browser = self.with_code(**body)
            self.assertEqual(browser, "")
            self.assertTrue(self.asked())

    def test_a_recovery_code_remembers_nothing(self):
        _s, browser = self.with_code(self.codes[0])
        self.assertEqual(browser, "")
        self.assertTrue(self.asked())

    def test_a_wrong_password_says_the_same_everywhere(self):
        _s, browser = self.with_code()
        here = self.password("nope", browser)
        with mock.patch.object(places, "familiar") as f:
            self.assertEqual(self.password("nope", browser), here)
            f.assert_not_called()
        self.ip = AWAY
        self.assertEqual(self.password("nope"), here)
        self.assertEqual(here[0], 401)

    def test_a_new_password_asks_everywhere(self):
        s, browser = self.with_code()
        new = {"id": "nd-user", "username": "lis", "name": "Lis", "is_admin": False, "salt": "s", "token": "t"}
        with mock.patch.object(ndclient, "change_password", return_value=new):
            st, d, _ = self.call("POST", "/api/me/password", {"current": "pw", "new": "a-longer-one"}, cookie=s)
        self.assertEqual(st, 200, d)
        self.assertTrue(self.asked(browser))
        self.assertEqual(places._load(), {})

    def test_a_password_changed_somewhere_else_asks_everywhere(self):
        """Set in Navidrome or by the admin: nothing tells this page, but the places belong to the old password."""
        _s, browser = self.with_code()
        with mock.patch.object(ndclient, "login", return_value={"id": "nd-user", "username": "lis", "salt": "s", "token": "t"}):
            self.assertEqual(self.password("the new one", browser)[1].get("step"), "code")

    def test_forget_button(self):
        s, browser = self.with_code()
        me = self.call("GET", "/api/me", cookie=s)[1]["two_step"]
        self.assertEqual((me["places"], me["remember_days"]), ({"browsers": 1, "networks": 1}, 30))
        self.assertEqual(self.call("POST", "/api/me/two-step/forget", {})[0], 401)         # signed out
        st, d, _ = self.call("POST", "/api/me/two-step/forget", {}, cookie=s)
        self.assertEqual((st, d["status"]["places"]), (200, {"browsers": 0, "networks": 0}))
        self.assertTrue(d["status"]["on"])
        self.assertTrue(self.asked(browser))

    def test_turning_it_off_still_needs_a_code_in_a_familiar_place(self):
        s, _b = self.with_code()
        for action in ("off", "recovery"):
            self.assertEqual(self.call("POST", "/api/me/two-step/" + action, {}, cookie=s)[0], 400)
            self.assertEqual(self.call("POST", "/api/me/two-step/" + action, {"code": "000000"}, cookie=s)[0], 401)

    def test_a_code_every_time(self):
        self.set_cfg(listener_web={"two_step_days": 0})
        _s, browser = self.with_code()
        self.assertEqual(browser, "")
        st, d = self.password()
        self.assertEqual((d["step"], d["remember_days"]), ("code", 0))

    def test_a_fault_asks_for_a_code_and_never_blocks_the_sign_in(self):
        _s, browser = self.with_code()
        with mock.patch.object(places, "familiar", side_effect=OSError("disk")):
            self.assertTrue(self.asked(browser))
        with mock.patch.object(places, "remember", side_effect=OSError("disk")):
            places.forget("nd-user")
            self.assertEqual(self.with_code()[1], "")

    def test_everybody_behind_one_address_is_asked(self):
        self.ip = "192.168.1.1"                                                            # a router that hides the visitor
        self.with_code()
        self.assertTrue(self.asked())

    def test_the_page_says_when(self):
        static = ROOT / "sonoweb" / "static"
        html = (static / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'<input type="checkbox" name="remember" checked')
        js = (static / "twostep.js").read_text(encoding="utf-8")
        self.assertIn("/api/me/two-step/forget", js)
        self.assertRegex(js, r"remember: !!days && f\.remember\.checked")
        self.assertIsNone(re.search(r"r\.ticket, signedIn\)", (static / "app.js").read_text(encoding="utf-8")))


class Setting(TS.Temp):
    def test_range(self):
        for v, want in ((None, 30), (0, 0), (90, 90), (-4, 0), (9999, 365), ("x", 30)):
            self.set_cfg(listener_web={} if v is None else {"two_step_days": v})
            self.assertEqual(S.web(True)["two_step_days"], want)


for _n in [n for n in dir(TS.ServerTest) if n.startswith("test_")]:      # the listener page's own tests run in their own file
    setattr(SignIn, _n, None)

if __name__ == "__main__":
    unittest.main()

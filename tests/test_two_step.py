r"""Two-step sign-in for the listener page (roadmap 56, 21 Dec 2026): sonoweb/twostep.py (RFC 6238 codes, recovery codes,
sealed storage) and the server's /api/login/code and /api/me/two-step/* (sonoweb/server.py). The page is public behind
Tailscale Funnel, so these pin the rules: a password alone gets no session once the second step is on, a ticket works
once, from one address, for five minutes and five codes; a code is never taken twice; turning it off needs a code.
    python -m unittest tests.test_two_step -v
"""
import base64, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonoweb import twostep  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402

RFC_KEY = base64.b32encode(b"12345678901234567890").decode()


class Home:
    def setUp(self):
        self._home = tempfile.TemporaryDirectory()
        self._tsp = mock.patch.object(twostep, "HOME", self._home.name)
        self._tsp.start()
        super().setUp()

    def tearDown(self):
        super().tearDown()
        self._tsp.stop()
        self._home.cleanup()


class Codes(unittest.TestCase):
    def test_rfc_6238_sha1_vectors(self):
        for t, want in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037")):
            self.assertEqual(twostep.code_at(RFC_KEY, t // 30), want)

    def test_window_and_never_twice(self):
        now = 1797552000
        c = twostep.code_at(RFC_KEY, now // 30)
        st = twostep.match(RFC_KEY, c, now)
        self.assertEqual(st, now // 30)
        self.assertEqual(twostep.match(RFC_KEY, c, now + 30), st)                 # a phone a little behind
        self.assertIsNone(twostep.match(RFC_KEY, c, now + 90))                    # too old
        self.assertIsNone(twostep.match(RFC_KEY, c, now, after=st))               # already used
        self.assertIsNone(twostep.match(RFC_KEY, "12345", now))
        self.assertEqual(twostep.match(RFC_KEY, c[:3] + " " + c[3:], now), st)    # "123 456" as apps show it

    def test_new_key_and_link(self):
        k = twostep.new_secret()
        self.assertEqual(len(base64.b32decode(k + "=" * (-len(k) % 8))), 20)
        uri = twostep.otpauth_uri(k, "lis")
        self.assertTrue(uri.startswith("otpauth://totp/Sonomill%3Alis?secret=" + k))
        self.assertIn("issuer=Sonomill", uri)
        rc = twostep.new_recovery()
        self.assertEqual(len(set(rc)), 10)
        self.assertRegex(rc[0], r"^[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}$")


class Store(Home, unittest.TestCase):
    def test_on_check_recovery_off(self):
        now = 1797552000
        key = twostep.new_secret()
        with self.assertRaises(ValueError):
            twostep.enable("nd-user", "lis", key, "000000" if twostep.code_at(key, now // 30) != "000000" else "111111", now)
        self.assertFalse(twostep.is_on("nd-user"))
        codes = twostep.enable("nd-user", "lis", key, twostep.code_at(key, now // 30), now)
        self.assertEqual(twostep.status("nd-user"), {"on": True, "since": now, "recovery_left": 10})
        # the code that turned it on can't sign in too
        self.assertIsNone(twostep.check("nd-user", twostep.code_at(key, now // 30), now))
        self.assertEqual(twostep.check("nd-user", twostep.code_at(key, now // 30 + 1), now + 30), "code")
        self.assertEqual(twostep.check("nd-user", codes[0].upper().replace("-", " "), now + 60), "recovery")
        self.assertIsNone(twostep.check("nd-user", codes[0], now + 60))                    # used up
        self.assertEqual(twostep.status("nd-user")["recovery_left"], 9)
        fresh = twostep.new_recovery_codes("nd-user")
        self.assertIsNone(twostep.check("nd-user", codes[1], now + 60))                    # the old ones stop
        self.assertEqual(twostep.check("nd-user", fresh[0], now + 60), "recovery")
        self.assertTrue(twostep.disable("nd-user"))
        self.assertFalse(twostep.is_on("nd-user"))
        self.assertIsNone(twostep.check("nd-user", fresh[1], now))

    def test_file_holds_no_key_or_codes_and_needs_the_key_file(self):
        now = 1797552000
        key = twostep.new_secret()
        codes = twostep.enable("nd-user", "lis", key, twostep.code_at(key, now // 30), now)
        raw = twostep.store_path().read_text(encoding="utf-8")
        self.assertNotIn(key, raw)
        self.assertFalse(any(c in raw for c in codes))
        if os.name == "posix":
            self.assertEqual(os.stat(twostep.store_path()).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(twostep.key_path()).st_mode & 0o777, 0o600)
        twostep.key_path().write_bytes(os.urandom(32))                                     # the json without its key
        self.assertIsNone(twostep.check("nd-user", twostep.code_at(key, now // 30 + 1), now + 30))

    def test_cli_off_for_a_lost_phone(self):
        now = time.time()
        key = twostep.new_secret()
        twostep.enable("nd-user", "lis", key, twostep.code_at(key, int(now) // 30), now)
        self.assertEqual(twostep.who(), ["lis"])
        self.assertEqual(twostep.main(["off", "nobody"]), 1)
        self.assertEqual(twostep.main(["off", "LIS"]), 0)
        self.assertFalse(twostep.is_on("nd-user"))


class Endpoints(Home, TS.ServerTest):
    def turn_on(self, ck):
        st, d, _ = self.call("POST", "/api/me/two-step/start", {}, cookie=ck)
        self.assertEqual(st, 200, d)
        key = d["key"]
        st, d, _ = self.call("POST", "/api/me/two-step/confirm", {"code": twostep.code_at(key, int(time.time()) // 30)}, cookie=ck)
        self.assertEqual(st, 200, d)
        self.assertEqual(len(d["recovery"]), 10)
        return key, d["recovery"]

    def next_code(self, key):
        """A code the server hasn't seen: the next time step (inside the window)."""
        return twostep.code_at(key, int(time.time()) // 30 + 1)

    def test_turning_on_needs_a_code_from_the_app(self):
        ck, me = self.login()
        self.assertEqual(me["two_step"]["on"], False)
        self.assertEqual(self.call("POST", "/api/me/two-step/start", {})[0], 401)                 # signed out
        self.assertEqual(self.call("POST", "/api/me/two-step/start", {}, cookie=ck, header=False)[0], 403)
        st, d, _ = self.call("POST", "/api/me/two-step/start", {}, cookie=ck)
        self.assertTrue(d["uri"].startswith("otpauth://totp/"))
        key = d["key"]
        st, d, _ = self.call("POST", "/api/me/two-step/confirm", {"code": "12345"}, cookie=ck)
        self.assertEqual(st, 400)
        self.assertFalse(twostep.is_on("nd-user"))
        st, d, _ = self.call("POST", "/api/me/two-step/confirm", {"code": twostep.code_at(key, int(time.time()) // 30)}, cookie=ck)
        self.assertEqual(st, 200, d)
        self.assertTrue(self.call("GET", "/api/me", cookie=ck)[1]["two_step"]["on"])
        self.assertEqual(self.call("POST", "/api/me/two-step/start", {}, cookie=ck)[0], 400)      # already on

    def test_password_alone_gets_a_ticket_not_a_session(self):
        ck, _ = self.login()
        key, codes = self.turn_on(ck)
        st, d, set_ck = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})
        self.assertEqual(st, 200)
        self.assertTrue(d["two_step"])
        self.assertEqual(d["step"], "code")
        self.assertIsNone(set_ck)
        self.assertNotIn("user", d)
        ticket = d["ticket"]
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": ticket, "code": "000000"})[0], 401)
        st, d, set_ck = self.call("POST", "/api/login/code", {"ticket": ticket, "code": self.next_code(key)})
        self.assertEqual(st, 200, d)
        self.assertIn("HttpOnly", set_ck)
        self.assertEqual(d["user"]["username"], "lis")
        new_ck = set_ck.split(";")[0]
        self.assertEqual(self.call("GET", "/api/me", cookie=new_ck)[0], 200)
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": ticket, "code": self.next_code(key)})[0], 401)  # once

    def test_recovery_code_signs_in_once(self):
        ck, _ = self.login()
        key, codes = self.turn_on(ck)
        t = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[1]["ticket"]
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": t, "code": codes[3]})[0], 200)
        t = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[1]["ticket"]
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": t, "code": codes[3]})[0], 401)

    def test_ticket_runs_out_of_tries_and_time(self):
        ck, _ = self.login()
        key, _ = self.turn_on(ck)
        self.set_cfg(listener_web={"login_fails_per_10min": 50})
        t = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[1]["ticket"]
        for _ in range(self.server.TICKET_TRIES - 1):
            st, d, _ = self.call("POST", "/api/login/code", {"ticket": t, "code": "000000"})
            self.assertIn("newest code", d["error"])
        st, d, _ = self.call("POST", "/api/login/code", {"ticket": t, "code": "000000"})
        self.assertIn("password again", d["error"])
        self.assertEqual(self.call("POST", "/api/login/code", {"ticket": t, "code": self.next_code(key)})[0], 401)
        t = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[1]["ticket"]
        with mock.patch.object(self.server.time, "time", return_value=time.time() + self.server.TICKET_SECONDS + 5):
            self.assertIsNone(self.server.ticket_get(t, "127.0.0.1"))

    def test_ticket_is_tied_to_the_address(self):
        t = self.server.ticket_new({"id": "x", "username": "x"}, "10.0.0.1")
        self.assertIsNone(self.server.ticket_get(t, "10.0.0.2"))
        self.assertIsNotNone(self.server.ticket_get(t, "10.0.0.1"))

    def test_turning_off_needs_a_code(self):
        ck, _ = self.login()
        key, codes = self.turn_on(ck)
        self.assertEqual(self.call("POST", "/api/me/two-step/off", {"code": "000000"}, cookie=ck)[0], 401)
        self.assertTrue(twostep.is_on("nd-user"))
        st, d, _ = self.call("POST", "/api/me/two-step/recovery", {"code": codes[0]}, cookie=ck)
        self.assertEqual(st, 200, d)
        self.assertEqual(len(d["recovery"]), 10)
        st, d, _ = self.call("POST", "/api/me/two-step/off", {"code": self.next_code(key)}, cookie=ck)
        self.assertEqual(st, 200, d)
        self.assertFalse(twostep.is_on("nd-user"))
        st, d, set_ck = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})
        self.assertIn("HttpOnly", set_ck)

    def test_plain_sign_in_is_not_a_code_step(self):
        """21 Dec 2026 testing, finding 1: a sign-in without two-step answers with /api/me's data, whose two_step is the
        account's status object; the page must not read that as "ask for a code"."""
        st, d, set_ck = self.call("POST", "/api/login", {"username": "lis", "password": "pw"})
        self.assertEqual(st, 200, d)
        self.assertIn("HttpOnly", set_ck)
        self.assertNotIn("step", d)
        self.assertNotIn("ticket", d)
        self.assertFalse(d["two_step"]["on"])
        app = (ROOT / "sonoweb" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('r.step === "code"', app)
        self.assertNotRegex(app, r"if \(r\.two_step &&")

    def test_other_accounts_unaffected(self):
        ck, _ = self.login()
        self.turn_on(ck)
        self.login("boss")                                      # its own password alone still signs in

    def test_page_files(self):
        static = ROOT / "sonoweb" / "static"
        html = (static / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="codeForm"', html)
        self.assertIn("static/twostep.js", html)
        self.assertIn("static/qrcode.js", html)
        self.assertTrue((static / "MIT-qrcode-generator.txt").exists())
        js = (static / "twostep.js").read_text(encoding="utf-8")
        self.assertIn("/api/login/code", js)
        self.assertNotIn("style=", js)                            # CSP style-src 'self': no inline styles
        app = (static / "app.js").read_text(encoding="utf-8")
        self.assertIn("SonoTwoStep.ask", app)


if __name__ == "__main__":
    unittest.main()

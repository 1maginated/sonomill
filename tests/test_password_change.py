r"""Listeners change their own Navidrome password from the listener page's You tab (10 Dec 2026).

The page is public behind Tailscale Funnel, so these tests pin the security rules: the current password is always
checked by Navidrome, wrong guesses are limited per account and per address, the switch can turn it off, and a change
signs out every other session of that login while the current one keeps working with a fresh cookie.
Nothing here talks to a real Navidrome: ndclient's HTTP opener and login are replaced.
    python -m unittest tests.test_password_change -v
"""
import io, json, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sonoweb import ndclient, settings as S  # noqa: E402
from tests import test_sonoweb as TS  # noqa: E402  (module import, so its own tests don't run twice)


# ------------------------------------------------------------------------------------------- ndclient.change_password
class FakeND:
    """A tiny Navidrome: /auth/login, GET and PUT /api/user/{id}. Records every request."""

    def __init__(self, password="old-pass-1", editing=True, admin=False):
        self.password, self.editing, self.admin, self.seen = password, editing, admin, []
        self.user = {"id": "nd-user", "userName": "lis", "name": "Lis", "email": "lis@example.org", "isAdmin": admin,
                     "scrobbleFilter": "", "lastLoginAt": None, "libraries": [{"id": 1}]}

    def __call__(self, req, timeout):
        url, method = req.full_url, req.get_method()
        body = json.loads(req.data) if req.data else None
        self.seen.append((method, url, body, dict(req.header_items())))
        if url.endswith("/auth/login"):
            if body["username"] != "lis" or body["password"] != self.password:
                raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"{}"))
            return io.BytesIO(json.dumps({"id": "nd-user", "username": "lis", "name": "Lis", "isAdmin": self.admin,
                                          "subsonicSalt": "abc", "subsonicToken": "tok-" + self.password,
                                          "token": "jwt-" + self.password}).encode())
        auth = req.get_header("X-nd-authorization")
        if auth != "Bearer jwt-" + self.password:
            raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"{}"))
        if url.endswith("/api/user/nd-user") and method == "GET":
            return io.BytesIO(json.dumps(self.user).encode())
        if url.endswith("/api/user/nd-user") and method == "PUT":
            if not self.editing:
                raise urllib.error.HTTPError(url, 403, "no", {}, io.BytesIO(b"{}"))
            if body.get("currentPassword") != self.password:
                raise urllib.error.HTTPError(url, 400, "no", {}, io.BytesIO(
                    b'{"errors":{"currentPassword":"ra.validation.passwordDoesNotMatch"}}'))
            self.password = body["password"]
            return io.BytesIO(json.dumps(dict(self.user)).encode())
        raise urllib.error.HTTPError(url, 404, "no", {}, io.BytesIO(b"{}"))


class NDClientTest(unittest.TestCase):
    def run_change(self, nd, cur, new):
        with mock.patch.object(ndclient, "_open", side_effect=nd):
            return ndclient.change_password("lis", cur, new, base="http://nd")

    def test_changes_and_signs_in_with_the_new_password(self):
        nd = FakeND()
        u = self.run_change(nd, "old-pass-1", "new-pass-22")
        self.assertEqual(nd.password, "new-pass-22")
        self.assertEqual((u["id"], u["token"]), ("nd-user", "tok-new-pass-22"))
        self.assertNotIn("jwt", json.dumps(u))                         # the Navidrome UI token is never kept
        put = [s for s in nd.seen if s[0] == "PUT"][0]
        # the whole record goes back, so name, email and the scrobble filter are not wiped; never a raised admin flag
        self.assertEqual((put[2]["name"], put[2]["email"], put[2]["isAdmin"]), ("Lis", "lis@example.org", False))
        self.assertEqual(put[2]["currentPassword"], "old-pass-1")
        self.assertNotIn("libraries", put[2])

    def test_admin_keeps_admin_flag(self):
        nd = FakeND(admin=True)
        self.run_change(nd, "old-pass-1", "new-pass-22")
        put = [s for s in nd.seen if s[0] == "PUT"][0]
        self.assertTrue(put[2]["isAdmin"])                             # Navidrome would otherwise demote an admin

    def test_wrong_current_password(self):
        nd = FakeND()
        with self.assertRaises(ndclient.NDError) as e:
            self.run_change(nd, "guess", "new-pass-22")
        self.assertEqual(e.exception.code, 401)
        self.assertFalse([s for s in nd.seen if s[0] == "PUT"])
        self.assertEqual(nd.password, "old-pass-1")

    def test_user_editing_off_in_navidrome(self):
        nd = FakeND(editing=False)
        with self.assertRaises(ndclient.NDError) as e:
            self.run_change(nd, "old-pass-1", "new-pass-22")
        self.assertEqual((e.exception.code, str(e.exception)), (403, "editing_off"))


# ------------------------------------------------------------------------------------------------------ settings
class SettingsTest(TS.Temp):
    def test_defaults_and_clamps(self):
        d = S.dash(True)
        self.assertEqual((d["password_change"], d["password_min_length"], d["password_tries_per_10min"]), (True, 8, 5))
        self.set_cfg(listener_dashboard={"password_min_length": 2, "password_tries_per_10min": 999})
        d = S.dash(True)
        self.assertEqual((d["password_min_length"], d["password_tries_per_10min"]), (6, 20))

    def test_admin_editable(self):
        for k in ("password_change", "password_min_length", "password_tries_per_10min"):
            self.assertIn(k, S.EDITABLE["listener_dashboard"])
        S.save_block("listener_dashboard", {"password_change": False})
        self.assertFalse(S.dash(True)["password_change"])


# ------------------------------------------------------------------------------------------------- the endpoint
class EndpointTest(TS.ServerTest):
    def setUp(self):
        super().setUp()
        self.pw = {"lis": "pw"}

        def fake_change(user, cur, new, base=None, timeout=15):
            if cur != self.pw.get(user):
                raise ndclient.NDError("wrong", 401)
            self.pw[user] = new
            return {"id": "nd-user", "username": "lis", "name": "Lis", "is_admin": False, "salt": "s2", "token": "t2"}
        self._c = mock.patch.object(ndclient, "change_password", side_effect=fake_change)
        self._c.start()

    def tearDown(self):
        self._c.stop()
        super().tearDown()

    def change(self, ck, cur="pw", new="brand-new-pass", **kw):
        body = dict({"current": cur, "new": new}, **kw)
        return self.call("POST", "/api/me/password", body, cookie=ck)

    def test_needs_sign_in_and_header(self):
        self.assertEqual(self.change(None)[0], 401)
        ck, _ = self.login()
        st = self.call("POST", "/api/me/password", {"current": "pw", "new": "brand-new-pass"}, cookie=ck, header=False)[0]
        self.assertEqual(st, 403)
        self.assertEqual(self.pw["lis"], "pw")

    def test_change_rotates_cookie_and_signs_out_other_sessions(self):
        ck_a, _ = self.login()
        ck_b, _ = self.login()                                        # the same login on another device
        st, d, set_ck = self.change(ck_a)
        self.assertEqual(st, 200, d)
        self.assertTrue(d["ok"])
        self.assertEqual(d["signed_out"], 1)
        self.assertEqual(self.pw["lis"], "brand-new-pass")
        self.assertIn("HttpOnly", set_ck); self.assertIn("SameSite=Strict", set_ck)
        new_ck = set_ck.split(";")[0]
        self.assertNotEqual(new_ck, ck_a)
        self.assertEqual(self.call("GET", "/api/me", cookie=ck_a)[0], 401)     # old cookie is gone
        self.assertEqual(self.call("GET", "/api/me", cookie=ck_b)[0], 401)     # other device is signed out
        self.assertEqual(self.call("GET", "/api/me", cookie=new_ck)[0], 200)   # this device stays signed in
        sess = self.server.get_session(new_ck.split("=", 1)[1])
        self.assertEqual(sess["user"]["token"], "t2")                          # fresh Subsonic token for later calls
        self.assertNotIn("brand-new-pass", json.dumps(d))

    def test_other_users_stay_signed_in(self):
        ck, _ = self.login()
        ck_boss, _ = self.login("boss")
        self.assertEqual(self.change(ck)[0], 200)
        self.assertEqual(self.call("GET", "/api/me", cookie=ck_boss)[0], 200)

    def test_wrong_current_password_is_limited(self):
        self.set_cfg(listener_dashboard={"password_tries_per_10min": 3})
        ck, _ = self.login()
        for _ in range(3):
            st, d, _ = self.change(ck, cur="guess")
            self.assertEqual(st, 401)
            self.assertIn("current password", d["error"])
        st, d, _ = self.change(ck)                                    # even the right one waits now
        self.assertEqual(st, 429)
        self.assertEqual(self.pw["lis"], "pw")
        self.assertEqual(self.call("GET", "/api/me", cookie=ck)[0], 200)      # a wrong guess never signs you out

    def test_wrong_guesses_also_count_for_the_address(self):
        self.set_cfg(listener_web={"login_fails_per_10min": 2}, listener_dashboard={"password_tries_per_10min": 10})
        ck, _ = self.login()
        for _ in range(2):
            self.change(ck, cur="guess")
        self.assertEqual(self.call("POST", "/api/login", {"username": "lis", "password": "pw"})[0], 429)

    def test_rules_for_the_new_password(self):
        ck, _ = self.login()
        cases = [({"new": "short"}, "at least 8"), ({"new": "x" * 300}, "too long"), ({"current": ""}, "current password"),
                 ({"confirm": "other-pass-1"}, "don't match"), ({"current": "same-pass-123", "new": "same-pass-123"}, "different")]
        for extra, words in cases:
            st, d, _ = self.change(ck, **extra)
            self.assertEqual(st, 400, (extra, d))
            self.assertIn(words, d["error"])
        self.assertEqual(self.pw["lis"], "pw")                        # none of these reached Navidrome
        self.assertEqual(self.server.FAILS, {})                       # and none counted as a wrong guess

    def test_switch_off(self):
        self.set_cfg(listener_dashboard={"password_change": False})
        ck, _ = self.login()
        st, d, _ = self.change(ck)
        self.assertEqual(st, 403)
        self.assertEqual(self.pw["lis"], "pw")
        st, me, _ = self.call("GET", "/api/me", cookie=ck)
        self.assertFalse(me["password_change"]["enabled"])

    def test_me_tells_the_page_the_rules(self):
        ck, _ = self.login()
        st, me, _ = self.call("GET", "/api/me", cookie=ck)
        self.assertEqual(me["password_change"], {"enabled": True, "min_length": 8, "scripts_login": False})

    def test_editing_off_in_navidrome(self):
        ck, _ = self.login()
        with mock.patch.object(ndclient, "change_password", side_effect=ndclient.NDError("editing_off", 403)):
            st, d, _ = self.change(ck)
        self.assertEqual(st, 403)
        self.assertIn("Navidrome", d["error"])
        self.assertEqual(self.call("GET", "/api/me", cookie=ck)[0], 200)

    def test_navidrome_down(self):
        ck, _ = self.login()
        with mock.patch.object(ndclient, "change_password", side_effect=ndclient.NDError("navidrome unreachable: X")):
            st, d, _ = self.change(ck)
        self.assertEqual(st, 503)

    def test_changed_but_sign_in_again_failed(self):
        ck, _ = self.login()
        with mock.patch.object(ndclient, "change_password", side_effect=ndclient.NDError("changed_relogin_failed", 200)):
            st, d, set_ck = self.change(ck)
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"] and d["sign_in_again"])
        self.assertIn("Max-Age=0", set_ck)
        self.assertEqual(self.call("GET", "/api/me", cookie=ck)[0], 401)

    def test_scripts_login_warning(self):
        ck, _ = self.login()
        from sonoweb import server
        with mock.patch.object(server, "scripts_login", return_value="lis"):
            st, me, _ = self.call("GET", "/api/me", cookie=ck)
        self.assertTrue(me["password_change"]["scripts_login"])

    def test_log_never_has_the_password(self):
        from sonoweb import server
        lines = []
        with mock.patch.object(server, "log", side_effect=lines.append):
            ck, _ = self.login()
            self.change(ck, cur="guess")
            self.change(ck)
        self.assertTrue(any("password changed" in x for x in lines))
        self.assertFalse(any("brand-new-pass" in x or "guess" in x for x in lines))


# EndpointTest borrows ServerTest's fake server; it should not run ServerTest's own tests a second time
for _name in dir(TS.ServerTest):
    if _name.startswith("test_") and _name not in EndpointTest.__dict__:
        setattr(EndpointTest, _name, None)


if __name__ == "__main__":
    unittest.main()

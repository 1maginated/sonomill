"""26 Dec 2026: "Make it for me" makes Sonomill's own Navidrome admin, so a new admin can add people without a command line."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "dashboard"), str(ROOT / "dashboard" / "panels")]
import listeners as L  # noqa: E402
from sonomill.accounts import admin as A, navidrome as N  # noqa: E402


class Fake:
    """Navidrome's accounts, seen by whoever signs in."""
    def __init__(self, admin=True, broken=False):
        self.acc = {"boss": {"id": "1", "userName": "boss", "isAdmin": admin}}
        self.pw, self.broken, self.gone = {"boss": "own-pass"}, broken, []

    def session(self, svc):
        name, pw = svc
        if self.pw.get(name) != pw or (self.broken and name != "boss"):
            raise RuntimeError("POST /auth/login -> HTTP 401")
        fake = self

        class Api:
            is_admin = fake.acc[name]["isAdmin"]

            def users(self):
                return list(fake.acc.values())

            def _raw(self, method, path, body=None):
                if method == "POST" and path == "/api/user":
                    fake.acc[body["userName"]] = dict(body, id="new-%d" % len(fake.acc)); fake.pw[body["userName"]] = body["password"]
                    return {"id": fake.acc[body["userName"]]["id"]}
                if method == "DELETE":
                    fake.gone.append(path); return {}
                raise AssertionError((method, path))
        return Api()


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.dir = Path(d.name); self.backups = []
        for m in (mock.patch.object(N, "SERVICE_KEYFILE", self.dir / "navidrome-service.key"), mock.patch.object(N, "KEYFILE", self.dir / "navidrome-login.key"),
                  mock.patch.object(A, "backup_ndb", self.backups.append)):
            m.start(); self.addCleanup(m.stop)

    def use(self, fake, linked=True):
        if linked:
            (self.dir / "navidrome-login.key").write_text("boss\nown-pass\n", encoding="utf-8")
        m = mock.patch.object(A, "service_api", fake.session); m.start(); self.addCleanup(m.stop)
        return fake


class Making(Base):
    def test_it_makes_an_admin_and_keeps_its_login(self):
        f = self.use(Fake())
        self.assertEqual(A.make_service_admin(), "sonomill-service")
        name, pw = N.service_login()
        self.assertEqual((name, pw), ("sonomill-service", f.pw["sonomill-service"]))
        self.assertTrue(f.acc["sonomill-service"]["isAdmin"])
        self.assertGreaterEqual(len(pw), A.MIN_PASSWORD)
        self.assertEqual(self.backups, ["service"])
        self.assertEqual(f.pw["boss"], "own-pass")

    def test_a_name_whose_key_was_lost_is_left_alone(self):
        f = self.use(Fake())
        f.acc["sonomill-service"] = {"id": "9", "userName": "Sonomill-Service", "isAdmin": True}
        self.assertEqual(A.make_service_admin(), "sonomill-service-2")

    def test_before_this_is_me_it_says_so_and_changes_nothing(self):
        f = self.use(Fake(), linked=False)
        with self.assertRaisesRegex(SystemExit, "This is me"):
            A.make_service_admin()
        self.assertEqual((list(f.acc), self.backups), (["boss"], []))

    def test_an_owner_who_is_no_admin(self):
        f = self.use(Fake(admin=False))
        with self.assertRaisesRegex(SystemExit, "isn't a Navidrome admin"):
            A.make_service_admin()
        self.assertEqual(list(f.acc), ["boss"])

    def test_a_key_that_is_there_is_never_replaced(self):
        self.use(Fake()); N.SERVICE_KEYFILE.write_text("svc\nx-pass\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            A.make_service_admin()
        self.assertEqual(N.service_login(), ("svc", "x-pass"))

    def test_an_account_that_cannot_sign_in_is_taken_away(self):
        f = self.use(Fake(broken=True))
        with self.assertRaisesRegex(SystemExit, "taken away again") as e:
            A.make_service_admin()
        self.assertEqual(f.gone, ["/api/user/new-1"])
        self.assertIsNone(N.service_login())
        self.assertNotIn(f.pw["sonomill-service"], str(e.exception))


class Pressing(Base):
    class Ctx:
        user, proxied = "boss", True

        def __init__(self):
            self.lines, self.asked = [], ""

        def need_confirm(self, body, text):
            self.asked = text
            if body.get("confirmed") is not True:
                raise RuntimeError("asks")

        def log(self, m):
            self.lines.append(m)

    def test_it_asks_first_and_never_shows_the_password(self):
        f = self.use(Fake()); c = self.Ctx()
        with mock.patch.object(L, "_adm", lambda: A):
            with self.assertRaisesRegex(RuntimeError, "asks"):
                L.act("make_service", {}, c)
            self.assertEqual(list(f.acc), ["boss"])
            code, out = L.act("make_service", {"confirmed": True}, c)
        self.assertEqual((code, out["ok"]), (200, True))
        self.assertNotIn(f.pw["sonomill-service"], str(out) + str(c.lines) + c.asked)

    def test_the_red_line_has_the_button(self):
        rows, _ = A.account_preflight()
        self.assertEqual((rows[0]["code"], rows[0]["ok"]), ("SERVICE_KEY", False))
        self.assertIn("Make it for me", rows[0]["text"])
        js = (ROOT / "dashboard/static/app/js/pages/listeners.js").read_text(encoding="utf-8")
        self.assertIn('data-do="make_service"', js)


if __name__ == "__main__":
    unittest.main()

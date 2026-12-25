r"""Security fixes of 7 Dec 2026 (vault-checklist audit SEC-01..SEC-10, /mnt/project-files/reports/security-audit-2026-12-07.md).
    python -m unittest tests.test_security_20261207 -v
"""
import sys, time, types, unittest
from email.message import Message
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if str(ROOT / "dashboard") not in sys.path:
    sys.path.insert(0, str(ROOT / "dashboard"))

from sonoweb import server as SW  # noqa: E402


def H(**kv):
    m = Message()
    for k, v in kv.items():
        m[k.replace("_", "-")] = v
    return m


class StaticNames(unittest.TestCase):                      # SEC-01, SEC-08
    def test_page_files_pass(self):
        for n in ("app.js", "index.html", "style.css", "tokens.css", "favicon.svg", "Manrope-var.woff2", "OFL-Manrope.txt"):
            self.assertTrue(SW.static_name_ok(n), n)

    def test_backups_and_odd_files_refused(self):
        for n in ("app.js.bak-port-20261202", "index.html.bak", "app.bak.js", "style.css.orig", "home.js~", "box.js.old",
                  ".env", "proxy.token", "notes.md", "server.py"):
            self.assertFalse(SW.static_name_ok(n), n)


ANY = {"access": "any", "allow_ranges": []}
TAIL = {"access": "tailnet", "allow_ranges": []}
LOCAL = {"access": "local", "allow_ranges": []}
TS = "desktop-x.tail1.ts.net"


class AdminReach(unittest.TestCase):                       # SEC-10
    def test_any_lets_everyone_through(self):
        self.assertTrue(SW.admin_reach_ok(ANY, "127.0.0.1", H(Host=TS, Tailscale_Funnel_Request="?1")))

    def test_funnel_refused_in_tailnet_and_local(self):
        for cfg in (TAIL, LOCAL):
            self.assertFalse(SW.admin_reach_ok(cfg, "127.0.0.1", H(Host=TS, Tailscale_Funnel_Request="?1")))
            self.assertFalse(SW.admin_reach_ok(cfg, "127.0.0.1", H(Host=TS)))     # Serve without identity = not proven

    def test_funnel_with_spoofed_identity_refused(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, Tailscale_Funnel_Request="?1",
                                                                 Tailscale_User_Login="me@example.com")))

    def test_tailnet_serve_allowed(self):
        self.assertTrue(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, Tailscale_User_Login="me@example.com")))
        self.assertFalse(SW.admin_reach_ok(LOCAL, "127.0.0.1", H(Host=TS, Tailscale_User_Login="me@example.com")))

    def test_identity_header_only_counts_from_loopback(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "203.0.113.9", H(Host=TS, Tailscale_User_Login="me@example.com")))

    def test_direct_tailnet_peer(self):
        self.assertTrue(SW.admin_reach_ok(TAIL, "100.70.1.2", H(Host="100.64.0.19:4541")))
        self.assertFalse(SW.admin_reach_ok(TAIL, "192.168.1.5", H(Host="192.168.1.10:4541")))

    def test_xff_is_never_believed(self):
        self.assertFalse(SW.admin_reach_ok(TAIL, "127.0.0.1", H(Host=TS, X_Forwarded_For="100.64.0.1")))
        self.assertFalse(SW.admin_reach_ok(LOCAL, "127.0.0.1", H(Host="localhost:4541", X_Forwarded_For="127.0.0.1")))

    def test_this_machine(self):
        for cfg in (TAIL, LOCAL):
            self.assertTrue(SW.admin_reach_ok(cfg, "127.0.0.1", H(Host="127.0.0.1:4541")))

    def test_allow_ranges(self):
        cfg = {"access": "local", "allow_ranges": ["192.168.1.0/24", "not a range"]}
        self.assertTrue(SW.admin_reach_ok(cfg, "192.168.1.5", H(Host="192.168.1.10:4541")))
        self.assertFalse(SW.admin_reach_ok(cfg, "192.168.2.5", H(Host="192.168.1.10:4541")))

    def test_bad_mode_fails_closed(self):
        from sonoweb import settings as S
        with mock.patch.object(S, "_raw", return_value={"admin_web": {"access": "tailnett"}}):
            self.assertEqual(S.admin()["access"], "local")


class BlockedLogins(unittest.TestCase):                    # SEC-02
    def test_service_account_and_list(self):
        web = dict(SW.S.web(), blocked_logins=["Guest"])
        with mock.patch.object(SW.S, "web", return_value=web), mock.patch.object(SW, "service_login", return_value="sonomill-svc"):
            self.assertTrue(SW.is_blocked_login("Sonomill-SVC"))
            self.assertTrue(SW.is_blocked_login("guest"))
            self.assertFalse(SW.is_blocked_login("milique"))
            self.assertFalse(SW.is_blocked_login(""))

    def test_no_service_key(self):
        web = dict(SW.S.web(), blocked_logins=[])
        with mock.patch.object(SW.S, "web", return_value=web), mock.patch.object(SW, "service_login", return_value=""):
            self.assertFalse(SW.is_blocked_login("milique"))


class StillAdmin(unittest.TestCase):                       # SEC-05
    def sess(self, t):
        return {"user": {"username": "ann", "uid": "u2", "is_admin": True}, "t": t}

    def fake(self, role=None, fail=False):
        class Sub:
            def __init__(self, u):
                pass

            def call(self, view, **kw):
                if fail:
                    raise SW.ndclient.NDError("down")
                return {"user": {"adminRole": role}}
        return Sub

    def test_fresh_session_not_rechecked(self):
        s = self.sess(time.time())
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(fail=True)):
            self.assertTrue(SW.still_admin(s))

    def test_demoted_admin_loses_rights(self):
        s = self.sess(time.time() - 3600)
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(role=False)):
            self.assertFalse(SW.still_admin(s))
        self.assertFalse(s["user"]["is_admin"])

    def test_no_answer_refuses_once_and_asks_again(self):
        s = self.sess(time.time() - 3600)
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(fail=True)):      # Navidrome is restarting
            self.assertFalse(SW.still_admin(s))
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(role=True)):
            self.assertTrue(SW.still_admin(s))

    def test_still_admin_rechecked_later(self):
        s = self.sess(time.time() - 3600)
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(role=True)):
            self.assertTrue(SW.still_admin(s))
        self.assertIn("admin_checked", s)

    def test_owner_needs_no_check(self):
        s = {"user": {"username": "o", "uid": "u1", "is_admin": False}, "t": 0}
        with mock.patch.object(SW.ndclient, "Subsonic", self.fake(fail=True)):
            self.assertTrue(SW.still_admin(s))


class Dashboard(unittest.TestCase):                        # SEC-03, SEC-04
    @classmethod
    def setUpClass(cls):
        import server as D
        D.LOG = D.Path(D.os.devnull)   # not the real dashboard.log of the folder the tests run in
        cls.D = D

    def test_git_routes_are_gone(self):
        # 14 Dec 2026 (roadmap item 35): the owner's personal git sync (Commit now / Pull now) was removed from Sonomill.
        import inspect
        self.assertNotIn("/api/git/", inspect.getsource(self.D))

    def test_owner_devices(self):
        D = self.D
        with mock.patch.object(D, "_owner_device_ips", return_value=frozenset({"100.70.1.2"})):
            self.assertTrue(D.owner_device_ok("100.70.1.2"))
            self.assertFalse(D.owner_device_ok("100.99.9.9"))
            self.assertTrue(D.owner_device_ok("127.0.0.1"))
            self.assertTrue(D.owner_device_ok("192.168.1.5"))
        with mock.patch.object(D, "_owner_device_ips", return_value=frozenset()):
            self.assertTrue(D.owner_device_ok("100.99.9.9"))


class BoxErrors(unittest.TestCase):                        # SEC-06
    def run_job(self, exc):
        from sonomill.mixes import playlistbox
        def planner(*a, **k):
            raise exc
        b = playlistbox.JobBoard(planner=planner)
        jid = b.start("chill night drive", "u2")
        for _ in range(100):
            j = b.get(jid, "u2")
            if j["state"] != "running":
                return j
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_internal_error_hidden(self):
        j = self.run_job(OSError("connect to http://100.73.0.9:1234 refused"))
        self.assertEqual(j["state"], "failed")
        self.assertNotIn("100.73", j["error"])
        self.assertNotIn("detail", j)

    def test_value_error_shown(self):
        j = self.run_job(ValueError("No songs match that yet."))
        self.assertEqual(j["error"], "No songs match that yet.")


if __name__ == "__main__":
    unittest.main()

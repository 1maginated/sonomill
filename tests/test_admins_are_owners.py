r"""Roadmap item 18 (13 Dec 2026): admins are owners. The SEC-13 owner-only patch is dropped; instead the config editor
accepts the owner's tailnet devices too, every save logs which keys changed (names only), changes to the guard settings
from anywhere but this PC alert the owner, and the editor keeps at most 10 backups. Admins can also set cookies and the
keys that used to be owner-only. (Immich, the one exception, was removed with the Photos page on 14 Dec 2026, item 35.)
    python -m unittest tests.test_admins_are_owners -v
"""
import hashlib, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import admin_alert  # noqa: E402
from sonomill.core import sonokeys as K  # noqa: E402
import sonopaths  # noqa: E402
from panels import server_config  # noqa: E402

SECRET = "0123456789abcdef0123456789ab3456"


class Ctx:
    def __init__(self, is_local=False, is_tailnet=False, proxied=False, user="owner"):
        self.is_local, self.is_tailnet, self.proxied, self.user, self.logs = is_local, is_tailnet, proxied, user, []

    def need_confirm(self, body, sentence):
        return None

    def log(self, msg):
        self.logs.append(msg)


LOCAL = dict(is_local=True)
TAILNET = dict(is_tailnet=True)
ADMIN = dict(is_tailnet=True, proxied=True, user="kay")      # server.py: a proxied request counts as tailnet, never local
STRANGER = dict()


class _SyncThread:
    sent = []

    def __init__(self, target, args, daemon=None):
        self.target, self.args = target, args

    def start(self):
        _SyncThread.sent.append(self.args)


class ConfigEditor(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.path = Path(td.name) / "config.json"
        self.write({"music": "C:/Music", "listener_web": {"blocked_logins": [], "port": 4533}})
        p = mock.patch.object(sonopaths, "CONFIG_FILE", self.path)
        p.start()
        self.addCleanup(p.stop)
        _SyncThread.sent = []
        t = mock.patch.object(admin_alert.threading, "Thread", _SyncThread)
        t.start()
        self.addCleanup(t.stop)

    def write(self, cfg):
        self.path.write_text(json.dumps(cfg), encoding="utf-8")

    def save(self, cfg, who):
        rev = hashlib.sha256(self.path.read_bytes()).hexdigest()
        ctx = Ctx(**who)
        code, res = server_config.act("save", {"text": json.dumps(cfg), "revision": rev}, ctx)
        return code, res, ctx

    def test_owner_tailnet_device_can_save(self):
        code, res, _ = self.save({"music": "D:/Music"}, TAILNET)
        self.assertEqual(code, 200, res)
        self.assertEqual(json.loads(self.path.read_text())["music"], "D:/Music")

    def test_admin_can_change_guard_settings(self):
        code, res, _ = self.save({"music": "C:/Music", "listener_web": {"blocked_logins": [], "port": 4533},
                                  "admin_web": {"allow": ["0.0.0.0/0"]}}, ADMIN)
        self.assertEqual(code, 200, res)

    def test_untrusted_client_is_refused(self):
        code, _, _ = self.save({"music": "X"}, STRANGER)
        self.assertEqual(code, 403)

    def test_log_names_changed_keys_never_values(self):
        _, _, ctx = self.save({"music": "C:/Music", "listener_web": {"blocked_logins": ["bob"], "port": 4533},
                               "ytdlp_cookies": "C:/secret/cookies.txt"}, LOCAL)
        line = " ".join(ctx.logs)
        self.assertIn("listener_web.blocked_logins", line)
        self.assertIn("ytdlp_cookies", line)
        self.assertNotIn("music", line)
        self.assertNotIn("bob", line)
        self.assertNotIn("cookies.txt", line)

    def test_guard_change_by_admin_alerts_owner_without_values(self):
        self.save({"music": "C:/Music", "listener_web": {"blocked_logins": ["bob"], "port": 4533}}, ADMIN)
        self.assertEqual(len(_SyncThread.sent), 1)
        title, text = _SyncThread.sent[0]
        self.assertIn("kay", text)
        self.assertIn("listener_web.blocked_logins", text)
        self.assertIn("listener page", text)
        self.assertNotIn("bob", text)

    def test_guard_removed_whole_block_still_alerts(self):
        self.save({"music": "C:/Music"}, TAILNET)
        self.assertEqual(len(_SyncThread.sent), 1)
        self.assertIn("tailnet device", _SyncThread.sent[0][1])

    def test_no_alert_for_ordinary_keys_or_from_this_pc(self):
        self.save({"music": "D:/Music", "listener_web": {"blocked_logins": [], "port": 4533}}, ADMIN)
        self.save({"music": "D:/Music", "listener_web": {"blocked_logins": ["x"], "port": 4533}}, LOCAL)
        self.assertEqual(_SyncThread.sent, [])

    def test_backups_capped_at_ten_newest_kept(self):
        for i in range(12):
            (self.path.parent / ("config.json.bak-server-config-20261201-0000%02d" % i)).write_text("{}")
        other = self.path.parent / "config.json.bak-keys-20261201"
        other.write_text("{}")
        self.save({"music": "E:/Music"}, LOCAL)
        left = sorted(p.name for p in self.path.parent.glob("config.json.bak-server-config-*"))
        self.assertEqual(len(left), 10)
        self.assertNotIn("config.json.bak-server-config-20261201-000000", left)
        self.assertTrue(other.exists(), "other editors' backups are left alone")


class Send(unittest.TestCase):
    def test_send_failure_is_swallowed(self):
        # 22 Dec 2026: this hid the module instead, which does nothing once something has imported it: a real alert went out.
        with mock.patch("sonomill.ops.health_alerts.send", side_effect=OSError("offline")) as send:
            admin_alert._send("t", "x", {"ntfy": "https://ntfy.invalid/t"})                       # must not raise
        send.assert_called_once()


class _Confirm(Exception):
    pass


class KeysPanel(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text("{}", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("SONO_")}
        env.update(SONO_CONFIG=str(self.cfg), SONO_KEYS_FILE=str(self.dir / "keys.secrets.json"))
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(K, "_nav", return_value=self.dir)):
            p.start()
            self.addCleanup(p.stop)
        import keys as P
        self.P = P
        p = mock.patch.object(P, "_cfg_path", return_value=self.cfg)
        p.start()
        self.addCleanup(p.stop)
        _SyncThread.sent = []
        t = mock.patch.object(admin_alert.threading, "Thread", _SyncThread)
        t.start()
        self.addCleanup(t.stop)

    def test_admin_sets_cookie_and_owner_hears(self):
        admin = Ctx(**ADMIN)
        code, res = self.P.act("cookie", {"id": "ytdlp_cookies", "value": "firefox"}, admin)
        self.assertEqual(code, 200, res)
        self.assertEqual(json.loads(self.cfg.read_text())["ytdlp_cookies"], "firefox")
        self.assertEqual(len(_SyncThread.sent), 1)
        self.assertNotIn("firefox", _SyncThread.sent[0][1])

    def test_admin_sees_and_sets_former_owner_only_keys(self):
        admin = Ctx(**ADMIN)
        self.assertEqual(self.P.act("set", {"id": "freellm_key", "value": SECRET}, admin)[0], 200)
        code, res = self.P.act("list", {}, admin)
        ids = {r["id"] for r in res["rows"]}
        self.assertIn("freellm_key", ids)
        self.assertTrue(res["owner"])
        self.assertNotIn(SECRET, json.dumps(res))
        self.assertEqual(len(_SyncThread.sent), 1)
        self.assertNotIn(SECRET, _SyncThread.sent[0][1])

    def test_immich_key_is_gone_for_everyone(self):
        # 14 Dec 2026 (roadmap item 35): removed with the Photos page, not just hidden.
        for ctx in (Ctx(**ADMIN), Ctx(**LOCAL)):
            self.assertEqual(self.P.act("set", {"id": "immich_api_key", "value": SECRET}, ctx)[0], 400)
            code, res = self.P.act("list", {}, ctx)
            self.assertNotIn("immich_api_key", {r["id"] for r in res["rows"]})

    def test_shared_keys_from_this_pc_send_no_alert(self):
        self.assertEqual(self.P.act("set", {"id": "lastfm_api_key", "value": SECRET}, Ctx(**LOCAL))[0], 200)
        self.assertEqual(_SyncThread.sent, [])


class CookiePaths(unittest.TestCase):
    """Follow-up to item 18: yt-dlp writes its cookie jar back to the file it is given, so from anywhere but the server PC a
    cookies setting must be a browser name or a .txt file inside Sonomill's folder."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home = Path(td.name) / "sonomill"
        self.home.mkdir()

    def test_values(self):
        ok = admin_alert.cookie_value_ok
        for v in ("", "none", "firefox", "chrome:Profile 1", "cookies.txt", str(self.home / "c" / "yt.txt")):
            self.assertTrue(ok(v, self.home), v)
        for v in ("/etc/passwd", str(self.home / "config.json"), str(self.home.parent / "x.txt"), "../x.txt",
                  str(self.home / ".." / "x.txt")):
            self.assertFalse(ok(v, self.home), v)


class CookiePathsInEditors(ConfigEditor):
    def test_admin_cookie_outside_home_refused_in_config_editor(self):
        with mock.patch.object(sonopaths, "NAV", self.path.parent):
            code, res, _ = self.save({"music": "C:/Music", "listener_web": {"blocked_logins": [], "port": 4533},
                                      "ytdlp_cookies": "/etc/passwd"}, ADMIN)
            self.assertEqual(code, 400)
            self.assertIn("ytdlp_cookies", res["error"])
            code, _, _ = self.save({"music": "C:/Music", "listener_web": {"blocked_logins": [], "port": 4533},
                                    "ytdlp_cookies": "/etc/passwd"}, LOCAL)
            self.assertEqual(code, 200, "the owner on this PC can still point it anywhere")
            code, res, _ = self.save({"music": "D:/Music", "listener_web": {"blocked_logins": [], "port": 4533},
                                      "ytdlp_cookies": "/etc/passwd"}, ADMIN)
            self.assertEqual(code, 200, "an unchanged owner setting doesn't block an admin's other edits")


class CookiePathsInKeys(KeysPanel):
    def test_admin_cookie_path_limited_owner_not(self):
        import common
        with mock.patch.object(common, "NAV", self.dir), mock.patch.object(self.P.c, "NAV", self.dir):
            self.assertEqual(self.P.act("cookie", {"id": "ytdlp_cookies", "value": "/etc/passwd"}, Ctx(**ADMIN))[0], 400)
            self.assertEqual(self.P.act("cookie", {"id": "ytdlp_cookies", "value": str(self.dir / "yt.txt")}, Ctx(**ADMIN))[0], 200)
            self.assertEqual(self.P.act("cookie", {"id": "ytdlp_cookies", "value": "/home/me/yt.txt"}, Ctx(**LOCAL))[0], 200)


if __name__ == "__main__":
    unittest.main()

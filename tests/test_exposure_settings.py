r"""Settings > Connections (10 Dec 2026): every option that decides how listeners connect, who may open the Admin tab and the
fast song path is editable in the Admin dashboard (sonomill/settings/exposure.py, dashboard/panels/exposure.py), and the fast song
path follows config.json "fast_path" (publicpath.py). Temporary config files only; no network."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
from sonomill.settings import exposure as X  # noqa: E402
from sonomill.ops import publicpath  # noqa: E402
import sonopaths  # noqa: E402
from panels import exposure as P  # noqa: E402
from sonoweb import settings as SW  # noqa: E402

ENV_KEYS = [X.env_name(k) for k in X.EDITABLE]


class Ctx:
    proxied = False
    is_local = True
    is_tailnet = False

    def __init__(self, proxied=False):
        self.proxied = proxied
        self.is_local = not proxied
        self.logged = []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, msg):
        self.logged.append(msg)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(json.dumps({"listener_web": {"enabled": True, "_note": "keep me"}, "music": "x"}), encoding="utf-8")
        p = mock.patch.object(sonopaths, "CONFIG_FILE", self.cfg)
        p.start()
        self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {k: "" for k in ENV_KEYS})
        env.start()
        self.addCleanup(env.stop)


class SettingsTest(Base):
    def test_defaults_match_the_programs_defaults(self):
        s = X.load()
        self.assertEqual(s["listener_web.base_path"], SW.WEB_DEFAULTS["base_path"])
        self.assertEqual(s["listener_web.host"], SW.WEB_DEFAULTS["host"])
        self.assertEqual(s["listener_web.port"], SW.WEB_DEFAULTS["port"])
        self.assertEqual(s["admin_web.access"], SW.ADMIN_DEFAULTS["access"])
        self.assertTrue(s["fast_path.enabled"])
        for k in X.EDITABLE:
            block, name = k.split(".", 1)
            if block == "listener_web":
                self.assertIn(name, SW.WEB_DEFAULTS, "sonoweb must read %s" % k)
            if block == "admin_web":
                self.assertIn(name, SW.ADMIN_DEFAULTS, "sonoweb must read %s" % k)

    def test_save_writes_into_the_blocks_and_keeps_other_keys(self):
        s, errors = X.save({"listener_web.public_url": "https://music.example.com/sonomill/", "admin_web.access": "tailnet",
                            "admin_web.allow_ranges": "192.168.1.0/24, 10.0.0.5", "fast_path.host": "Me.DuckDNS.org",
                            "listener_web.setup": "funnel"})
        self.assertEqual(errors, [])
        raw = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(raw["listener_web"]["_note"], "keep me")
        self.assertEqual(raw["music"], "x")
        self.assertEqual(raw["admin_web"], {"access": "tailnet", "allow_ranges": ["192.168.1.0/24", "10.0.0.5"]})
        self.assertEqual(raw["fast_path"]["host"], "me.duckdns.org")
        self.assertEqual(s["listener_web.setup"], "funnel")
        self.assertTrue(list(self.tmp.glob("config.json.bak-connections-*")))

    def test_the_listener_page_reads_what_was_saved(self):
        X.save({"listener_web.public_url": "https://m.example.com/", "admin_web.access": "local", "listener_web.base_path": "/"})
        with mock.patch.object(SW, "CONFIG", self.cfg):
            SW.reset()
            self.assertEqual(SW.web(True)["public_url"], "https://m.example.com/")
            self.assertEqual(SW.web(True)["base_path"], "")
            self.assertEqual(SW.admin(True)["access"], "local")
        SW.reset()

    def test_bad_values_are_refused_and_nothing_is_written(self):
        before = self.cfg.read_text(encoding="utf-8")
        for key, value in (("listener_web.public_url", "javascript:alert(1)"), ("listener_web.public_url", "https://u:p@x.com/"),
                           ("listener_web.base_path", "../etc"), ("listener_web.host", "my pc"),
                           ("listener_web.port", 80), ("listener_web.trusted_proxies", ["everyone"]),
                           ("listener_web.trusted_proxies", ["none", "loopback"]), ("admin_web.access", "all"),
                           ("admin_web.allow_ranges", ["0.0.0.0/0"]), ("admin_web.allow_ranges", ["lan"]),
                           ("fast_path.host", "https://x.duckdns.org"), ("fast_path.local_port", "8443x"),
                           ("listener_web.setup", "cloud"), ("listener_web.blocked_logins", ["two words"])):
            _s, errors = X.save({key: value, "listener_web.session_hours": 24})
            self.assertTrue(errors, "%s=%r should be refused" % (key, value))
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), before)

    def test_good_values_are_cleaned(self):
        clean, errors = X.validate({"listener_web.base_path": "sonomill/", "listener_web.host": "localhost",
                                    "listener_web.trusted_proxies": "Loopback, 172.18.0.0/16", "listener_web.port": "4600"})
        self.assertEqual(errors, [])
        self.assertEqual(clean, {"listener_web.base_path": "/sonomill", "listener_web.host": "127.0.0.1",
                                 "listener_web.trusted_proxies": ["loopback", "172.18.0.0/16"], "listener_web.port": 4600})

    def test_an_environment_variable_locks_its_key(self):
        with mock.patch.dict(os.environ, {"SONO_WEB_PUBLIC_URL": "https://env.example.com/sonomill/"}):
            self.assertEqual(X.locked(), {"listener_web.public_url": "SONO_WEB_PUBLIC_URL"})
            self.assertEqual(X.load()["listener_web.public_url"], "https://env.example.com/sonomill/")
            _s, errors = X.save({"listener_web.public_url": "https://file.example.com/"})
            self.assertIn("SONO_WEB_PUBLIC_URL", errors[0])

    def test_a_typo_in_admin_access_fails_closed(self):
        self.cfg.write_text(json.dumps({"admin_web": {"access": "everyone"}}), encoding="utf-8")
        self.assertEqual(X.load()["admin_web.access"], "local")

    def test_restart_keys(self):
        self.assertEqual(X.needs_restart(["listener_web.port", "admin_web.access", "listener_web.host"]),
                         ["listener_web.host", "listener_web.port"])


class PanelTest(Base):
    def test_get_offers_every_setting(self):
        d = P.get()["data"]
        self.assertEqual(sorted(f["key"] for f in d["fields"]), sorted(X.EDITABLE))
        self.assertIn("fast", d)
        self.assertIn("docker", d)
        self.assertEqual(d["locked"], {})

    def test_save_asks_first_then_saves(self):
        body = {"changes": {"listener_web.public_url": "https://m.example.com/sonomill/"}}
        with self.assertRaises(RuntimeError):
            P.act("save", body, Ctx())
        code, out = P.act("save", dict(body, confirmed=True), Ctx())
        self.assertEqual(code, 200)
        self.assertEqual(X.load()["listener_web.public_url"], "https://m.example.com/sonomill/")

    def test_closing_the_admin_tab_from_the_admin_tab_warns(self):
        with self.assertRaises(RuntimeError) as e:
            P.act("save", {"changes": {"admin_web.access": "tailnet"}}, Ctx(proxied=True))
        self.assertIn("Admin tab closes for you", str(e.exception))
        with self.assertRaises(RuntimeError) as e:
            P.act("save", {"changes": {"admin_web.access": "tailnet"}}, Ctx())
        self.assertNotIn("closes for you", str(e.exception))

    def test_restart_settings_say_so(self):
        with self.assertRaises(RuntimeError) as e:
            P.act("save", {"changes": {"listener_web.port": 4600}}, Ctx())
        self.assertIn("after Sonomill restarts", str(e.exception))
        code, out = P.act("save", {"changes": {"listener_web.port": 4600}, "confirmed": True}, Ctx())
        self.assertEqual(out["restart"], ["listener_web.port"])

    def test_bad_change_is_400(self):
        code, out = P.act("save", {"changes": {"admin_web.access": "all"}, "confirmed": True}, Ctx())
        self.assertEqual(code, 400)

    def test_strangers_cannot_save(self):
        c = Ctx()
        c.is_local = False
        code, _ = P.act("save", {"changes": {}}, c)
        self.assertEqual(code, 403)

    def test_check_ip_explains_cgnat(self):
        with mock.patch.object(P, "_outside_ip", return_value="100.84.1.2"):
            _c, out = P.act("check_ip", {}, Ctx())
        self.assertIn("CGNAT", out["message"])
        with mock.patch.object(P, "_outside_ip", return_value="81.2.69.160"):
            _c, out = P.act("check_ip", {}, Ctx())
        self.assertIn("router", out["message"])

    def test_test_url_needs_an_address(self):
        _c, out = P.act("test_url", {}, Ctx())
        self.assertFalse(out["ok"])
        X.save({"listener_web.public_url": "https://m.example.com/sonomill/"})
        with mock.patch.object(P, "_probe", return_value=(True, "answered (HTTP 200)")) as probe:
            _c, out = P.act("test_url", {}, Ctx())
        probe.assert_called_once_with("https://m.example.com/sonomill/")
        self.assertTrue(out["ok"])


class FastPathConfigTest(Base):
    def setUp(self):
        super().setUp()
        for name in ("CONFIG",):
            p = mock.patch.object(publicpath, name, self.cfg)
            p.start()
            self.addCleanup(p.stop)
        self.caddy = self.tmp / "caddy"
        self.caddy.mkdir()
        self.addCleanup(self._reset)

    def _reset(self):
        publicpath._cfg_seen["mtime"] = "never read"
        publicpath._refresh()

    def write(self, fast):
        self.cfg.write_text(json.dumps({"fast_path": fast}), encoding="utf-8")
        publicpath._cfg_seen["mtime"] = "changed"            # mtime can repeat within a second on some file systems

    def test_defaults_are_the_original_layout(self):
        self.write({})
        publicpath._refresh()
        self.assertEqual(str(publicpath.CADDY), r"C:\caddy")
        self.assertEqual(publicpath.LOCAL_PORT, 8443)
        self.assertTrue(publicpath.ENABLED)

    def test_folder_host_and_port_come_from_config(self):
        self.write({"caddy_dir": str(self.caddy), "host": "music.example.net", "local_port": 9443})
        self.assertEqual(publicpath._host(), "music.example.net")
        self.assertEqual(publicpath.FLAG, self.caddy / "direct-on.flag")
        self.assertEqual(publicpath.port(), 9443)              # no public-port.txt yet: the local port

    def test_duckdns_file_still_works(self):
        (self.caddy / "duckdns.domain").write_text("myname\n", encoding="utf-8")
        self.write({"caddy_dir": str(self.caddy)})
        self.assertEqual(publicpath._host(), "myname.duckdns.org")

    def test_switched_off_means_no_host_and_the_redirect_goes_off(self):
        (self.caddy / "duckdns.domain").write_text("myname\n", encoding="utf-8")
        (self.caddy / "Caddyfile").write_text("", encoding="utf-8")
        (self.caddy / "logs").mkdir()
        self.write({"caddy_dir": str(self.caddy), "enabled": False})
        self.assertIsNone(publicpath._host())
        self.assertFalse(publicpath.status()["configured"])
        (self.caddy / "direct-on.flag").write_text("x", encoding="ascii")
        r = publicpath.sync_flag()
        self.assertFalse(r["on"])
        self.assertEqual(r["error"], "switched off")
        self.assertFalse((self.caddy / "direct-on.flag").exists())
        self.assertIn("switched off", publicpath.set_port(20000)["message"])

    def test_env_wins(self):
        self.write({"enabled": True, "caddy_dir": str(self.caddy), "host": "a.example.net"})
        with mock.patch.dict(os.environ, {"SONO_FAST_ENABLED": "off"}):
            publicpath._cfg_seen["mtime"] = "changed"
            self.assertIsNone(publicpath._host())


if __name__ == "__main__":
    unittest.main()

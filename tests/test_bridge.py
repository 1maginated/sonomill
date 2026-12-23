r"""Roadmap 51 step 2 (21 Dec 2026): Connect puts the Sonomill Bridge plugin into Navidrome and points it at Sonomill
(sonomill/ops/bridge.py, dashboard/panels/bridge.py, Settings > Navidrome plugin). The calls were checked against a real
Navidrome 0.65.0; here a fake Navidrome answers the same way.
    python -m unittest tests.test_bridge -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "dashboard"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.settings import admin_setup as A  # noqa: E402
from sonomill.ops import bridge  # noqa: E402

PLUGIN = b"PK fake ndp " * 50


class FakeNavidrome:
    """Navidrome 0.65's /api/plugin: lists what is in the plugins folder after a rescan; PUT changes only the fields sent."""

    def __init__(self, folder, plugins_on=True, record=None):
        self.folder, self.plugins_on, self.calls = Path(folder), plugins_on, []
        self.rec = record

    def _check(self):
        if not self.plugins_on:
            raise RuntimeError("GET /api/plugin -> HTTP 404")

    def plugins(self):
        self.calls.append("list")
        self._check()
        return [dict(self.rec)] if self.rec else []

    def rescan_plugins(self):
        self.calls.append("rescan")
        self._check()
        f = self.folder / "sonomill.ndp"
        if f.is_file():
            sha = bridge.sha256(f)
            if self.rec:
                self.rec["sha256"] = sha
            else:
                self.rec = {"id": "sonomill", "path": str(f), "enabled": False, "sha256": sha}
        return {}

    def update_plugin(self, pid, body):
        self.calls.append(("put", dict(body)))
        assert pid == "sonomill"
        self.rec.update(body)
        return dict(self.rec)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.nav, self.nd = t / "home", t / "navidrome-data"
        (self.nav / "navidrome-plugin" / "dist").mkdir(parents=True)
        (self.nav / "navidrome-plugin" / "dist" / "sonomill.ndp").write_bytes(PLUGIN)
        self.nd.mkdir()
        self.env = {"SONO_LISTEN_BIND": "100.70.1.2"}
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def kw(self, **extra):
        return dict(nav=self.nav, nd_data=self.nd, env=self.env, **extra)

    def connect(self, api):
        return bridge.connect(api, log=self.logs.append, **self.kw())

    def status(self, api, **extra):
        return bridge.status(api, **self.kw(**extra))


class Connect(Base):
    def test_fresh_navidrome_gets_the_file_the_addresses_the_token_and_is_switched_on(self):
        api = FakeNavidrome(self.nd / "plugins")
        self.assertEqual(self.status(api)["state"], "off")
        ok, msg = self.connect(api)
        self.assertTrue(ok, msg)
        self.assertEqual((self.nd / "plugins" / "sonomill.ndp").read_bytes(), PLUGIN)
        self.assertIn("rescan", api.calls)
        cfg = json.loads(api.rec["config"])
        token = (self.nav / "listen-receiver-plugin.token").read_text().strip()
        self.assertEqual(cfg, {"event_url": "http://100.70.1.2:8766/plugin", "similar_url": "http://100.70.1.2:8766/similar",
                               "auth_token": token})
        self.assertTrue(api.rec["allUsers"])
        self.assertTrue(api.rec["enabled"])
        self.assertEqual(self.status(api)["state"], "on")

    def test_a_second_connect_changes_nothing(self):
        api = FakeNavidrome(self.nd / "plugins")
        self.connect(api)
        api.calls.clear()
        ok, msg = self.connect(api)
        self.assertTrue(ok)
        self.assertIn("Already connected", msg)
        self.assertFalse([c for c in api.calls if c != "list"])

    def test_admin_settings_and_ticked_listeners_are_kept(self):
        (self.nd / "plugins").mkdir()
        (self.nd / "plugins" / "sonomill.ndp").write_bytes(PLUGIN)
        rec = {"id": "sonomill", "enabled": False, "sha256": bridge.sha256(self.nd / "plugins" / "sonomill.ndp"),
               "users": '["alice"]', "config": json.dumps({"skip_threshold_percent": 30, "event_url": "http://old/plugin"})}
        api = FakeNavidrome(self.nd / "plugins", record=rec)
        ok, _ = self.connect(api)
        self.assertTrue(ok)
        cfg = json.loads(api.rec["config"])
        self.assertEqual(cfg["skip_threshold_percent"], 30)
        self.assertEqual(cfg["event_url"], "http://100.70.1.2:8766/plugin")
        self.assertNotIn("allUsers", api.rec)
        self.assertNotIn("rescan", api.calls)            # the same file was already there

    def test_an_older_copy_is_replaced_and_stays_on(self):
        (self.nd / "plugins").mkdir()
        (self.nd / "plugins" / "sonomill.ndp").write_bytes(b"old plugin")
        api = FakeNavidrome(self.nd / "plugins", record={"id": "sonomill", "enabled": True, "allUsers": True,
                                                         "sha256": bridge.sha256(self.nd / "plugins" / "sonomill.ndp")})
        self.assertEqual(self.status(api)["state"], "outdated")
        ok, _ = self.connect(api)
        self.assertTrue(ok)
        self.assertEqual((self.nd / "plugins" / "sonomill.ndp").read_bytes(), PLUGIN)
        self.assertEqual(self.status(api)["state"], "on")

    def test_read_only_navidrome_folder_says_to_copy_by_hand(self):
        api = FakeNavidrome(self.nd / "plugins")
        with mock.patch.object(bridge.shutil, "copyfile", side_effect=PermissionError("read-only")):
            ok, msg = self.connect(api)
        self.assertFalse(ok)
        self.assertIn("Copy sonomill.ndp", msg)
        self.assertFalse([c for c in api.calls if isinstance(c, tuple)])

    def test_plugins_off_in_navidrome(self):
        api = FakeNavidrome(self.nd / "plugins", plugins_on=False)
        ok, msg = self.connect(api)
        self.assertFalse(ok)
        self.assertIn("switched off", msg)
        self.assertEqual(self.status(api, version="0.65.0 (b2debbb3)")["state"], "plugins_off")
        s = self.status(api, version="0.58.0 (abc)")
        self.assertEqual(s["state"], "too_old")
        self.assertIn("0.64", s["sentence"])

    def test_no_built_plugin_in_this_install(self):
        (self.nav / "navidrome-plugin" / "dist" / "sonomill.ndp").unlink()
        api = FakeNavidrome(self.nd / "plugins")
        self.assertEqual(self.status(api)["state"], "missing")
        self.assertFalse(self.connect(api)[0])
        self.assertEqual(api.calls, [])


class Addresses(unittest.TestCase):
    def test_docker_uses_the_receiver_service(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(bridge.receiver_base(t, {"SONO_RECEIVER_URL": "http://receiver:8766/"}), "http://receiver:8766")

    def test_the_running_receiver_wins_over_config(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "digest").mkdir()
            (Path(t) / "digest" / "listen-receiver-status.json").write_text(json.dumps({"bind": "100.64.0.19"}))
            self.assertEqual(bridge.receiver_base(t, {}, "127.0.0.1"), "http://100.64.0.19:8766")

    def test_the_status_file_bind_carries_its_port(self):
        """21 Dec 2026 testing, finding D: the receiver writes "host:port"; Connect saved http://[host:port]:8766."""
        cases = {"100.64.0.19:8766": "http://100.64.0.19:8766", "127.0.0.1:9000": "http://127.0.0.1:9000",
                 "[fd7a:115c::5]:8766": "http://[fd7a:115c::5]:8766", "fd7a:115c::5": "http://[fd7a:115c::5]:8766",
                 "0.0.0.0:8766": "http://127.0.0.1:8766", "receiver:8766": "http://receiver:8766"}
        for bind, want in cases.items():
            with self.subTest(bind=bind), tempfile.TemporaryDirectory() as t:
                (Path(t) / "digest").mkdir()
                (Path(t) / "digest" / "listen-receiver-status.json").write_text(json.dumps({"bind": bind}))
                self.assertEqual(bridge.receiver_base(t, {}, "127.0.0.1"), want)
                self.assertNotIn("]:8766]", bridge.receiver_base(t, {}, "127.0.0.1"))

    def test_listening_everywhere_means_this_computer(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(bridge.receiver_base(t, {"SONO_LISTEN_BIND": "0.0.0.0"}), "http://127.0.0.1:8766")
            self.assertEqual(bridge.receiver_base(t, {}, "127.0.0.1"), "http://127.0.0.1:8766")

    def test_status_never_makes_the_token(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(bridge.plugin_token(t, create=False), "")
            self.assertFalse((Path(t) / bridge.TOKEN_NAME).exists())


_spec = importlib.util.spec_from_file_location("panel_bridge_test", ROOT / "dashboard" / "panels" / "bridge.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)


class Ctx:
    def __init__(self, local=True):
        self.is_local, self.is_tailnet, self.proxied, self.logs = local, False, False, []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise RuntimeError("confirm: " + sentence)

    def log(self, m):
        self.logs.append(m)


class Panel(unittest.TestCase):
    def test_token_never_reaches_the_page(self):
        s = {"state": "on", "title": "Connected", "sentence": "x", "auth_token": "secret", "event_url": "http://a/plugin"}
        with mock.patch.object(bridge, "status", return_value=s):
            out = P.get()
        self.assertNotIn("secret", json.dumps(out))
        self.assertEqual(out["status"], "ok")

    def test_connect_asks_first_and_only_from_a_trusted_place(self):
        with mock.patch.object(bridge, "status", return_value={"state": "off", "sentence": "x"}), \
                mock.patch.object(bridge, "connect", return_value=(True, "Connected.")) as con:
            self.assertEqual(P.act("connect", {}, Ctx(local=False))[0], 403)
            with self.assertRaises(RuntimeError):
                P.act("connect", {}, Ctx())
            con.assert_not_called()
            code, out = P.act("connect", {"confirmed": True}, Ctx())
        self.assertEqual(code, 200)
        self.assertTrue(out["ok"])

    def test_nothing_to_connect_explains_why(self):
        with mock.patch.object(bridge, "status", return_value={"state": "plugins_off", "sentence": "Turn them on."}):
            code, out = P.act("connect", {"confirmed": True}, Ctx())
        self.assertEqual(code, 400)
        self.assertEqual(out["error"], "Turn them on.")


class GetStarted(unittest.TestCase):
    def test_later_step_links_the_page(self):
        step = {s[0]: s for s in A.STEPS}["bridge"]
        self.assertEqual(step[1], A.LATER)
        self.assertEqual(step[4], "settings/bridge")
        out = {s["id"]: s for s in A.evaluate({}, {})}
        self.assertEqual(out["bridge"]["status"], "later")


class InstantMix(Base):
    """23 Dec 2026: Navidrome only asks Sonomill for Instant Mix when "sonomill" is one of its agents, and says nothing when it isn't."""
    NOW = 1_800_000_000

    def ask(self, docker=False, **row):
        f = self.nav / "digest" / "instant-mix.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(row), encoding="utf-8") if row else f.unlink(missing_ok=True)
        return bridge.instant_mix(self.nav, docker, now=self.NOW, sound=True)

    def test_without_sound_data_it_promises_nothing(self):
        """A new install has no sound vectors, so the advice about Navidrome's agents would lead nowhere."""
        d = bridge.instant_mix(self.nav, True, now=self.NOW, sound=False)
        self.assertEqual((d["works"], d["how"], d["code"]), (False, "", ""))
        self.assertIn("other sources", d["sentence"])
        with mock.patch.object(bridge, "_paths", lambda: mock.Mock(AI=str(self.nav))):
            self.assertFalse(bridge.has_sound_data())
            (self.nav / "embed-cache").mkdir()
            (self.nav / "embed-cache" / "full-clap_general.npz").write_bytes(b"x")
            self.assertTrue(bridge.has_sound_data())

    def test_says_whether_navidrome_really_asks(self):
        good = self.ask(asked=self.NOW - 100, answered=self.NOW - 7300, songs=20)
        self.assertEqual((good["works"], good["how"]), (True, ""))
        self.assertIn("2 hours ago", good["sentence"])
        empty = self.ask(asked=self.NOW - 100)
        self.assertEqual((empty["works"], empty["how"]), (False, ""))
        self.assertIn("1 minute ago", empty["sentence"])
        for row in ({}, {"asked": self.NOW - 40 * 86400, "answered": self.NOW - 40 * 86400}, {"asked": "x"}):
            never = self.ask(**row)
            self.assertFalse(never["works"])
            self.assertEqual(never["code"], bridge.AGENTS_LINE)

    def test_docker_gets_its_own_way(self):
        d = self.ask(docker=True)
        self.assertEqual(d["code"], "docker compose up -d --no-deps navidrome")
        self.assertNotIn("navidrome.toml", d["how"])
        self.assertIn("ND_AGENTS=" + bridge.AGENTS, d["how"])

    def test_docker_installs_ask_sonomill_first(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('ND_AGENTS: "${SONO_ND_AGENTS:-%s}"' % bridge.AGENTS, compose)
        self.assertTrue(bridge.AGENTS.startswith("sonomill,"))
        self.assertIn("SONO_ND_AGENTS=" + bridge.AGENTS, (ROOT / ".env.example").read_text(encoding="utf-8"))

    def test_the_status_carries_it(self):
        api = FakeNavidrome(self.nd / "plugins")
        self.connect(api)
        with mock.patch.object(bridge, "has_sound_data", return_value=True):
            self.assertIn("hasn't asked", self.status(api)["instant_mix"]["sentence"])


if __name__ == "__main__":
    unittest.main()

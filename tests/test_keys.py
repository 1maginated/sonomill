r"""Services and keys (2 Dec 2026): every install brings its own keys and contact; the dashboard never shows a saved key.
Everything runs in a temp folder; the real keys.secrets.json, config.json and key files are never read.
    python -m unittest tests.test_keys -v
"""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import sonokeys as K  # noqa: E402

SECRET = "abcdefghijklmnopqrstuvwxyz123456"
ENV_KEYS = ["SONO_" + k.upper() for k in K.SERVICES] + ["SONO_YTDLP_COOKIES"]


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.cfg = self.dir / "config.json"
        self.cfg.write_text("{}", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env.update(SONO_CONFIG=str(self.cfg), SONO_KEYS_FILE=str(self.dir / "keys.secrets.json"))
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.nav = mock.patch.object(K, "_nav", return_value=self.dir)
        self.nav.start()

    def tearDown(self):
        self.nav.stop()
        self.env.stop()
        self.td.cleanup()


class Store(_Tmp):
    def test_nothing_is_preset(self):
        for name in K.SERVICES:
            self.assertEqual(K.lookup(name), ("", ""), name)
        self.assertEqual(K.user_agent(), "Sonomill/%s ( %s )" % (K.VERSION, K.PROJECT_URL))
        self.assertEqual(K.llm_headers("http://anything/v1/chat/completions"), {})

    def test_precedence_env_settings_legacy(self):
        (self.dir / "lastfm.key").write_text("legacy-key\n", encoding="utf-8")
        self.assertEqual(K.lookup("lastfm_api_key"), ("legacy-key", "older key file"))
        K.set_value("lastfm_api_key", SECRET)
        self.assertEqual(K.lookup("lastfm_api_key"), (SECRET, "settings"))
        with mock.patch.dict(os.environ, {"SONO_LASTFM_API_KEY": "from-env"}):
            self.assertEqual(K.lookup("lastfm_api_key"), ("from-env", "env"))
        K.clear("lastfm_api_key")
        self.assertEqual(K.lookup("lastfm_api_key")[1], "older key file")

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_store_is_private(self):
        K.set_value("lastfm_api_key", SECRET)
        self.assertEqual(os.stat(K.store_file()).st_mode & 0o777, 0o600)

    def test_status_never_has_the_secret(self):
        K.set_value("lastfm_api_key", SECRET)
        K.set_value("musicbrainz_contact", "someone@example.org")
        dump = json.dumps(K.status())
        self.assertNotIn(SECRET, dump)
        self.assertIn("3456", dump)
        self.assertNotIn("someone@", dump)
        row = {r["id"]: r for r in K.status()}["lastfm_api_key"]
        self.assertEqual((row["set"], row["source"]), (True, "settings"))

    def test_status_hides_owner_only_rows(self):
        ids = {r["id"] for r in K.status(include_local=False)}
        self.assertNotIn("immich_api_key", ids)
        self.assertIn("lastfm_api_key", ids)

    def test_validation(self):
        for name, bad in (("lastfm_api_key", "two\nlines"), ("lastfm_api_key", "has space"), ("lastfm_api_key", "x" * 600),
                          ("musicbrainz_contact", "not a contact"), ("musicbrainz_contact", "a@b.c) evil (x"), ("nope", "x")):
            with self.assertRaises(ValueError, msg=(name, bad)):
                K.set_value(name, bad)
        self.assertEqual(K.set_value("musicbrainz_contact", " https://example.org/me "), "https://example.org/me")

    def test_contact_goes_in_user_agent(self):
        K.set_value("musicbrainz_contact", "me@example.org")
        self.assertEqual(K.user_agent("lyrics"), "Sonomill-lyrics/%s ( me@example.org )" % K.VERSION)

    def test_config_contact_and_no_contact(self):
        self.cfg.write_text(json.dumps({"sources": {"musicbrainz_contact": "no-contact"}}), encoding="utf-8")
        self.assertEqual(K.get("musicbrainz_contact"), "")
        self.cfg.write_text(json.dumps({"sources": {"musicbrainz_contact": "cfg@example.org"}}), encoding="utf-8")
        self.assertEqual(K.lookup("musicbrainz_contact"), ("cfg@example.org", "config.json"))

    def test_ai_key_goes_only_to_the_configured_service(self):
        K.set_value("ai_api_key", SECRET)
        with mock.patch("sonopaths.llm_base", return_value="https://openrouter.example/api/v1"):
            self.assertEqual(K.llm_headers("https://openrouter.example/api/v1/chat/completions"), {"Authorization": "Bearer " + SECRET})
            self.assertEqual(K.llm_headers("http://192.168.1.20:1234/v1/chat/completions"), {})
            self.assertEqual(K.llm_headers("https://openrouter.example.evil/v1"), {})


class _Ctx:
    def __init__(self, proxied):
        self.proxied, self.user, self.logs = proxied, "admin2" if proxied else "owner", []

    def need_confirm(self, body, sentence):
        if body.get("confirmed") is not True:
            raise _Confirm(sentence)

    def log(self, msg):
        self.logs.append(msg)


class _Confirm(Exception):
    pass


class Panel(_Tmp):
    def setUp(self):
        super().setUp()
        import keys as P
        self.P = P
        self.cfgp = mock.patch.object(P, "_cfg_path", return_value=self.cfg)
        self.cfgp.start()

    def tearDown(self):
        self.cfgp.stop()
        super().tearDown()

    def test_set_list_clear_never_echo_or_log_the_key(self):
        owner = _Ctx(False)
        code, res = self.P.act("set", {"id": "lastfm_api_key", "value": SECRET}, owner)
        self.assertEqual(code, 200)
        code, res2 = self.P.act("list", {}, owner)
        for blob in (res, res2, owner.logs, self.P.get()):
            self.assertNotIn(SECRET, json.dumps(blob))
        with self.assertRaises(_Confirm):
            self.P.act("clear", {"id": "lastfm_api_key"}, owner)
        code, res = self.P.act("clear", {"id": "lastfm_api_key", "confirmed": True}, owner)
        self.assertEqual((code, res["row"]["set"]), (200, False))

    def test_admin_cannot_touch_owner_only_or_cookies(self):
        admin = _Ctx(True)
        self.assertEqual(self.P.act("set", {"id": "immich_api_key", "value": SECRET}, admin)[0], 400)
        self.assertEqual(self.P.act("cookie", {"id": "ytdlp_cookies", "value": "/etc/passwd"}, admin)[0], 400)
        code, res = self.P.act("list", {}, admin)
        self.assertFalse(res["owner"])
        self.assertNotIn("immich_api_key", {r["id"] for r in res["rows"]})
        self.assertTrue(all("value" not in r for r in res["cookies"]))
        self.assertEqual(self.P.act("set", {"id": "lastfm_api_key", "value": SECRET}, admin)[0], 200)

    def test_env_wins_and_is_not_overwritten(self):
        with mock.patch.dict(os.environ, {"SONO_LASTFM_API_KEY": "from-env"}):
            code, res = self.P.act("set", {"id": "lastfm_api_key", "value": SECRET}, _Ctx(False))
        self.assertEqual(code, 400)
        self.assertIn("SONO_LASTFM_API_KEY", res["error"])

    def test_owner_sets_cookie_path_in_config(self):
        self.cfg.write_text(json.dumps({"sources": {"soundcloud": True}, "nav": "x"}), encoding="utf-8")
        code, res = self.P.act("cookie", {"id": "soundcloud_cookies", "value": "/home/me/sc.txt"}, _Ctx(False))
        self.assertEqual(code, 200)
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        self.assertEqual(cfg["sources"], {"soundcloud": True, "soundcloud_cookies": "/home/me/sc.txt"})
        self.assertEqual(cfg["nav"], "x")
        self.assertEqual(self.P.act("cookie", {"id": "soundcloud_cookies", "value": "a\nb"}, _Ctx(False))[0], 400)


class AgentcoreNames(unittest.TestCase):
    """The backend key helper must not replace agentcore's token check _auth(headers) (found on the live server, 2 Dec 2026)."""

    def test_token_check_and_backend_auth_are_separate(self):
        import ast
        tree = ast.parse((ROOT / "dashboard" / "agentcore.py").read_text(encoding="utf-8"))
        defs = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
        self.assertEqual(len(defs), len(set(defs)), "a top-level function is defined twice")
        auth = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_auth")
        self.assertEqual([a.arg for a in auth.args.args], ["headers"])


class NoBuiltInContact(unittest.TestCase):
    """The shipped files carry no personal contact, key or default that points at someone's account."""

    def test_example_config(self):
        cfg = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["sources"]["musicbrainz_contact"], "")

    def test_extsources_user_agent_uses_sonokeys(self):
        import extsources as E
        with mock.patch.object(K, "get", return_value=""):
            self.assertIn(K.PROJECT_URL, E._user_agent({"musicbrainz_contact": "no-contact"}))
            self.assertIn("me@example.org", E._user_agent({"musicbrainz_contact": "me@example.org"}))


if __name__ == "__main__":
    unittest.main()

r"""Services and keys say whether each key works (19 Dec 2026, roadmap 61; owner's notes: "it should only be green if Sonomill
can ping the service"). Every call goes to a fake; nothing here reaches the network, and the store is a temp file.
    python -m unittest tests.test_keytest -v
"""
import json, os, sys, tempfile, unittest, urllib.parse
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for p in (ROOT / "dashboard", ROOT / "dashboard" / "panels"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sonomill.core import sonokeys as K  # noqa: E402
from sonomill.ops import health_alerts  # noqa: E402
from sonomill.settings import keytest as T  # noqa: E402

HEX = "0123456789abcdef0123456789abcdef"
ENV_KEYS = ["SONO_" + k.upper() for k in K.SERVICES] + ["SONO_YTDLP_COOKIES"]


class Fake:
    """Stands in for keytest._http: answers by host, and records every call."""
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, url, headers=None, data=None, timeout=None):
        self.calls.append(SimpleNamespace(method=method, url=url, headers=headers or {}, data=data))
        a = self.answers.get(urllib.parse.urlparse(url).hostname)
        if isinstance(a, Exception):
            raise a
        status, body = a(url) if callable(a) else a
        return status, body if isinstance(body, str) else json.dumps(body)

    def hosts(self):
        return {urllib.parse.urlparse(c.url).hostname for c in self.calls}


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
        p = mock.patch.object(health_alerts, "DELIVERY", self.dir / "alerts-delivery.json")     # a test message is recorded
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.nav.stop()
        self.env.stop()
        self.td.cleanup()


class Shapes(_Tmp):
    def test_an_app_name_is_not_a_client_id(self):
        with self.assertRaises(ValueError) as e:
            K.set_value("mal_client_id", "Sonomill")
        self.assertIn("Client ID", str(e.exception))
        self.assertEqual(K.set_value("mal_client_id", HEX), HEX)

    def test_known_shapes(self):
        for name, bad, good in (("lastfm_api_key", "shared-secret", HEX), ("cloudflare_account_id", "my account", HEX),
                                ("lidarr_api_key", HEX[:31], HEX.upper()), ("ntfy_url", "sonomill-topic", "https://ntfy.sh/sonomill-k3x9"),
                                ("lidarr_url", "localhost:8686", "http://localhost:8686"),
                                ("heartbeat_url", "hc-ping.com/abc", "https://hc-ping.com/abc")):
            with self.assertRaises(ValueError, msg=name):
                K.validate(name, bad)
            self.assertEqual(K.validate(name, good), good)


class Results(_Tmp):
    def test_a_result_counts_only_for_the_values_it_was_made_with(self):
        K.set_value("lastfm_api_key", HEX)
        K.record_test("lastfm_api_key", True, "Last.fm accepted the key.", at=100)
        row = {r["id"]: r for r in K.status()}["lastfm_api_key"]
        self.assertEqual(row["test"], {"ok": True, "why": "Last.fm accepted the key.", "at": 100})
        K.set_value("lastfm_api_key", HEX[::-1])
        self.assertIsNone({r["id"]: r for r in K.status()}["lastfm_api_key"]["test"])

    def test_pairs_share_one_result(self):
        K.set_value("cloudflare_account_id", HEX)
        K.set_value("cloudflare_ai_token", "tok_" + "x" * 36)
        K.record_test("cloudflare_ai_token", False, "Cloudflare refused the key.")
        self.assertFalse(K.last_test("cloudflare_account_id")["ok"])
        K.set_value("cloudflare_account_id", HEX[::-1])                 # either value changing makes both untested
        self.assertIsNone(K.last_test("cloudflare_ai_token"))

    def test_the_store_keeps_no_value_in_the_result(self):
        K.set_value("lastfm_api_key", HEX)
        K.record_test("lastfm_api_key", True, "ok")
        saved = json.loads((self.dir / "keys.secrets.json").read_text(encoding="utf-8"))["_tests"]["lastfm_api_key"]
        self.assertNotIn(HEX, json.dumps(saved))
        self.assertNotIn("sig", K.last_test("lastfm_api_key"))


class Testers(_Tmp):
    def test_lastfm(self):
        K.set_value("lastfm_api_key", HEX)
        bad = Fake({"ws.audioscrobbler.com": (403, {"error": 10, "message": "Invalid API key - You must be granted a valid key by last.fm"})})
        r = T.run("lastfm_api_key", http=bad)
        self.assertIs(r["ok"], False)
        self.assertIn("Invalid API key", r["why"])
        pro = Fake({"ws.audioscrobbler.com": (403, {"error": 33, "message": "Pro Required"})})
        self.assertIn("Pro subscription", T.run("lastfm_api_key", http=pro)["why"])
        good = Fake({"ws.audioscrobbler.com": (200, {"artists": {"artist": [{"name": "x"}]}})})
        self.assertIs(T.run("lastfm_api_key", http=good)["ok"], True)
        self.assertEqual(good.hosts(), {"ws.audioscrobbler.com"})
        self.assertIs({r["id"]: r for r in K.status()}["lastfm_api_key"]["test"]["ok"], True)

    def test_mal_sends_the_id_only_to_myanimelist(self):
        K.set_value("mal_client_id", HEX)
        f = Fake({"api.myanimelist.net": (401, {"error": "invalid_client", "message": "Invalid client id"})})
        r = T.run("mal_client_id", http=f)
        self.assertIs(r["ok"], False)
        self.assertIn("refused the Client ID", r["why"])
        self.assertEqual(f.calls[0].headers.get("X-MAL-CLIENT-ID"), HEX)
        self.assertEqual(f.hosts(), {"api.myanimelist.net"})
        self.assertIs(T.run("mal_client_id", http=Fake({"api.myanimelist.net": (200, {"data": []})}))["ok"], True)

    def test_acoustid_wrong_key_versus_empty_fingerprint(self):
        K.set_value("acoustid_key", "AbCdEf1234")
        f = Fake({"api.acoustid.org": (400, {"status": "error", "error": {"code": 4, "message": "invalid API key"}})})
        self.assertIs(T.run("acoustid_key", http=f)["ok"], False)
        self.assertIn(b"client=AbCdEf1234", f.calls[0].data)
        f = Fake({"api.acoustid.org": (400, {"status": "error", "error": {"code": 3, "message": "invalid fingerprint"}})})
        self.assertIs(T.run("acoustid_key", http=f)["ok"], True)
        f = Fake({"api.acoustid.org": (400, {"status": "error", "error": {"code": 21, "message": "user key required"}})})
        r = T.run("acoustid_key", http=f)                                    # from 1 January 2027
        self.assertIs(r["ok"], False)
        self.assertIn("user key", r["why"])

    def test_acoustid_user_key_needs_the_application_key(self):
        K.set_value("acoustid_user_key", "ZyXwVu9876")
        r = T.run("acoustid_user_key", http=Fake({}))
        self.assertIs(r["ok"], False)
        self.assertIn("application key", r["why"])

    def test_contact(self):
        K.set_value("musicbrainz_contact", "me@example.org")
        f = Fake({"musicbrainz.org": (200, {"artists": []})})
        self.assertIs(T.run("musicbrainz_contact", http=f)["ok"], True)
        self.assertIn("me@example.org", f.calls[0].headers["User-Agent"])
        self.assertIsNone(T.run("musicbrainz_contact", http=Fake({"musicbrainz.org": (503, "")}))["ok"])

    def test_hosted_ai_key_goes_only_to_ai_url(self):
        K.set_value("ai_api_key", "sk-" + "a" * 30)
        f = Fake({})
        r = T.run("ai_api_key", http=f)                             # no ai_url: nothing to test against, nothing sent
        self.assertIsNone(r["ok"])
        self.assertEqual(f.calls, [])
        import sonopaths
        with mock.patch.object(sonopaths, "llm_base", return_value="https://ai.example.org/v1"), \
                mock.patch.dict(sonopaths.CFG, {"ai_url": "https://ai.example.org", "ai_backend": "openai"}):
            f = Fake({"ai.example.org": (200, {"data": [{"id": "m1"}, {"id": "m2"}]})})
            r = T.run("ai_api_key", http=f)
        self.assertIs(r["ok"], True)
        self.assertEqual(f.calls[0].url, "https://ai.example.org/v1/models")
        self.assertEqual(f.calls[0].headers["Authorization"], "Bearer sk-" + "a" * 30)

    def test_cloudflare_needs_both_and_reports_its_reason(self):
        K.set_value("cloudflare_account_id", HEX)
        self.assertIsNone(T.run("cloudflare_account_id", http=Fake({}))["ok"])
        K.set_value("cloudflare_ai_token", "t" * 40)
        f = Fake({"api.cloudflare.com": (401, {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]})})
        r = T.run("cloudflare_ai_token", http=f)
        self.assertIs(r["ok"], False)
        self.assertIn("Authentication error", r["why"])
        self.assertIn("/accounts/%s/ai/" % HEX, f.calls[0].url)
        self.assertFalse(K.last_test("cloudflare_account_id")["ok"])

    def test_lidarr(self):
        K.set_value("lidarr_url", "http://localhost:8686")
        K.set_value("lidarr_api_key", HEX)
        f = Fake({"localhost": (401, "")})
        r = T.run("lidarr_api_key", http=f)
        self.assertIs(r["ok"], False)
        self.assertIn("refused the API key", r["why"])
        f = Fake({"localhost": lambda u: (200, [{"path": "/music"}] if u.endswith("rootfolder") else {"version": "2.9.6"})})
        r = T.run("lidarr_url", http=f)
        self.assertIs(r["ok"], True)
        self.assertIn("2.9.6", r["why"])

    def test_alerts_send_a_real_test_only_as_send_kind(self):
        self.assertEqual(T.kind("ntfy_url"), "send")
        self.assertEqual(T.kind("alert_webhook_url"), "send")
        self.assertEqual(T.kind("lastfm_api_key"), "auto")
        self.assertEqual(T.kind("backup_repository"), "button")
        self.assertIsNone(T.kind("unknown"))
        K.set_value("ntfy_url", "https://ntfy.sh/sonomill-k3x9")
        f = Fake({"ntfy.sh": (200, "{}")})
        self.assertIs(T.run("ntfy_url", http=f)["ok"], True)
        self.assertEqual((f.calls[0].method, f.calls[0].url), ("POST", "https://ntfy.sh/sonomill-k3x9"))
        K.set_value("alert_webhook_url", "https://discord.com/api/webhooks/1/abc")
        f = Fake({"discord.com": (204, "")})
        self.assertIs(T.run("alert_webhook_url", http=f)["ok"], True)
        self.assertIn("content", json.loads(f.calls[0].data))

    def test_unreachable_and_tester_bugs(self):
        K.set_value("heartbeat_url", "https://hc-ping.com/abc")
        r = T.run("heartbeat_url", http=Fake({"hc-ping.com": OSError("down")}))
        self.assertIs(r["ok"], False)
        self.assertIn("couldn't be reached", r["why"])
        r = T.run("heartbeat_url", http=Fake({"hc-ping.com": ValueError("bug")}))
        self.assertIsNone(r["ok"])
        self.assertIn("test itself failed", r["why"])

    def test_nothing_saved_is_not_sent(self):
        f = Fake({})
        self.assertIsNone(T.run("lastfm_api_key", http=f)["ok"])
        self.assertEqual(f.calls, [])

    def test_backup_never_makes_a_password(self):
        K.set_value("backup_repository", "/backups")
        called = []
        r = T.run("backup_repository", restic=lambda *a, **k: called.append(a))
        self.assertIsNone(r["ok"])
        self.assertEqual(called, [])
        self.assertEqual(K.get("backup_password"), "")
        K.set_value("backup_password", "pw-" + "x" * 20)
        wrong = lambda args, timeout=None: SimpleNamespace(returncode=1, stdout="", stderr="Fatal: wrong password or no key found")
        self.assertIs(T.run("backup_password", restic=wrong)["ok"], False)
        fresh = lambda args, timeout=None: SimpleNamespace(returncode=10, stdout="", stderr="repository does not exist")
        self.assertIs(T.run("backup_password", restic=fresh)["ok"], True)
        missing = mock.Mock(side_effect=FileNotFoundError("restic"))
        self.assertIsNone(T.run("backup_repository", restic=missing)["ok"])


class _Ctx:
    proxied, user, is_local = False, "owner", True

    def __init__(self):
        self.logs = []

    def need_confirm(self, body, sentence):
        pass

    def log(self, msg):
        self.logs.append(msg)


class Panel(_Tmp):
    def setUp(self):
        super().setUp()
        import keys as P
        self.P = P

    def test_test_action_and_rows(self):
        ctx = _Ctx()
        code, res = self.P.act("set", {"id": "lastfm_api_key", "value": HEX}, ctx)
        self.assertEqual(code, 200)
        self.assertEqual(res["row"]["test_kind"], "auto")
        self.assertIsNone(res["row"]["test"])
        with mock.patch.object(T, "_http", Fake({"ws.audioscrobbler.com": (403, {"error": 10, "message": "Invalid API key"})})):
            code, res = self.P.act("test", {"id": "lastfm_api_key"}, ctx)
        self.assertEqual(code, 200)
        self.assertIs(res["test"]["ok"], False)
        self.assertIn("isn't working", res["message"])
        self.assertNotIn(HEX, json.dumps(res) + " ".join(ctx.logs))
        g = self.P.get()
        self.assertEqual(g["status"], "warn")
        self.assertIn("1 not working", g["summary"])
        self.assertEqual(self.P.act("test", {"id": "nope"}, ctx)[0], 400)

    def test_page_shows_works_only_after_a_test(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "keys.js").read_text(encoding="utf-8")
        self.assertIn("'Saved, not tested'", js)
        self.assertIn("statusPill('ok', 'Works')", js)
        self.assertNotIn("statusPill('ok', 'Saved')", js)
        self.assertIn("data-test=", js)
        self.assertIn("'Send a test alert'", js)
        self.assertIn("r.row.test_kind === 'auto'", js)


if __name__ == "__main__":
    unittest.main()

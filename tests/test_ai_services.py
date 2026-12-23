r"""AI services in the order you choose (roadmap item 63, step 1). Temp config and key file only; no model server.
    python -m unittest tests.test_ai_services -v
"""
import json, os, sys, tempfile, unittest, urllib.parse
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
from sonomill.core import sonokeys as K  # noqa: E402
import sonopaths  # noqa: E402
from sonomill.models import services as S  # noqa: E402

KEY = "sk-" + "k" * 30
GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai"
OK_CHAT = (200, {"choices": [{"message": {"content": "ok"}}]})
ENV_KEYS = ["SONO_" + k.upper() for k in K.SERVICES] + ["SONO_AI_BACKEND", "SONO_AI_URL", "SONO_AI_MODEL"]


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, method, url, headers=None, data=None, timeout=None):
        self.calls.append(SimpleNamespace(method=method, url=url, headers=headers or {}, body=json.loads(data) if data else None))
        a = self.answers.get("chat" if url.endswith("/chat/completions") else urllib.parse.urlparse(url).hostname)
        if isinstance(a, Exception):
            raise a
        status, body = a
        return status, body if isinstance(body, str) else json.dumps(body)


class Base(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.dir = Path(self.td.name)
        self.cfg = self.dir / "config.json"
        self.write({})
        env = {k: v for k, v in os.environ.items() if k not in ENV_KEYS}
        env.update(SONO_CONFIG=str(self.cfg), SONO_KEYS_FILE=str(self.dir / "keys.secrets.json"))
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(K, "_nav", return_value=self.dir),
                  mock.patch.dict(sonopaths.CFG, {"ai_backend": "", "ai_url": "", "ai_model": "", "ai_host": ""})):
            p.start()
            self.addCleanup(p.stop)

    def write(self, d):
        self.cfg.write_text(json.dumps(d), encoding="utf-8")

    def read(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))

    def hosted(self, order=None, **kw):
        s = {"enabled": True, "url": GEMINI, "model": "gemini-2.5-flash"}
        s.update(kw)
        self.write({"ai_services": {"local": {"enabled": True}, "hosted": s},
                    "ai_order": order or {"default": ["local"], "genre": ["hosted", "local"]}})
        K.set_value("ai_api_key", KEY)


class Legacy(Base):
    """Without ai_services, the list is built from ai_backend / ai_url, so an install that changes nothing works as before."""

    def test_default_is_this_pc(self):
        c = S.load()
        self.assertTrue(c["legacy"])
        self.assertEqual(S.order_for("genre", c), ["local"])
        self.assertEqual(S.base("local", c), "http://127.0.0.1:1234/v1")

    def test_ollama_and_laptop_and_off(self):
        self.assertEqual(S.base("local", S.load({"ai_backend": "ollama"})), "http://127.0.0.1:11434/v1")
        self.assertEqual(S.order_for("names", S.load({"ai_backend": "laptop"})), ["worker"])
        self.assertEqual(S.chain("genre", S.load({"ai_backend": "off"})), [])

    def test_openai_backend_becomes_the_hosted_service(self):
        c = S.load({"ai_backend": "openai", "ai_url": "https://ai.example.org", "ai_model": "m1"})
        self.assertEqual(S.order_for("ask", c), ["hosted"])
        self.assertEqual(S.base("hosted", c), "https://ai.example.org/v1")     # llm_base() added /v1 to ai_url
        self.assertEqual(c["services"]["hosted"]["model"], "m1")

    def test_env_override_counts(self):
        with mock.patch.dict(sonopaths.CFG, {"ai_backend": "openai", "ai_url": "https://env.example"}):
            self.assertEqual(S.base("hosted"), "https://env.example/v1")


class Order(Base):
    def test_job_order_and_fallback(self):
        self.hosted()
        self.assertEqual([c["kind"] for c in S.chain("genre")], ["hosted", "local"])
        self.assertEqual([c["kind"] for c in S.chain("names")], ["local"])          # no own order: the default
        self.assertEqual(S.chain("genre")[0]["model"], "gemini-2.5-flash")
        self.assertTrue(S.chain("genre")[0]["cloud"])

    def test_hosted_without_key_is_skipped(self):
        self.hosted()
        K.clear("ai_api_key")
        self.assertEqual([c["kind"] for c in S.chain("genre")], ["local"])
        self.assertIn("no key", S.usable("hosted")[1])

    def test_switched_off_is_skipped(self):
        self.hosted(enabled=False)
        self.assertEqual([c["kind"] for c in S.chain("genre")], ["local"])

    def test_stop_for_today_and_daily_limit(self):
        self.hosted(daily_limit=2)
        now = 1_766_000_000
        self.assertEqual(S.refusal(401), "the service refused the key")
        self.assertIsNone(S.refusal(500))                                         # a hiccup: try again later today
        S.count("hosted", now)
        self.assertEqual(S.chain("genre", now=now)[0]["kind"], "hosted")
        S.count("hosted", now)
        self.assertEqual([c["kind"] for c in S.chain("genre", now=now)], ["local"])
        self.assertIn("2 calls", S.skip_today("hosted", now=now))
        self.assertEqual(S.chain("genre", now=now + 86400)[0]["kind"], "hosted")   # next UTC day: back
        self.assertTrue(S.stop_for_today("hosted", "the service refused the key", now + 86400))
        self.assertFalse(S.stop_for_today("hosted", "again", now + 86400))         # one alert, not one per song
        self.assertEqual([c["kind"] for c in S.chain("genre", now=now + 86400)], ["local"])
        self.assertIn("refused", S.skip_today("hosted", now=now + 86400))

    def test_local_services_have_no_limit(self):
        self.write({"ai_services": {"local": {"enabled": True, "daily_limit": 1}}, "ai_order": {"default": ["local"]}})
        for _ in range(3):
            S.count("local")
        self.assertEqual([c["kind"] for c in S.chain("genre")], ["local"])


class Keys(Base):
    def test_key_goes_only_to_its_own_service(self):
        self.hosted()
        self.assertEqual(S.headers("hosted", GEMINI + "/chat/completions"), {"Authorization": "Bearer " + KEY})
        self.assertEqual(S.headers("hosted", "https://generativelanguage.googleapis.com.evil/x"), {})
        self.assertEqual(S.headers("hosted", "http://127.0.0.1:1234/v1/chat/completions"), {})
        self.assertEqual(S.headers("local", GEMINI + "/models"), {})

    def test_sonokeys_llm_headers_follows_the_list(self):
        self.hosted()
        self.assertEqual(K.llm_headers(GEMINI + "/chat/completions"), {"Authorization": "Bearer " + KEY})
        self.assertEqual(K.llm_headers("http://127.0.0.1:1234/v1/chat/completions"), {})

    def test_key_test_calls_the_listed_service(self):
        from sonomill.settings import keytest as T
        self.hosted()
        f = Fake({"generativelanguage.googleapis.com": (200, {"data": [{"id": "models/gemini-2.5-flash"}]})})
        r = T.run("ai_api_key", http=f)
        self.assertIs(r["ok"], True)
        self.assertEqual(f.calls[0].url, GEMINI + "/models")
        self.assertEqual(f.calls[0].headers["Authorization"], "Bearer " + KEY)


class Test(Base):
    LIST = (200, {"data": [{"id": "models/gemini-2.5-flash"}]})

    def ask_model(self, answer):
        self.hosted()
        f = Fake({"generativelanguage.googleapis.com": self.LIST, "chat": answer})
        return S.test("hosted", http=f), f

    def test_a_listed_model_that_no_longer_answers_is_not_called_working(self):
        (ok, msg), _f = self.ask_model((404, [{"error": {"message": "This model is no longer available to new users."}}]))
        self.assertIs(ok, False)
        self.assertIn("pick another model name: This model is no longer available", msg)
        (ok, msg), _f = self.ask_model((503, {"error": {"message": "high demand"}}))
        self.assertIsNone(ok)
        self.assertIn("busy (error 503)", msg)
        (ok, msg), _f = self.ask_model((200, {"choices": [{"message": {"content": ""}}]}))
        self.assertIs(ok, False)
        self.assertIn("with nothing", msg)
        (ok, msg), f = self.ask_model(OK_CHAT)
        self.assertIs(ok, True)
        self.assertIn("gemini-2.5-flash answered a test question", msg)
        self.assertEqual(f.calls[1].headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(f.calls[1].body["reasoning_effort"], "none")

    def test_works_and_checks_the_model_name(self):
        self.hosted()
        f = Fake({"generativelanguage.googleapis.com": self.LIST, "chat": OK_CHAT})
        ok, msg = S.test("hosted", http=f)
        self.assertIs(ok, True)
        self.assertNotIn("check the model", msg)
        self.hosted(model="gemini-9")
        ok, msg = S.test("hosted", http=f)
        self.assertIn("doesn't list gemini-9", msg)

    def test_refused_key_gives_the_reason(self):
        self.hosted()
        f = Fake({"generativelanguage.googleapis.com": (400, [{"error": {"message": "API key not valid."}}])})
        ok, msg = S.test("hosted", http=f)
        self.assertIs(ok, False)
        self.assertIn("API key not valid", msg)
        ok, msg = S.test("hosted", http=Fake({"generativelanguage.googleapis.com": (401, {"error": {"message": "no"}})}))
        self.assertIn("refused the key", msg)

    def test_nothing_sent_without_address_or_key(self):
        f = Fake({})
        self.assertIsNone(S.test("hosted", http=f)[0])
        self.hosted()
        K.clear("ai_api_key")
        self.assertIsNone(S.test("hosted", http=f)[0])
        self.assertEqual(f.calls, [])

    def test_unreachable(self):
        ok, msg = S.test("local", http=Fake({"127.0.0.1": OSError("refused")}))
        self.assertIs(ok, False)
        self.assertIn("didn't answer", msg)


class Saving(Base):
    def test_first_change_writes_out_what_is_in_use(self):
        self.write({"ai_backend": "ollama", "other": 1})
        S.save_service("worker", {"enabled": True})
        d = self.read()
        self.assertEqual(d["other"], 1)
        self.assertEqual(d["ai_services"]["local"], {"enabled": True, "app": "ollama"})
        self.assertTrue(d["ai_services"]["worker"]["enabled"])
        self.assertEqual(d["ai_order"]["default"], ["local"])

    def test_bad_values_are_refused(self):
        for f in ({"url": "javascript:alert(1)"}, {"url": "https://a b"}, {"url": "https://user@host/v1"},
                  {"model": "x" * 200}, {"daily_limit": -1}, {"daily_limit": "many"}, {"enabled": True, "url": ""}):
            with self.assertRaises(S.Invalid, msg=f):
                S.save_service("hosted", f)
        with self.assertRaises(S.Invalid):
            S.save_service("cloud9", {})
        with self.assertRaises(S.Invalid):
            S.set_order("genre", ["local", "nope"])
        with self.assertRaises(S.Invalid):
            S.set_order("../x", ["local"])

    def test_order_set_and_cleared(self):
        self.hosted()
        self.assertEqual(S.set_order("default", ["hosted", "local", "hosted"]), ["hosted", "local"])
        S.set_order("genre", [])
        self.assertNotIn("genre", self.read()["ai_order"])
        self.assertEqual(S.order_for("genre"), ["hosted", "local"])


class Panel(Base):
    def setUp(self):
        super().setUp()
        from panels import ai_services as panel
        self.panel = panel

    def ctx(self, local=True):
        class Confirm(Exception):
            pass

        class Ctx:
            is_local, is_tailnet, proxied, user = local, False, not local, "admin2"
            def need_confirm(self, body, sentence):
                if body.get("confirmed") is not True:
                    raise Confirm(sentence)
            def log(self, msg):
                pass
        return Ctx(), Confirm

    def test_get_lists_every_service_and_job(self):
        d = self.panel.get()["data"]
        self.assertEqual([r["kind"] for r in d["services"]], list(S.KINDS))
        self.assertIn("genre", [j["id"] for j in d["jobs"]])
        self.assertTrue(all(j["sends"] for j in d["jobs"]))
        self.assertNotIn(KEY, json.dumps(d))

    def test_the_page_learns_only_whether_a_key_is_saved(self):
        def keys():
            return {r["kind"]: r["key"] for r in self.panel.get()["data"]["services"]}
        self.assertEqual((keys()["hosted"], keys()["local"]), ({"set": False, "env": False}, None))
        K.set_value("ai_api_key", KEY)
        self.assertEqual(keys()["hosted"], {"set": True, "env": False})
        self.assertNotIn(KEY[-4:], json.dumps(keys()))
        with mock.patch.dict(os.environ, SONO_AI_API_KEY="from-docker"):
            self.assertEqual(keys()["hosted"], {"set": True, "env": True})

    def test_new_hosted_address_asks_first_and_tells_the_owner(self):
        K.set_value("ai_api_key", KEY)
        ctx, Confirm = self.ctx(local=False)
        with self.assertRaises(Confirm) as e:
            self.panel.act("save", {"kind": "hosted", "url": GEMINI}, ctx)
        self.assertIn("key", str(e.exception))
        self.assertEqual(S.load()["services"]["hosted"]["url"], "")
        with mock.patch("admin_alert.notify") as n:
            code, out = self.panel.act("save", {"kind": "hosted", "url": GEMINI, "confirmed": True}, ctx)
        self.assertEqual(code, 200)
        n.assert_called_once()
        self.assertEqual(S.load()["services"]["hosted"]["url"], GEMINI)

    def test_switching_on_a_cloud_service_asks_first(self):
        self.hosted(enabled=False)
        ctx, Confirm = self.ctx()
        with self.assertRaises(Confirm):
            self.panel.act("save", {"kind": "hosted", "enabled": True}, ctx)
        self.assertEqual(self.panel.act("save", {"kind": "hosted", "enabled": True, "confirmed": True}, ctx)[0], 200)
        self.assertTrue(S.load()["services"]["hosted"]["enabled"])

    def test_order_and_errors(self):
        self.hosted()
        ctx, _ = self.ctx()
        code, out = self.panel.act("order", {"job": "names", "kinds": ["hosted", "local"]}, ctx)
        self.assertEqual(code, 200)
        self.assertIn("then", out["message"])
        self.assertEqual(self.panel.act("order", {"job": "names", "kinds": ["x"]}, ctx)[0], 400)
        self.assertEqual(self.panel.act("save", {"kind": "hosted", "url": "ftp://x"}, ctx)[0], 400)
        self.assertEqual(self.panel.act("nope", {}, ctx)[0], 400)

    def test_not_from_outside(self):
        class Out:
            is_local = is_tailnet = proxied = False
        self.assertEqual(self.panel.act("order", {"job": "default", "kinds": []}, Out())[0], 403)


if __name__ == "__main__":
    unittest.main()

r"""Genre tagging follows the AI order (roadmap 63, step 2, 21 Dec 2026): services.Chain walks "Genre tagging" in Settings >
AI models, a refused or used-up hosted key stops that service for today with one alert and the next one answers, a service
that doesn't answer is dropped for the run, and --lm-url still pins one address. No model server; HTTP is faked.
    python -m unittest tests.test_ai_order_genre -v
"""
import io, sys, unittest, urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_ai_services import Base, GEMINI, KEY  # noqa: E402
from sonomill.models import services as S  # noqa: E402


def refused(code, text=""):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(text.encode()))


# Google's own words (22 Dec 2026): the same sentence for both limits, and a retry time of seconds even for the daily one.
WORDS = ('[{"error": {"code": 429, "message": "You exceeded your current quota, please check your plan and billing details. '
         'Please retry in 34.07s.", "status": "RESOURCE_EXHAUSTED", "details": [{"quotaId": "%s-FreeTier"}, '
         '{"retryDelay": "34s"}]}}]')
DAY, MINUTE = WORDS % "GenerateRequestsPerDayPerProjectPerModel", WORDS % "GenerateRequestsPerMinutePerProjectPerModel"


class ChainTest(Base):
    def chain(self, **kw):
        self.alerts, self.lines = [], []
        return S.Chain("genre", pick_model=lambda base: "local-4b", log=self.lines.append, alert=self.alerts.append,
                       now=1_766_000_000, **kw)

    def test_first_service_answers_and_is_counted(self):
        self.hosted()
        ch = self.chain()
        seen = []
        out = ch.call(lambda svc: seen.append((svc["kind"], svc["model"], svc["headers"])) or "ok")
        self.assertEqual(out, "ok")
        self.assertEqual(seen, [("hosted", "gemini-2.5-flash", {"Authorization": "Bearer " + KEY})])
        self.assertEqual(S.today(1_766_000_000)["calls"]["hosted"], 1)

    def test_refused_key_stops_for_today_with_one_alert_and_local_answers(self):
        self.hosted()
        ch = self.chain()
        calls = []

        def fn(svc):
            calls.append(svc["kind"])
            if svc["kind"] == "hosted":
                raise refused(429, DAY)
            return svc["model"]
        self.assertEqual(ch.call(fn), "local-4b")                 # the local model, picked once, answers the same song
        self.assertEqual(calls, ["hosted", "local"])
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("This PC", self.alerts[0])
        self.assertIn("allowance is used up", S.skip_today("hosted", now=1_766_000_000))
        ch2 = self.chain()                                        # the next run today doesn't try it, or alert again
        self.assertEqual([c["kind"] for c in ch2.left], ["local"])
        self.assertEqual(self.alerts, [])

    def test_service_that_does_not_answer_is_dropped_for_the_run(self):
        self.hosted()
        ch = self.chain()
        n = []

        def fn(svc):
            n.append(svc["kind"])
            if svc["kind"] == "hosted":
                raise OSError("timed out")
            return "ok"
        ch.call(fn); ch.call(fn)
        self.assertEqual(n, ["hosted", "local", "local"])
        self.assertEqual(S.skip_today("hosted", now=1_766_000_000), "")   # not stopped for the day, only this run

    def test_a_bad_request_is_the_callers(self):
        self.hosted()
        ch = self.chain()
        with self.assertRaises(urllib.error.HTTPError):
            ch.call(lambda svc: (_ for _ in ()).throw(refused(400)))
        self.assertEqual(ch.left[0]["kind"], "hosted")

    def test_a_busy_service_hands_over_one_request_and_is_asked_again(self):
        self.hosted()
        ch = self.chain()
        busy, seen = [True], []

        def fn(svc):
            seen.append(svc["kind"])
            if svc["cloud"] and busy[0]:
                raise refused(503)
            return svc["kind"]
        self.assertEqual(ch.call(fn), "local")
        busy[0] = False
        self.assertEqual(ch.call(fn), "hosted")
        self.assertEqual(seen, ["hosted", "local", "hosted"])
        self.assertEqual(self.alerts, [])
        self.assertEqual(S.skip_today("hosted", now=1_766_000_000), "")

    def test_a_service_that_stays_busy_is_dropped_for_the_run(self):
        self.hosted()
        ch = self.chain()
        seen = []

        def fn(svc):
            seen.append(svc["kind"])
            if svc["cloud"]:
                raise S.NoAnswer("an empty answer") if len(seen) == 1 else refused(503)
            return "local"
        self.assertEqual([ch.call(fn) for _ in range(5)], ["local"] * 5)
        self.assertEqual(seen.count("hosted"), 3)
        self.assertEqual([c["kind"] for c in ch.left], ["local"])

    def test_everyone_busy_is_the_callers_and_a_busy_local_model_is_kept(self):
        self.hosted()
        ch = self.chain()
        for _ in range(5):
            with self.assertRaises(urllib.error.HTTPError):
                ch.call(lambda svc: (_ for _ in ()).throw(refused(500)))
        self.assertEqual([c["kind"] for c in ch.left], ["local"])

    def test_google_says_400_for_a_wrong_key(self):
        self.hosted()
        ch = self.chain()

        def fn(svc):
            if svc["cloud"]:
                raise refused(400, '[{"error": {"message": "API key not valid. Please pass a valid API key."}}]')
            return "local"
        self.assertEqual(ch.call(fn), "local")
        self.assertIn("refused the key", S.skip_today("hosted", now=1_766_000_000))
        self.assertEqual(len(self.alerts), 1)

    def test_wrong_model_on_the_hosted_service_is_dropped_for_the_run(self):
        self.hosted()
        ch = self.chain()
        self.assertEqual(ch.call(lambda svc: (_ for _ in ()).throw(refused(404)) if svc["cloud"] else "local"), "local")
        self.assertEqual(S.skip_today("hosted", now=1_766_000_000), "")

    def test_nothing_left(self):
        self.write({"ai_services": {"local": {"enabled": True}}, "ai_order": {"default": ["local"]}})
        ch = self.chain()
        with self.assertRaises(S.NoService):
            ch.call(lambda svc: (_ for _ in ()).throw(OSError("down")))
        self.assertFalse(ch)

    def test_hosted_without_model_and_daily_limit(self):
        self.hosted(model="")
        ch = self.chain()
        self.assertEqual(ch.call(lambda svc: svc["kind"]), "local")
        self.hosted(daily_limit=1)
        ch = self.chain()
        self.assertEqual(ch.call(lambda svc: svc["kind"]), "hosted")
        self.assertEqual(ch.call(lambda svc: svc["kind"]), "local")   # the limit is reached mid-run

    def test_gateway_gets_auto_model(self):
        self.write({"ai_services": {"freellm": {"enabled": True}}, "ai_order": {"default": ["freellm"]}})
        from sonomill.core import sonokeys as K
        K.set_value("freellm_key", "f" * 32)
        self.assertEqual(S.chain("genre")[0]["model"], "auto")


class TaggerTest(Base):
    def test_tagger_uses_the_order_and_lm_url_pins_one(self):
        from sonomill.tags import genre_tagger as G
        self.hosted()
        ch = G.ai_chain(SimpleNamespace(lm_url=None, model="auto"))
        self.assertEqual([c["kind"] for c in ch.left], ["hosted", "local"])
        ch = G.ai_chain(SimpleNamespace(lm_url=None, model="qwen3.6-35b-a3b"))     # task-wrapper.ps1 passes --model
        self.assertEqual([c["model"] for c in ch.left], ["gemini-2.5-flash", "qwen3.6-35b-a3b"])
        ch = G.ai_chain(SimpleNamespace(lm_url="http://10.0.0.5:1234/v1", model="m"))
        self.assertEqual([(c["base"], c["model"]) for c in ch.left], [("http://10.0.0.5:1234/v1", "m")])

    def test_llm_classify_sends_the_services_key_and_retries_plain(self):
        from sonomill.tags import genre_tagger as G
        from sonomill.models import chatcall
        chatcall._learned.clear()
        self.addCleanup(chatcall._learned.clear)
        sent = []

        def fake(url, body=None, headers=None, timeout=300):
            sent.append((dict(body), headers))
            if "response_format" in body:
                raise refused(400, "Unknown name \"schema\" at 'response_format'")
            return {"choices": [{"message": {"content": '{"genres": [], "confidence": 0}'}}]}
        with mock.patch.object(G, "http_json", side_effect=fake):
            G.llm_classify(GEMINI, "gemini-2.5-flash", "Title: x", {"Authorization": "Bearer " + KEY})
        self.assertEqual(sent[1][1], {"Authorization": "Bearer " + KEY})
        self.assertEqual(sent[1][0]["reasoning_effort"], "none")      # only what was refused goes, or it thinks again


if __name__ == "__main__":
    unittest.main()

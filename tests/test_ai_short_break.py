r"""A hosted service's "too many requests" (22 Dec 2026, from the live test): only a used-up daily allowance stops it for the
day. A limit per minute gives it a short break, and it is used again after. No model server, no waiting.
    python -m unittest tests.test_ai_short_break -v
"""
import io, sys, unittest, urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "dashboard"))
from test_ai_order_genre import DAY, MINUTE  # noqa: E402
from test_ai_services import OK_CHAT, Base, Fake  # noqa: E402
from sonomill.models import services as S  # noqa: E402
import askbox  # noqa: E402

NOW = 1_766_000_000


def slow(text="", headers=None):
    return urllib.error.HTTPError("u", 429, "no", headers or {}, io.BytesIO(text.encode()))


class Words(unittest.TestCase):
    def test_google_minute_and_day_differ_only_in_the_quota_name(self):
        self.assertEqual(S.short_break(slow(MINUTE)), 34)
        self.assertIsNone(S.short_break(slow(DAY)))
        self.assertIsNone(S.short_break(slow(DAY + MINUTE)))                       # both used up: the day one counts

    def test_other_services(self):
        self.assertIsNone(S.short_break(slow('{"error": {"code": "insufficient_quota"}}')))
        self.assertIsNone(S.short_break(slow("Rate limit exceeded: free-models-per-day")))
        self.assertIsNone(S.short_break(slow("Rate limit reached on requests per day (RPD): Limit 1000")))
        self.assertAlmostEqual(S.short_break(slow("on tokens per minute (TPM). Please try again in 7.66s.")), 7.66)
        self.assertAlmostEqual(S.short_break(slow("Please try again in 1m2.5s")), 62.5)
        self.assertAlmostEqual(S.short_break(slow("Please try again in 350ms.")), 0.35)
        self.assertIsNone(S.short_break(slow("Please retry in 12h41m46.3s.")))      # tomorrow, whatever it is called
        self.assertEqual(S.short_break(slow("", {"Retry-After": "20"})), 20)
        self.assertEqual(S.short_break(slow("slow down")), 0)                      # it didn't say


class Break(Base):
    def setUp(self):
        super().setUp()
        self.lines, self.alerts, self.slept, self.asked = [], [], [], []

    def chain(self, now=NOW, **kw):
        return S.Chain("genre", pick_model=lambda b: "local-4b", log=self.lines.append, alert=self.alerts.append, now=now,
                       sleep=self.slept.append, **kw)

    def fn(self, *errors):
        errors = list(errors)

        def one(svc):
            self.asked.append(svc["kind"])
            if svc["cloud"] and errors:
                raise errors.pop(0)
            return svc["kind"]
        return one

    def test_the_next_service_answers_until_the_break_is_over(self):
        self.hosted()
        ch, fn = self.chain(), self.fn(slow(MINUTE))
        self.assertEqual(ch.call(fn), "local")
        self.assertEqual(ch.call(fn), "local")                       # still on its break: not asked
        self.assertEqual(self.asked, ["hosted", "local", "local"])
        self.assertEqual(S.skip_today("hosted", now=NOW), "")
        self.assertEqual(self.alerts, [])
        self.assertEqual(len(self.lines), 1)                         # said once, not once a song
        ch.now = NOW + 36
        self.assertEqual(ch.call(fn), "hosted")
        self.assertEqual(self.chain(now=NOW + 40).call(fn), "hosted")

    def test_another_run_respects_the_break(self):
        self.hosted()
        self.chain().call(self.fn(slow(MINUTE)))
        self.asked.clear()
        self.assertEqual(self.chain(now=NOW + 10).call(self.fn()), "local")
        self.assertEqual(self.asked, ["local"])

    def test_a_background_job_waits_when_nobody_else_can_answer(self):
        self.hosted(order={"default": ["hosted"]})
        self.assertEqual(self.chain(wait=90).call(self.fn(slow(MINUTE))), "hosted")
        self.assertEqual(self.slept, [35])
        self.assertEqual(self.asked, ["hosted", "hosted"])

    def test_waiting_has_an_end(self):
        self.hosted(order={"default": ["hosted"]})
        with self.assertRaises(S.OnBreak):
            self.chain(wait=90).call(self.fn(*[slow(MINUTE) for _ in range(20)]))
        self.assertLessEqual(sum(self.slept), S.Chain.WAIT_TOTAL)
        self.assertLess(len(self.asked), 6)
        self.assertEqual(S.skip_today("hosted", now=NOW), "")

    def test_a_person_does_not_wait(self):
        self.hosted(order={"default": ["hosted"]})
        with self.assertRaises(S.OnBreak):
            self.chain().call(self.fn(slow(MINUTE)))
        self.assertEqual(self.slept, [])

    def test_breaks_grow_and_an_answer_ends_them(self):
        self.assertEqual([S.take_break("hosted", 0, NOW) for _ in range(9)],
                         [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600])
        S.count("hosted", NOW)
        self.assertEqual(S.on_break("hosted", NOW), 0)
        self.assertEqual(S.take_break("hosted", 5, NOW), 6)

    def test_a_second_refusal_after_the_wait_does_not_end_a_background_run(self):
        """Seen on the live server (22 Dec 2026): Gemini said 34 seconds, refused once more after them, and the run gave it up."""
        self.hosted(order={"default": ["hosted"]})
        self.assertEqual(self.chain(wait=90).call(self.fn(slow(MINUTE), slow(MINUTE))), "hosted")
        self.assertEqual(self.slept, [35, 60])

    def test_a_break_the_service_asks_for_grows_a_step_later(self):
        self.assertEqual([S.take_break("hosted", 34, NOW) for _ in range(5)], [35, 60, 120, 240, 480])

    def test_the_page_and_the_test_button(self):
        self.hosted()
        S.take_break("hosted", 200, NOW)
        row = next(r for r in S.status(now=NOW)["services"] if r["kind"] == "hosted")
        self.assertEqual((row["on_break"], row["skip_today"]), ("3 minutes", ""))
        models = (200, {"data": [{"id": "gemini-2.5-flash"}]})
        ok, msg = S.test("hosted", http=Fake({"generativelanguage.googleapis.com": models, "chat": (429, MINUTE)}))
        self.assertIsNone(ok)
        self.assertIn("34 seconds", msg)
        ok, _ = S.test("hosted", http=Fake({"generativelanguage.googleapis.com": models, "chat": (429, DAY)}))
        self.assertFalse(ok)
        self.assertIsNotNone(ok)
        self.assertTrue(S.test("hosted", http=Fake({"generativelanguage.googleapis.com": models, "chat": OK_CHAT}))[0])


class DayUsedUp(Base):
    """A used-up day is told as one, with the number the service gives, and lasts until the service's own day is over."""
    def setUp(self):
        super().setUp()
        p = mock.patch.object(S.sonopaths, "TZ", timezone.utc)
        p.start()
        self.addCleanup(p.stop)

    def test_the_words(self):
        google = ('{"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "quotaValue": "5"}, '
                  '{"quotaMetric": "m", "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaDimensions": '
                  '{"location": "global", "model": "x"}, "quotaValue": "20"}]}')
        for text, said in ((google, "the service allows 20 requests a day"), (DAY, "used up"),
                           ("on requests per day (RPD): Limit 1000, Used 1000", "1000 requests a day"),
                           ("Rate limit exceeded: free-models-per-day", "used up")):
            self.assertIn(said, S.used_up(slow(text)))
            self.assertNotIn("too many", S.used_up(slow(text)))
        self.assertNotIn("5", S.used_up(slow(google)))

    def ask(self, at, *errors):
        errors, asked = list(errors), []

        def one(svc):
            asked.append(svc["kind"])
            if svc["cloud"] and errors:
                raise errors.pop(0)
            return svc["kind"]
        S.Chain("genre", pick_model=lambda b: "m", log=lambda s: None, alert=self.alerts.append, now=at).call(one)
        return asked

    def test_google_is_asked_again_when_its_day_starts_not_at_midnight_utc(self):
        self.alerts = []
        self.hosted()
        day = datetime(2026, 12, 22, tzinfo=timezone.utc).timestamp()
        self.assertEqual(self.ask(day + 15 * 3600, slow(DAY)), ["hosted", "local"])
        self.assertIn("stopped until 08:00: today's allowance", S.skip_today("hosted", now=day + 16 * 3600))
        self.assertEqual(self.ask(day + 25 * 3600), ["local"])                      # a new UTC day, Google's is still the old one
        self.assertEqual(self.ask(day + 32 * 3600), ["hosted"])
        self.assertEqual(len(self.alerts), 1)

    def test_other_services_start_again_at_midnight_utc(self):
        self.assertIsNone(S._new_day("https://openrouter.ai/api/v1", NOW))
        early = datetime(2026, 12, 22, 3, tzinfo=timezone.utc).timestamp()
        self.assertEqual(S._new_day("https://%s/v1beta/openai" % S.GOOGLE, early) - early, 5 * 3600)

    def test_a_test_that_gets_an_answer_ends_the_stop(self):
        self.hosted()
        S.stop_for_today("hosted", "the service refused the key")
        models = (200, {"data": [{"id": "gemini-2.5-flash"}]})
        self.assertFalse(S.test("hosted", http=Fake({S.GOOGLE: models, "chat": (429, DAY)}))[0])
        self.assertTrue(S.skip_today("hosted"))
        self.assertTrue(S.test("hosted", http=Fake({S.GOOGLE: models, "chat": OK_CHAT}))[0])
        self.assertEqual(S.skip_today("hosted"), "")


class AskBox(Base):
    def test_this_pc_answers_during_a_break(self):
        self.hosted(order={"default": ["local"], "ask": ["hosted", "local"]})
        self.assertIsNotNone(askbox.ask_order())
        S.take_break("hosted", 30)
        self.assertIsNone(askbox.ask_order())                        # the old way, which starts this PC's model when needed
        self.hosted(order={"default": ["local"], "ask": ["hosted"]})
        with self.assertRaisesRegex(RuntimeError, "fewer requests a minute"):
            askbox.chain_llm(askbox.ask_order())([{"role": "user", "content": "ok?"}])

    def test_a_failure_is_told_in_words(self):
        for e, said in ((RuntimeError("the AI service is busy right now, try again in a minute"), "busy right now"),
                        (TimeoutError("timed out"), "took too long"), (urllib.error.URLError("no route"), "not be reached"),
                        (slow(), "error 429"), (KeyError("choices"), "could not be read")):
            text = askbox._why_no_answer(e)
            self.assertIn(said, text)
            self.assertNotRegex(text, "Error[^ ]|RuntimeError|KeyError")


if __name__ == "__main__":
    unittest.main()

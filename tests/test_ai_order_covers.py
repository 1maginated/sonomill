r"""Cover checks follow the AI order (roadmap 63, step 3, 21 Dec 2026): with a cloud service in Settings > AI models'
"Cover checks" row, the flagged covers' pictures go to it with its own key; a refused key stops it for today with one alert
and this PC's vision model checks the same cover; with nothing left the rest wait for the next run. Without a cloud service
the checks are as before. Temp covers folder (the cover review v2 fixture), a fake model server.
    python -m unittest tests.test_ai_order_covers -v
"""
import io, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
from test_ai_services import Base as ServicesBase, GEMINI, KEY  # noqa: E402
from sonomill.models import services as S  # noqa: E402
from sonomill.covers import vision as CV  # noqa: E402
from sonomill.covers import ai_review as V  # noqa: E402

LOCAL = "http://127.0.0.1:1234/v1"
PROBLEM = '{"verdict": "problem", "issues": ["hands"], "note": "six fingers"}'


def refused(code):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(b""))


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, body):
        self.calls.append((url, body["model"]))
        for start, a in self.answers.items():
            if url.startswith(start):
                if isinstance(a, Exception):
                    raise a
        return {"choices": [{"message": {"content": PROBLEM}}]}


class CoversOrder(ServicesBase):
    def setUp(self):
        super().setUp()
        try:
            import mutagen  # noqa: F401
            from test_cover_review_v2 import Base as CoverBase
        except ImportError:
            self.skipTest("mutagen is not installed")
        self.cb = CoverBase()
        self.cb.setUp()
        self.addCleanup(self.cb.doCleanups)
        self.cov = self.cb.cov
        self.alerts = []
        for p in (mock.patch.object(CV, "_alert", lambda t: self.alerts.append(t)),
                  mock.patch.object(CV, "text_in_painted", return_value=0)):
            p.start()
            self.addCleanup(p.stop)

    def run_checks(self, fake, ids=("r1", "r2")):
        order = CV.covers_order(LOCAL, "test-vlm", log=lambda *_: None)
        return CV.run(self.cov, ids=list(ids), post=fake, cfg={"cover_vision_model": "test-vlm"}, base=LOCAL,
                      order=order, log=lambda *_: None)

    def test_no_cloud_service_keeps_the_old_way(self):
        self.write({"ai_services": {"local": {"enabled": True}}, "ai_order": {"default": ["local"]}})
        self.assertIsNone(CV.covers_order(LOCAL, "test-vlm"))

    def test_hosted_checks_the_pictures_with_its_key(self):
        self.hosted(order={"default": ["local"], "covers": ["hosted", "local"]})
        sent = []
        real = CV.ask

        def ask(jpeg, model, base, timeout=180, post=None, headers=None, cloud=False):
            sent.append((base, model, (headers or {}).get("Authorization")))
            return real(jpeg, model, base, timeout, post, headers, cloud)
        fake = Fake({})
        with mock.patch.object(CV, "ask", ask):
            s = self.run_checks(fake)
        self.assertEqual(s["asked"], 2)
        self.assertEqual(sent[0], (GEMINI, "gemini-2.5-flash", "Bearer " + KEY))
        self.assertEqual(V.load_notes(self.cov)["r1"]["vision"]["model"], "gemini-2.5-flash")
        self.assertEqual(S.today()["calls"]["hosted"], 2)

    def test_refused_key_stops_today_and_this_pc_checks_the_same_cover(self):
        self.hosted(order={"default": ["local"], "covers": ["hosted", "local"]})
        fake = Fake({GEMINI: refused(402)})
        s = self.run_checks(fake)
        self.assertEqual(fake.calls, [(GEMINI + "/chat/completions", "gemini-2.5-flash"),
                                      (LOCAL + "/chat/completions", "test-vlm"), (LOCAL + "/chat/completions", "test-vlm")])
        self.assertEqual(s["asked"], 2)
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("allowance is used up", S.skip_today("hosted"))

    def test_busy_service_hands_the_cover_over_or_leaves_it_for_next_time(self):
        self.hosted(order={"default": ["local"], "covers": ["hosted", "local"]})
        s = self.run_checks(Fake({GEMINI: refused(503)}))
        self.assertEqual(s["asked"], 2)
        self.assertEqual(V.load_notes(self.cov)["r1"]["vision"]["model"], "test-vlm")
        self.hosted(order={"default": ["local"], "covers": ["hosted"]})
        s = self.run_checks(Fake({GEMINI: refused(503)}), ids=("r2",))
        self.assertEqual((s["asked"], s["no_answer"]), (0, 1))

    def test_nothing_left_leaves_the_rest_for_next_time(self):
        self.hosted(order={"default": ["local"], "covers": ["hosted"]})
        fake = Fake({GEMINI: refused(401)})
        s = self.run_checks(fake)
        self.assertEqual(s["asked"], 0)
        self.assertNotIn("vision", V.load_notes(self.cov).get("r1", {}))


if __name__ == "__main__":
    unittest.main()

r"""The Ask box follows the AI order (roadmap 63, step 3, 21 Dec 2026): with a cloud service first in Settings > AI models'
"Ask box" row, the question goes to it, a refused key stops it for today with one alert and this PC's model answers the
same question, an empty answer moves on, and all of it stays inside the Admin tab's time. Without a cloud service first
the Ask box is as before. No model server; HTTP is faked.
    python -m unittest tests.test_ai_order_ask -v
"""
import io, json, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT))
from test_ai_services import Base, GEMINI, KEY  # noqa: E402
from sonomill.models import services as S  # noqa: E402
import askbox  # noqa: E402

MSGS = [{"role": "user", "content": "is the backup ok?"}]


def refused(code):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(b""))


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Server:
    """Stands in for urlopen: answers by address; records (address, model, key)."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, req, timeout=0):
        body = json.loads(req.data)
        self.calls.append((req.full_url, body["model"], req.get_header("Authorization") or "", round(timeout)))
        for start, a in self.answers.items():
            if req.full_url.startswith(start):
                if isinstance(a, Exception):
                    raise a
                return Resp(json.dumps({"choices": [{"message": {"content": a}}]}).encode())
        return Resp(json.dumps({"choices": [{"message": {"content": "Backup ran at 02:30."}}]}).encode())


class Ask(Base):
    def setUp(self):
        super().setUp()
        self.alerts = []
        p = mock.patch.object(askbox, "_alert", lambda t: self.alerts.append(t))
        p.start()
        self.addCleanup(p.stop)

    def order(self, row):
        self.hosted(order={"default": ["local"], "ask": row})

    def test_no_cloud_first_keeps_the_old_way(self):
        self.write({"ai_services": {"local": {"enabled": True}}, "ai_order": {"default": ["local"]}})
        self.assertIsNone(askbox.ask_order())
        self.order(["local", "hosted"])                       # this PC first: the old way, LM Studio started when needed
        self.assertIsNone(askbox.ask_order())

    def test_hosted_answers_with_its_key(self):
        self.order(["hosted", "local"])
        srv = Server({})
        with mock.patch.object(askbox.urllib.request, "urlopen", srv):
            text = askbox.chain_llm(askbox.ask_order(pick_model=lambda b: "local-4b"), timeout=50)(MSGS)
        self.assertEqual(text, "Backup ran at 02:30.")
        self.assertEqual(srv.calls[0][:3], (GEMINI + "/chat/completions", "gemini-2.5-flash", "Bearer " + KEY))
        self.assertEqual(S.today()["calls"]["hosted"], 1)

    def test_refused_key_stops_today_and_this_pc_answers(self):
        self.order(["hosted", "local"])
        srv = Server({GEMINI: refused(401)})
        with mock.patch.object(askbox.urllib.request, "urlopen", srv):
            askbox.chain_llm(askbox.ask_order(pick_model=lambda b: "local-4b"), timeout=50)(MSGS)
        self.assertEqual([(c[1], c[2]) for c in srv.calls], [("gemini-2.5-flash", "Bearer " + KEY), ("local-4b", "")])
        self.assertEqual(len(self.alerts), 1)
        self.assertTrue(S.skip_today("hosted"))
        self.assertIsNone(askbox.ask_order())                 # hosted stopped: the old way again until tomorrow

    def test_empty_answer_moves_on(self):
        self.order(["hosted", "local"])
        srv = Server({GEMINI: "<think>hmm</think>"})
        with mock.patch.object(askbox.urllib.request, "urlopen", srv):
            text = askbox.chain_llm(askbox.ask_order(pick_model=lambda b: "local-4b"), timeout=50)(MSGS)
        self.assertEqual(text, "Backup ran at 02:30.")
        self.assertEqual(len(srv.calls), 2)

    def test_time_is_shared_and_none_answering_shows_the_facts(self):
        self.order(["hosted", "local"])
        t = [1000.0]
        srv = Server({GEMINI: OSError("timed out"), "http": OSError("down")})

        def slow(req, timeout=0):
            t[0] += 30
            return srv(req, timeout)
        with mock.patch.object(askbox.urllib.request, "urlopen", slow):
            llm = askbox.chain_llm(askbox.ask_order(pick_model=lambda b: "local-4b"), timeout=50, clock=lambda: t[0])
            with self.assertRaises(RuntimeError):
                llm(MSGS)
        self.assertEqual([c[3] for c in srv.calls], [50, 20])  # the second service gets only what is left

        ctx = askbox.Context(snapshot=lambda: {}, panels=lambda: [], panel=lambda p: {}, runs=lambda: {}, models=lambda: {})
        out = askbox.ask("is the backup ok?", [], ctx, llm=lambda m: (_ for _ in ()).throw(RuntimeError("no AI service in the order answered")))
        self.assertEqual(out["mode"], "facts")
        self.assertIn("no AI service in the order answered", out["note"])


if __name__ == "__main__":
    unittest.main()

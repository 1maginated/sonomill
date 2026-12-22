r"""A hosted service refuses some extras in a chat request (22 Dec 2026): sonomill/models/chatcall.py leaves out only what
the service named, keeps "don't think", and remembers it. The playlist box, the Ask box and the cover checks go through it.
The servers here refuse what Google, OpenAI and an old LM Studio refuse. No network.
    python -m unittest tests.test_chatcall -v
"""
import io, json, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "dashboard", ROOT):
    sys.path.insert(0, str(p))
from sonomill.models import chatcall as C  # noqa: E402

CLOUD, LOCAL = "https://ai.example/v1", "http://127.0.0.1:1234/v1"


def bad(text, code=400):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(text.encode()))


def full(model="m"):
    return {"model": model, "temperature": 0.2, "max_tokens": 400, "messages": [], "reasoning_effort": "none",
            "chat_template_kwargs": {"enable_thinking": False}, "response_format": {"type": "json_schema"}}


class Server:
    """Refuses a request for the first rule that fits; rules are (test(body), text)."""

    def __init__(self, *rules, answer='{"ok": 1}'):
        self.rules, self.answer, self.sent = rules, answer, []

    def __call__(self, body):
        self.sent.append(dict(body))
        for test, text in self.rules:
            if test(body):
                raise bad(text)
        return {"choices": [{"message": {"content": self.answer}}]}

    def opener(self, req, timeout=0):
        return Resp(json.dumps(self(json.loads(req.data))).encode())


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


GOOGLE = (lambda b: "chat_template_kwargs" in b, 'Invalid JSON payload received. Unknown name "chat_template_kwargs": Cannot find field.')
ALWAYS_THINKS = (lambda b: b.get("reasoning_effort") == "none", "Budget 0 is invalid. This model only works in thinking mode.")


class Send(unittest.TestCase):
    def setUp(self):
        C._learned.clear()
        self.addCleanup(C._learned.clear)

    def test_google_gets_dont_think_in_one_call(self):
        s = Server(GOOGLE)
        C.send(s, full(), CLOUD, cloud=True)
        self.assertEqual(len(s.sent), 1)
        self.assertEqual(s.sent[0]["reasoning_effort"], "none")
        self.assertIn("response_format", s.sent[0])
        self.assertEqual(s.sent[0]["max_tokens"], C.CLOUD_ROOM)

    def test_only_the_named_field_goes_when_the_address_isnt_known_as_cloud(self):
        s = Server(GOOGLE)
        C.send(s, full(), CLOUD)
        self.assertEqual(s.sent[1], {k: v for k, v in full().items() if k != "chat_template_kwargs"})

    def test_a_model_that_always_thinks_gets_little_thinking_and_room(self):
        s = Server(ALWAYS_THINKS)
        C.send(s, full(), CLOUD, cloud=True)
        self.assertEqual((s.sent[1]["reasoning_effort"], s.sent[1]["max_tokens"]), ("low", C.THINKING_ROOM))

    def test_learned_once_per_model(self):
        s = Server(ALWAYS_THINKS)
        for _ in range(3):
            C.send(s, full(), CLOUD, cloud=True)
        self.assertEqual(len(s.sent), 4)
        C.send(s, full("other"), CLOUD, cloud=True)
        self.assertEqual(len(s.sent), 6)

    def test_openai_word_limit_and_temperature(self):
        s = Server((lambda b: "max_tokens" in b, "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."),
                   (lambda b: "temperature" in b, "Unsupported value: 'temperature' does not support 0.2 with this model."))
        C.send(s, full(), CLOUD, cloud=True)
        self.assertEqual(s.sent[-1]["max_completion_tokens"], C.CLOUD_ROOM)
        self.assertNotIn("max_tokens", s.sent[-1])
        self.assertNotIn("temperature", s.sent[-1])
        self.assertEqual(s.sent[-1]["reasoning_effort"], "none")

    def test_a_server_that_names_nothing_gets_the_plain_request(self):
        s = Server((lambda b: "response_format" in b, ""))
        C.send(s, full(), LOCAL)
        self.assertEqual([sorted(k for k in b if k in ("chat_template_kwargs", "reasoning_effort", "response_format")) for b in s.sent],
                         [["chat_template_kwargs", "reasoning_effort", "response_format"], ["reasoning_effort", "response_format"], []])
        self.assertEqual(s.sent[-1]["max_tokens"], 400)            # this PC's models keep the job's own limit

    def test_other_errors_come_out_as_they_are(self):
        for e in (bad("busy", 503), bad("API key not valid. Please pass a valid API key.")):
            calls = []

            def post(_b, e=e):
                calls.append(1)
                raise e
            with self.assertRaises(urllib.error.HTTPError) as cm:
                C.send(post, full(), CLOUD, cloud=True)
            self.assertEqual(len(calls), 1)
            self.assertEqual(C.error_text(cm.exception), C.error_text(cm.exception))
        self.assertTrue(C.refused_key(e))
        with self.assertRaises(urllib.error.HTTPError):             # always refused: ends
            C.send(Server((lambda b: True, "nope")), full(), CLOUD, cloud=True)


class Jobs(unittest.TestCase):
    """The three jobs that failed on Gemini, against a server that refuses what Google refuses and returns nothing when
    the model is left to think within the job's own limit."""

    def setUp(self):
        C._learned.clear()
        self.addCleanup(C._learned.clear)

    def server(self, answer):
        s = Server(GOOGLE)
        real = s.__call__

        def call(b):
            s.answer = answer if b.get("reasoning_effort") == "none" and b["max_tokens"] >= 1000 else ""
            return real(b)
        s.opener = lambda req, timeout=0: Resp(json.dumps(call(json.loads(req.data))).encode())
        s.post = lambda url, b: call(b)
        return s

    def test_playlist_box(self):
        from sonomill.mixes import playlistbox as B
        s = self.server('{"title": "x"}')
        with mock.patch.object(B.urllib.request, "urlopen", s.opener), mock.patch.object(B, "_llm_headers", lambda u: {}):
            self.assertEqual(B.chat_json(CLOUD, "g", "s", "u", strict=True, cloud=True), {"title": "x"})
        self.assertEqual(len(s.sent), 1)

    def test_ask_box(self):
        import askbox
        s = self.server("The backup ran.")
        with mock.patch.object(askbox.urllib.request, "urlopen", s.opener):
            self.assertEqual(askbox.make_llm(CLOUD, "g", cloud=True)([{"role": "user", "content": "?"}]), "The backup ran.")

    def test_cover_checks(self):
        try:
            from sonomill.covers import vision
        except ImportError as e:
            self.skipTest(str(e))
        s = self.server('{"verdict": "ok"}')
        self.assertEqual(vision.ask(b"jpg", "g", CLOUD, post=s.post, cloud=True), '{"verdict": "ok"}')


if __name__ == "__main__":
    unittest.main()

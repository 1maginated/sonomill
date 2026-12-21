r"""Playlist names follow the AI order (roadmap 63, step 3, 21 Dec 2026): with a cloud service in Settings > AI models'
"Playlist names" row, the curator asks the services in that order instead of its fixed chain; a refused hosted key stops
for today with one alert and the next service answers; this PC's model is still used only when already loaded; another
listener's lists never go to a cloud service. No model server; HTTP is faked.
    python -m unittest tests.test_ai_order_names -v
"""
import io, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
from test_ai_services import Base, GEMINI, KEY  # noqa: E402
from sonomill.models import services as S  # noqa: E402
from sonomill.models import lmgate  # noqa: E402
from sonomill.discovery import curator as C  # noqa: E402

GOOD = '[{"n": 1, "name": "Night Drive", "reason": "late plays", "coherent": true, "issue": ""}]'


def refused(code):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(b""))


class Post:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, body["model"], headers.get("Authorization", "")))
        for start, a in self.answers.items():
            if url.startswith(start):
                if isinstance(a, Exception):
                    raise a
                return a
        return GOOD


class Names(Base):
    def setUp(self):
        super().setUp()
        self.alerts = []
        for p in (mock.patch.object(C, "_alert", lambda t: self.alerts.append(t)), mock.patch.object(C, "_dump", lambda *a, **k: None),
                  mock.patch.object(lmgate, "placement", lambda m: ("not loaded", ""))):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, post, local_only=False):
        notes = []
        with mock.patch.object(C, "_post", post):
            text, label = C.ask_model("prompt", local_only, notes, accept=lambda t: bool(C.parse_items(t)))
        return text, label, notes

    def test_without_a_cloud_service_the_fixed_chain_stays(self):
        self.write({"ai_services": {"local": {"enabled": True}}, "ai_order": {"default": ["local"]}})
        self.assertIsNone(C.names_order())
        post = Post({})
        text, label, notes = self.ask(post, local_only=True)
        self.assertIsNone(text)
        self.assertEqual(post.calls, [])                       # local not loaded, FreeLLMAPI skipped: as before
        self.assertTrue(any("never loads a model" in n for n in notes))

    def test_hosted_first_names_the_owners_lists(self):
        self.hosted(order={"default": ["local"], "names": ["hosted", "local"]})
        post = Post({})
        text, label, notes = self.ask(post)
        self.assertEqual(text, GOOD)
        self.assertEqual(label, "hosted:gemini-2.5-flash")
        self.assertEqual(post.calls, [(GEMINI + "/chat/completions", "gemini-2.5-flash", "Bearer " + KEY)])
        self.assertEqual(S.today()["calls"]["hosted"], 1)
        self.assertTrue(any("first" in n for n in notes))

    def test_refused_key_stops_for_today_with_one_alert(self):
        self.hosted(order={"default": ["local"], "names": ["hosted", "local"]})
        post = Post({GEMINI: refused(403)})
        with mock.patch.object(lmgate, "placement", lambda m: ("local", "")):
            text, label, _ = self.ask(post)
        self.assertEqual(label.split(":")[0], "local")          # this PC's model, already loaded, answers instead
        self.assertEqual(len(self.alerts), 1)
        self.assertTrue(S.skip_today("hosted"))

    def test_unusable_reply_moves_to_the_next_service(self):
        self.hosted(order={"default": ["local"], "names": ["hosted", "local"]})
        post = Post({GEMINI: "sorry, no JSON here"})
        with mock.patch.object(lmgate, "placement", lambda m: ("local", "")):
            text, label, _ = self.ask(post)
        self.assertEqual(text, GOOD)
        self.assertTrue(label.startswith("local:"))

    def test_another_listeners_lists_never_go_to_the_cloud(self):
        self.hosted(order={"default": ["local"], "names": ["hosted"]})
        post = Post({})
        with mock.patch.object(lmgate, "placement", lambda m: ("local", "")):
            text, label, notes = self.ask(post, local_only=True)
        self.assertTrue(label.startswith("local:"))
        self.assertFalse([c for c in post.calls if c[0].startswith(GEMINI)])
        self.assertTrue(any("stay on this PC" in n for n in notes))

    def test_out_of_time_stops_cleanly(self):
        self.hosted(order={"default": ["local"], "names": ["hosted", "local"]})
        with mock.patch.object(C, "NAME_BUDGET", 5):
            text, label, notes = self.ask(Post({}))
        self.assertIsNone(text)
        self.assertIn("naming time budget used up", notes)


class Sends(unittest.TestCase):
    def test_names_row_says_no_song_titles(self):
        self.assertIn("Never song titles", S.JOBS["names"]["sends"])


if __name__ == "__main__":
    unittest.main()

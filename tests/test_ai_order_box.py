r"""The playlist box follows the AI order (roadmap 63, step 3, 21 Dec 2026): with a cloud service in the box's order in
Settings > AI models, the box asks the services in that order, a refused hosted key stops for today and the next service
answers the same request, and "this PC" / "the Worker" still mean the box's own two models. Without a cloud service in the
order the box works as before. No model server; HTTP is faked.
    python -m unittest tests.test_ai_order_box -v
"""
import io, json, sys, unittest, urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))
from test_ai_services import Base, GEMINI, KEY  # noqa: E402
from sonomill.models import services as S  # noqa: E402
from sonomill.mixes import playlistbox as B  # noqa: E402

GENRES = ["phonk", "lo-fi", "house"]
CFG = dict(B.DEFAULTS, model_url="http://127.0.0.1:1234/v1", model="box-4b",
           big_model_url="http://100.73.1.1:1234/v1", big_model="box-26b", knowledge="off")
RECIPE = {"interpretation": "fast phonk", "title": "Run", "genres": ["phonk"], "moods": ["energetic"],
          "energy_min": 0.6, "energy_max": 1.0, "seed_artists": [], "sound": ["fast drift phonk"]}


def refused(code, text=""):
    return urllib.error.HTTPError("u", code, "no", {}, io.BytesIO(text.encode()))


class Chat:
    """Stands in for chat_json: records who was asked, answers per base address (an exception is raised)."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, url, model, system, user, schema=None, timeout=180):
        self.asked.append((url, model))
        a = self.answers.get(url, RECIPE)
        if isinstance(a, Exception):
            raise a
        return a


class Order(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(B, "_alert", lambda text: self.alerts.append(text))
        p.start()
        self.addCleanup(p.stop)
        self.alerts = []

    def test_without_a_cloud_service_the_box_is_as_before(self):
        self.write({"ai_services": {"local": {"enabled": True}}, "ai_order": {"default": ["local"]}})
        self.assertIsNone(B.ai_order(CFG))
        chat = Chat({})
        intent = B.make_intent("phonk for a run", GENRES, dict(CFG), chat=chat)
        self.assertEqual(chat.asked, [(CFG["model_url"], "box-4b")])
        self.assertEqual(intent["genres"], ["phonk"])

    def test_hosted_first_answers_with_its_own_model(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted", "local"]})
        chat = Chat({})
        B.make_intent("phonk for a run", GENRES, dict(CFG), chat=chat)
        self.assertEqual(chat.asked, [(GEMINI, "gemini-2.5-flash")])
        self.assertEqual(S.today()["calls"]["hosted"], 1)

    def test_refused_key_stops_today_and_the_box_model_answers_the_same_request(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted", "local"]})
        chat = Chat({GEMINI: refused(429, '{"error": {"code": "insufficient_quota"}}')})
        intent = B.make_intent("phonk for a run", GENRES, dict(CFG), chat=chat)
        self.assertEqual(chat.asked, [(GEMINI, "gemini-2.5-flash"), (CFG["model_url"], "box-4b")])
        self.assertEqual(intent["title"], "Run")
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("allowance is used up", S.skip_today("hosted"))
        self.assertEqual([c["kind"] for c in B.ai_order(CFG).left], ["local"])

    def test_worker_in_the_order_means_the_box_big_model(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted", "worker", "local"]})
        cfg = json.loads(self.cfg.read_text())
        cfg["ai_services"]["worker"] = {"enabled": True}
        self.write(cfg)
        ch = B.ai_order(CFG)
        self.assertEqual([(c["kind"], c["base"], c["model"]) for c in ch.left],
                         [("hosted", GEMINI, "gemini-2.5-flash"), ("worker", CFG["big_model_url"], "box-26b"),
                          ("local", CFG["model_url"], "box-4b")])

    def test_nobody_answers_means_the_keyword_recipe(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted", "local"]})
        chat = Chat({GEMINI: OSError("down"), CFG["model_url"]: OSError("down")})
        intent = B.make_intent("phonk for a run", GENRES, dict(CFG), chat=chat)
        self.assertIn("phonk", intent["genres"])                  # keyword recipe from the request's own words

    def test_rerank_uses_the_order(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted"]})
        chosen = [{"artist": "A", "title": str(i), "genres": ["phonk"]} for i in range(3)]
        chat = Chat({GEMINI: {"order": [3, 1, 2]}})
        out = B.rerank(chosen, dict(RECIPE), "phonk", dict(CFG), chat=chat)
        self.assertEqual([s["title"] for s in out], ["2", "0", "1"])
        self.assertEqual(chat.asked, [(GEMINI, "gemini-2.5-flash")])

    def test_plan_reads_the_order_once(self):
        self.hosted(order={"default": ["local"], "playlistbox": ["hosted", "local"]})
        songs = [{"id": str(i), "artist": "A%d" % i, "title": "Song %d" % i, "album": "", "genres": ["phonk"], "energy": 0.8}
                 for i in range(12)]
        real = B.ai_order
        with mock.patch.object(B, "load_scope", return_value=songs), \
                mock.patch.object(B, "find_tracks", return_value=(songs[:5], [])), \
                mock.patch.object(B, "ai_order", side_effect=real) as ao:
            B.plan("phonk for a run", uid="u1", cfg=dict(CFG), chat=Chat({}))
        self.assertEqual(ao.call_count, 1)


class Strict(unittest.TestCase):
    def test_strict_raises_and_sends_the_service_key(self):
        sent = {}

        def opener(req, timeout=0):
            sent.update(dict(req.header_items()))
            raise refused(401)
        with mock.patch.object(B.urllib.request, "urlopen", opener), mock.patch.object(B, "_llm_headers", lambda u: {}):
            with self.assertRaises(urllib.error.HTTPError):
                B.chat_json(GEMINI, "m", "s", "u", strict=True, headers={"Authorization": "Bearer " + KEY})
            self.assertIsNone(B.chat_json(GEMINI, "m", "s", "u"))
        self.assertEqual(sent.get("Authorization"), "Bearer " + KEY)


if __name__ == "__main__":
    unittest.main()

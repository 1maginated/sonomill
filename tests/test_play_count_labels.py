r"""Play count labels (roadmap item 22, bug 5, 13 Dec 2026).

Two play counts exist and both stay: Navidrome's own plays over a rolling 7 x 24 hours (listener page, admin Listeners)
and the nightly digest's count of all listening, browser plays included, as of last night (admin Listening panel).
They differed with no label saying why. Now each says which one it is.
    python -m unittest tests.test_play_count_labels -v
"""
import json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "dashboard" / "panels"))

import common as c  # noqa: E402
import listening  # noqa: E402


class ListeningPanelLabel(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sono-plays-"))
        (self.tmp / "digest.json").write_text(json.dumps({
            "history": {"plays": 50, "plays_last_7d": 21, "plays_per_active_day": 3, "first": "2026-11-01", "last": "2026-12-12",
                        "distinct_songs": 30, "active_days": 10, "plays_by_day": {}},
            "library": {"songs": 100, "never_played": 40}, "skips": {}}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_last_seven_days_says_what_it_counts(self):
        with mock.patch.object(c, "DIGEST", self.tmp), mock.patch.object(c, "NAV", self.tmp):
            out = listening.get()
        stats = [i for b in out["blocks"] if b.get("type") == "stats" for i in b["items"]]
        s = next(i for i in stats if i["label"].startswith("Last 7 days"))
        self.assertEqual(s["label"], "Last 7 days, all listening")
        self.assertEqual(s["value"], 21)
        self.assertIn("browser plays included", s["sub"])
        self.assertIn("counted last night", s["sub"])


class PageLabels(unittest.TestCase):
    def test_listener_week_card_names_its_count(self):
        js = (ROOT / "sonoweb" / "static" / "home.js").read_text(encoding="utf-8")
        self.assertIn("plays in your music apps, last 7 × 24 hours", js)
        self.assertNotIn("plays in the last 7 days,", js)
        self.assertIn("counted last night, browser plays included", js)

    def test_admin_listeners_names_navidrome(self):
        js = (ROOT / "dashboard" / "static" / "app" / "js" / "pages" / "listeners.js").read_text(encoding="utf-8")
        self.assertIn("Navidrome plays, last 14 × 24 h", js)


if __name__ == "__main__":
    unittest.main()
